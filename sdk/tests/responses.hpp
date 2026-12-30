#pragma once

#include <string>

#include "configmesh/client.hpp"

namespace configmesh {

/// A configuration in which every flag's state is tied to the version number.
inline std::string response(int version, bool enabled = true) {
  const auto flag = [&](const Json& value, const Json& default_value) {
    return Json{{"enabled", enabled},
                {"value", value},
                {"default_value", default_value},
                {"rollout_percentage", 100},
                {"rules", Json::array()}};
  };
  const Json flags = {{"on", flag(true, false)}, {"timeout", flag(version, 30)}};
  return Json{{"version", version}, {"snapshot", {{"schema_version", 2}, {"flags", flags}}}}
      .dump();
}

/// The event with which the backend announces a version.
inline std::string announcement(int version) {
  const std::string number = std::to_string(version);
  return "event: configuration_updated\nid: " + number + "\ndata: {\"version\": " + number +
         "}\n\n";
}

}  // namespace configmesh
