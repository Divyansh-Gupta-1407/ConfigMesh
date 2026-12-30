// ConfigMesh C++ SDK: evaluates feature flags locally from a downloaded snapshot.
#pragma once

#include <chrono>
#include <memory>
#include <nlohmann/json.hpp>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace configmesh {

using Json = nlohmann::json;

/// The configuration could not be downloaded or is not valid.
class Error : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

struct Options {
  std::string base_url = "http://127.0.0.1:8000";
  /// Required until API keys identify the organization (Phase 6).
  std::string organization_id;
  /// The environment's key, for example "production".
  std::string environment;
  /// Sent as a bearer token if set. The backend ignores it until Phase 6.
  std::string api_key;
  /// Limit for one complete download.
  std::chrono::milliseconds timeout{5000};
  /// Whether to follow changes in the background after initialize().
  bool automatic_updates = true;
  /// How often to compare versions with the backend, in case an announcement was lost.
  std::chrono::milliseconds reconcile_interval{30000};
  /// Where to keep a copy of the last configuration, so that the application can start
  /// while ConfigMesh is unavailable. Created if missing; may be shared by several
  /// processes. Empty: no copy is kept.
  std::string cache_directory;
};

/// The person or thing a flag is evaluated for.
struct User {
  std::string id;
  /// A JSON object, for example {{"country", "IN"}, {"age", 30}}.
  Json attributes = Json::object();
};

/// The step that decided a result. See docs/architecture/evaluation.md.
enum class Reason {
  kClientNotReady,  // No configuration has been downloaded yet.
  kFlagNotFound,
  kFlagDisabled,
  kTargetingRule,
  kPercentageRollout,
  kUserIdRequired,
};

/// Returns the name used by the ConfigMesh API, for example "TARGETING_RULE".
std::string_view to_string(Reason reason);

struct Evaluation {
  bool enabled = false;
  /// Null if the client is not ready or the flag does not exist.
  Json value;
  Reason reason = Reason::kClientNotReady;
  std::optional<int> bucket;
  std::optional<int> rollout_percentage;
  std::optional<std::string> rule_key;
  std::optional<int> config_version;
};

/// Holds one environment's configuration in memory. Create one per application
/// and share it: every method may be called from several threads at once.
///
/// With automatic updates, the client owns one thread, which its destructor stops.
/// Threads do not survive fork(), so create the client after forking.
class Client {
 public:
  /// Does not use the network. Throws std::invalid_argument for unusable options,
  /// including a cache_directory that cannot be written.
  explicit Client(Options options);
  ~Client();
  Client(const Client&) = delete;
  Client& operator=(const Client&) = delete;

  /// Downloads the latest configuration and starts automatic updates.
  /// Can be called again at any time to check for changes immediately.
  ///
  /// Throws Error if the download fails. The client can still be used: it keeps the
  /// configuration it had, or loads the copy from cache_directory, and with automatic
  /// updates it keeps trying in the background.
  void initialize();

  /// The methods below use only memory and never wait for the network.

  /// Returns the fallback if the client is not ready or the flag does not exist.
  bool is_enabled(std::string_view flag_key, const User& user = {}, bool fallback = false) const;

  /// Like is_enabled, for flags that carry a value. Also returns the fallback if its
  /// type differs from the flag's; a null fallback accepts any type.
  Json get_value(std::string_view flag_key, const User& user = {}, Json fallback = nullptr) const;

  /// Returns the result together with its explanation. Does not use a fallback.
  Evaluation evaluate(std::string_view flag_key, const User& user = {}) const;

  /// The version in use, or no value if the client is not ready.
  std::optional<int> config_version() const;

  /// Whether the backend is currently announcing changes to this client. If not, the
  /// client keeps working and finds changes through its regular check.
  bool receives_updates() const;

 private:
  class Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace configmesh
