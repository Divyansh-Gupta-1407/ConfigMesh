#include "configmesh/client.hpp"

#include <algorithm>
#include <atomic>
#include <climits>
#include <mutex>
#include <thread>
#include <utility>

#include "backoff.hpp"
#include "evaluator.hpp"
#include "event_stream.hpp"
#include "http.hpp"
#include "snapshot.hpp"
#include "snapshot_file.hpp"

namespace configmesh {
namespace {

void validate(const Options& options) {
  if (options.base_url.empty()) throw std::invalid_argument("base_url is required");
  if (options.organization_id.empty()) throw std::invalid_argument("organization_id is required");
  if (options.environment.empty()) throw std::invalid_argument("environment is required");
  // libcurl treats zero as "wait forever".
  if (options.timeout.count() <= 0 || options.timeout.count() > INT_MAX) {
    throw std::invalid_argument("timeout must be positive and shorter than 24 days");
  }
  if (options.reconcile_interval.count() <= 0 || options.reconcile_interval.count() > INT_MAX) {
    throw std::invalid_argument("reconcile_interval must be positive and shorter than 24 days");
  }
  // A line break here could add extra headers to the request.
  if (std::any_of(options.api_key.begin(), options.api_key.end(),
                  [](unsigned char c) { return c <= ' ' || c >= 127; })) {
    throw std::invalid_argument("api_key contains invalid characters");
  }
}

std::string environment_url(const Options& options) {
  std::string base = options.base_url;
  while (!base.empty() && base.back() == '/') base.pop_back();
  return base + "/api/v1/organizations/" + detail::escape_url_part(options.organization_id) +
         "/environments/" + detail::escape_url_part(options.environment);
}

// Three missed heartbeats; the backend sends one every 15 seconds.
constexpr std::chrono::milliseconds kSilenceLimit{45000};

// Whether two values have the same flag type: boolean, string, number or JSON.
bool same_type(const Json& left, const Json& right) {
  if (left.is_number() || right.is_number()) return left.is_number() && right.is_number();
  if (left.is_structured() || right.is_structured()) {
    return left.is_structured() && right.is_structured();
  }
  return left.type() == right.type();
}

}  // namespace

std::string_view to_string(Reason reason) {
  switch (reason) {
    case Reason::kClientNotReady:
      return "CLIENT_NOT_READY";
    case Reason::kFlagNotFound:
      return "FLAG_NOT_FOUND";
    case Reason::kFlagDisabled:
      return "FLAG_DISABLED";
    case Reason::kTargetingRule:
      return "TARGETING_RULE";
    case Reason::kPercentageRollout:
      return "PERCENTAGE_ROLLOUT";
    case Reason::kUserIdRequired:
      return "USER_ID_REQUIRED";
  }
  return "UNKNOWN";
}

class Client::Impl {
 public:
  explicit Impl(Options options)
      : options_(std::move(options)),
        url_(environment_url(options_)),
        stream_(url_ + "/events", options_.api_key, options_.timeout, kSilenceLimit) {
    if (!options_.cache_directory.empty()) file_.emplace(options_);
  }

  ~Impl() {
    stopping_ = true;
    stream_.wake();
    if (updates_.joinable()) updates_.join();
  }

  void initialize() {
    const std::lock_guard<std::mutex> lock(update_mutex_);
    if (!snapshot()) load_copy();
    // Also after a failed download, so that the client recovers by itself.
    const auto start_updates = [this] {
      if (options_.automatic_updates && !updates_.joinable()) {
        updates_ = std::thread([this, outdated = !downloaded_] { follow_updates(outdated); });
      }
    };
    try {
      update();
    } catch (const Error&) {
      start_updates();
      throw;
    }
    start_updates();
  }

  std::shared_ptr<const detail::Snapshot> snapshot() const {
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    return snapshot_;
  }

  bool receives_updates() const { return receives_updates_; }

 private:
  using Clock = std::chrono::steady_clock;

  /// Uses the copy on disk, if there is a usable one. Requires update_mutex_.
  void load_copy() {
    if (!file_) return;
    try {
      if (const auto body = file_->read()) replace_snapshot(detail::parse_snapshot(*body));
    } catch (const Error&) {
      // A damaged copy is like none. The next download replaces it.
    }
  }

  /// Downloads the configuration if there is a newer one. Requires update_mutex_.
  void update() {
    // The copy on disk does not count as known: the first download always replaces it.
    // Otherwise, after PostgreSQL was restored from a backup and version numbers went
    // back, not even restarting the application would load the new configuration.
    const auto current = downloaded_ ? snapshot() : nullptr;
    detail::ConfigurationRequest request{url_ + "/configuration", options_.api_key,
                                         options_.timeout, std::nullopt};
    if (current) request.known_version = current->version;
    const auto body = detail::download_configuration(request, stopping_);
    if (!body) return;

    detail::Snapshot snapshot = detail::parse_snapshot(*body);
    // Versions only grow, so a lower number is an outdated answer.
    if (current && snapshot.version <= current->version) return;

    // Reached only if everything succeeded.
    replace_snapshot(std::move(snapshot));
    downloaded_ = true;
    if (file_) {
      // The configuration is already in use; a full disk must not prevent that.
      try_to([&] { file_->write(*body); });
    }
  }

  /// Replaces the pointer, not the data, so evaluations in progress finish with the
  /// snapshot they started with.
  void replace_snapshot(detail::Snapshot snapshot) {
    auto replacement = std::make_shared<const detail::Snapshot>(std::move(snapshot));
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    snapshot_.swap(replacement);
  }

  /// The background thread. Failures here are not reported: the client keeps its
  /// configuration and tries again, after a pause that grows with each failure.
  ///
  /// `outdated` means that a newer configuration is known, or likely, to exist.
  void follow_updates(bool outdated) {
    detail::Backoff backoff;
    auto next_check = Clock::now() + options_.reconcile_interval;
    auto next_retry = Clock::now();
    const auto schedule_retry = [&] {
      const auto now = Clock::now();
      // One pause for both problems if the download and the stream fail together.
      if (next_retry <= now) next_retry = now + backoff.next();
    };
    const auto open_stream = [&] {
      if (!try_to([this] { stream_.open(); })) schedule_retry();
    };

    if (outdated) schedule_retry();
    open_stream();
    while (!stopping_) {
      const bool was_open = stream_.is_open();
      const auto wake_at =
          outdated || !was_open ? std::min(next_check, next_retry) : next_check;
      const auto announced =
          stream_.wait(std::chrono::ceil<std::chrono::milliseconds>(wake_at - Clock::now()));
      if (stopping_) break;

      const bool is_open = stream_.is_open();
      if (!is_open) receives_updates_ = false;
      if (announced) receives_updates_ = is_open;
      if (was_open && !is_open) schedule_retry();

      const auto now = Clock::now();
      const bool check_is_due = now >= next_check;
      const bool retry_is_due = now >= next_retry;
      // A new stream starts with the current version, so a change that happened while
      // there was no stream is noticed here too. Known versions are ignored.
      if (announced && !is_current(*announced)) outdated = true;

      if (check_is_due || (outdated && (announced || retry_is_due))) {
        outdated = !try_to([this] {
          const std::lock_guard<std::mutex> lock(update_mutex_);
          update();
        });
        if (outdated) schedule_retry();
      }
      if (announced && !outdated) backoff.reset();
      if (check_is_due) next_check = Clock::now() + options_.reconcile_interval;
      if (check_is_due || retry_is_due) open_stream();  // Does nothing if it is open.
    }
  }

  bool is_current(int announced) const {
    const auto current = snapshot();
    return current && current->version >= announced;
  }

  /// Returns whether the action succeeded. An exception that leaves a thread would end
  /// the whole application.
  template <typename Action>
  static bool try_to(const Action& action) {
    try {
      action();
      return true;
    } catch (const std::exception&) {
      return false;
    }
  }

  const Options options_;
  const std::string url_;
  std::atomic<bool> stopping_{false};
  std::atomic<bool> receives_updates_{false};
  std::optional<detail::SnapshotFile> file_;
  std::mutex update_mutex_;  // One download at a time.
  bool downloaded_ = false;  // Whether snapshot_ is from the backend. Uses update_mutex_.
  mutable std::mutex snapshot_mutex_;  // Held only while copying or swapping the pointer.
  std::shared_ptr<const detail::Snapshot> snapshot_;
  detail::EventStream stream_;  // Used by the background thread, except for wake().
  std::thread updates_;
};

Client::Client(Options options) {
  validate(options);
  impl_ = std::make_unique<Impl>(std::move(options));
}

Client::~Client() = default;

void Client::initialize() { impl_->initialize(); }

Evaluation Client::evaluate(std::string_view flag_key, const User& user) const {
  const auto snapshot = impl_->snapshot();
  if (!snapshot) return {};
  return detail::evaluate(*snapshot, flag_key, user);
}

bool Client::is_enabled(std::string_view flag_key, const User& user, bool fallback) const {
  const Evaluation result = evaluate(flag_key, user);
  // Only a missing flag or configuration has a null value.
  return result.value.is_null() ? fallback : result.enabled;
}

Json Client::get_value(std::string_view flag_key, const User& user, Json fallback) const {
  Evaluation result = evaluate(flag_key, user);
  if (result.value.is_null()) return fallback;
  if (!fallback.is_null() && !same_type(result.value, fallback)) return fallback;
  return std::move(result.value);
}

std::optional<int> Client::config_version() const {
  const auto snapshot = impl_->snapshot();
  if (!snapshot) return std::nullopt;
  return snapshot->version;
}

bool Client::receives_updates() const { return impl_->receives_updates(); }

}  // namespace configmesh
