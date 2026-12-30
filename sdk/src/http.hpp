#pragma once

#include <atomic>
#include <chrono>
#include <optional>
#include <string>

namespace configmesh::detail {

struct ConfigurationRequest {
  std::string url;
  std::string api_key;
  std::chrono::milliseconds timeout;
  /// If set, the server sends a body only if it has a different version.
  std::optional<int> known_version;
};

/// Returns the response body, or no value if the known version is still the latest.
/// Throws Error for anything else, and within about a second once `cancelled` is true.
std::optional<std::string> download_configuration(const ConfigurationRequest& request,
                                                  const std::atomic<bool>& cancelled);

/// Makes text safe to use as one part of a URL path.
std::string escape_url_part(const std::string& text);

}  // namespace configmesh::detail
