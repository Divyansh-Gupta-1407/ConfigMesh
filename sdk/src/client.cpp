#include "configmesh/client.hpp"

#include <algorithm>
#include <atomic>
#include <climits>
#include <mutex>
#include <thread>
#include <utility>

#include "evaluator.hpp"
#include "event_stream.hpp"
#include "http.hpp"
#include "snapshot.hpp"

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
        stream_(url_ + "/events", options_.api_key, options_.timeout, kSilenceLimit) {}

  ~Impl() {
    stopping_ = true;
    stream_.wake();
    if (updates_.joinable()) updates_.join();
  }

  void initialize() {
    const std::lock_guard<std::mutex> lock(update_mutex_);
    update();
    if (options_.automatic_updates && !updates_.joinable()) {
      updates_ = std::thread([this] { follow_updates(); });
    }
  }

  std::shared_ptr<const detail::Snapshot> snapshot() const {
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    return snapshot_;
  }

  bool receives_updates() const { return receives_updates_; }

 private:
  using Clock = std::chrono::steady_clock;

  /// Downloads the configuration if there is a newer one. Requires update_mutex_.
  void update() {
    const auto current = snapshot();
    detail::ConfigurationRequest request{url_ + "/configuration", options_.api_key,
                                         options_.timeout, std::nullopt};
    if (current) request.known_version = current->version;
    const auto body = detail::download_configuration(request, stopping_);
    if (!body) return;

    auto snapshot = std::make_shared<const detail::Snapshot>(detail::parse_snapshot(*body));
    // Versions only grow, so a lower number is an outdated answer.
    if (current && snapshot->version <= current->version) return;

    // Reached only if everything succeeded. Replaces the pointer, not the data, so
    // evaluations in progress finish with the snapshot they started with.
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    snapshot_.swap(snapshot);
  }

  /// The background thread. Failures here are not reported: the client keeps its
  /// configuration, and the next regular check tries again.
  void follow_updates() {
    auto next_check = Clock::now() + options_.reconcile_interval;
    try_to([this] { stream_.open(); });
    while (!stopping_) {
      const auto announced = stream_.wait(
          std::chrono::ceil<std::chrono::milliseconds>(next_check - Clock::now()));
      if (stopping_) break;
      if (!stream_.is_open()) receives_updates_ = false;
      if (announced) receives_updates_ = stream_.is_open();

      const bool check_is_due = Clock::now() >= next_check;
      // A new stream starts with the current version, so a change that happened while
      // there was no stream is noticed here too. Known versions are ignored.
      if (check_is_due || (announced && *announced > snapshot()->version)) {
        try_to([this] {
          const std::lock_guard<std::mutex> lock(update_mutex_);
          update();
        });
      }
      if (check_is_due) {
        next_check = Clock::now() + options_.reconcile_interval;
        try_to([this] { stream_.open(); });
      }
    }
  }

  // An exception that leaves a thread would end the whole application.
  template <typename Action>
  static void try_to(const Action& action) {
    try {
      action();
    } catch (const std::exception&) {
    }
  }

  const Options options_;
  const std::string url_;
  std::atomic<bool> stopping_{false};
  std::atomic<bool> receives_updates_{false};
  std::mutex update_mutex_;  // One download at a time.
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
