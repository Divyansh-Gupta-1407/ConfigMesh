#include "configmesh/client.hpp"

#include <algorithm>
#include <climits>
#include <mutex>
#include <utility>

#include "evaluator.hpp"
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
  // A line break here could add extra headers to the request.
  if (std::any_of(options.api_key.begin(), options.api_key.end(),
                  [](unsigned char c) { return c <= ' ' || c >= 127; })) {
    throw std::invalid_argument("api_key contains invalid characters");
  }
}

std::string configuration_url(const Options& options) {
  std::string base = options.base_url;
  while (!base.empty() && base.back() == '/') base.pop_back();
  return base + "/api/v1/organizations/" + detail::escape_url_part(options.organization_id) +
         "/environments/" + detail::escape_url_part(options.environment) + "/configuration";
}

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
      : options_(std::move(options)), url_(configuration_url(options_)) {}

  void initialize() {
    // One download at a time, so an older response cannot replace a newer one.
    const std::lock_guard<std::mutex> download_lock(download_mutex_);
    auto snapshot = std::make_shared<const detail::Snapshot>(
        detail::parse_snapshot(detail::http_get(url_, options_.api_key, options_.timeout)));

    // Reached only if everything succeeded. Replaces the pointer, not the data, so
    // evaluations in progress finish with the snapshot they started with.
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    snapshot_.swap(snapshot);
  }

  std::shared_ptr<const detail::Snapshot> snapshot() const {
    const std::lock_guard<std::mutex> lock(snapshot_mutex_);
    return snapshot_;
  }

 private:
  const Options options_;
  const std::string url_;
  std::mutex download_mutex_;
  mutable std::mutex snapshot_mutex_;  // Held only while copying or swapping the pointer.
  std::shared_ptr<const detail::Snapshot> snapshot_;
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

}  // namespace configmesh
