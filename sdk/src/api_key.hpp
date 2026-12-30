#pragma once

#include <algorithm>
#include <stdexcept>
#include <string>

namespace configmesh::detail {

/// Returns the public part of an API key, which has the form cmk_<id>_<secret>.
///
/// Throws std::invalid_argument for anything else. This also keeps out line breaks,
/// which could add headers to a request, and slashes, which could change a file path.
/// The message never contains the key.
inline std::string api_key_id(const std::string& key) {
  const auto is_allowed = [](char c) {
    return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_';
  };
  const std::string prefix = "cmk_";
  const std::size_t end = key.rfind('_');
  if (key.compare(0, prefix.size(), prefix) != 0 || end <= prefix.size() ||
      end + 1 == key.size() || !std::all_of(key.begin(), key.end(), is_allowed)) {
    throw std::invalid_argument("api_key is not a ConfigMesh API key");
  }
  return key.substr(0, end);
}

}  // namespace configmesh::detail
