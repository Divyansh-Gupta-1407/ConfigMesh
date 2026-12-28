#include "snapshot.hpp"

#include <gtest/gtest.h>

#include "evaluator.hpp"

namespace configmesh {
namespace {

using detail::parse_snapshot;
using nlohmann::literals::operator""_json_pointer;

Json valid_response() {
  return Json::parse(R"({
    "version": 3,
    "change_type": "flag_updated",
    "snapshot": {
      "schema_version": 2,
      "flags": {
        "flag": {
          "value_type": "boolean",
          "enabled": true,
          "value": true,
          "default_value": false,
          "rollout_percentage": 100,
          "rules": [{
            "key": "rule",
            "condition": {"all": [{"attribute": "x", "operator": "equals", "value": 1}]},
            "rollout_percentage": 0
          }]
        }
      }
    }
  })");
}

TEST(SnapshotTest, ReadsValidResponse) {
  const auto snapshot = parse_snapshot(valid_response().dump());
  EXPECT_EQ(snapshot.version, 3);
  ASSERT_EQ(snapshot.flags.count("flag"), 1u);
  EXPECT_EQ(snapshot.flags.at("flag").rules.size(), 1u);
}

TEST(SnapshotTest, ReadsVersionOneAsEnabledForEveryone) {
  Json response = valid_response();
  response["snapshot"]["schema_version"] = 1;
  response["snapshot"]["flags"]["flag"].erase("rules");
  response["snapshot"]["flags"]["flag"].erase("rollout_percentage");
  EXPECT_TRUE(detail::evaluate(parse_snapshot(response.dump()), "flag", {}).enabled);
}

TEST(SnapshotTest, RejectsIncompleteText) {
  const std::string body = valid_response().dump();
  for (std::size_t length = 0; length < body.size(); ++length) {
    EXPECT_THROW(parse_snapshot(body.substr(0, length)), Error) << length;
  }
}

TEST(SnapshotTest, RejectsMissingAndInvalidParts) {
  const std::string flag = "/snapshot/flags/flag";
  const std::string condition = flag + "/rules/0/condition/all/0";
  const std::vector<std::pair<std::string, Json>> changes = {
      {"/version", 0},
      {"/version", 1.5},
      {"/version", 99999999999},
      {"/version", "3"},
      {"/snapshot", nullptr},
      {"/snapshot/schema_version", 3},
      {"/snapshot/flags", Json::array()},
      {flag, 5},
      {flag + "/enabled", "yes"},
      {flag + "/value", nullptr},
      {flag + "/rollout_percentage", 101},
      {flag + "/rollout_percentage", 5.9},
      {flag + "/rollout_percentage", true},
      {flag + "/rules", Json::object()},
      {flag + "/rules/0/condition", "x"},
      {flag + "/rules/0/condition/all", Json::array()},
      {condition + "/operator", "matches"},
      {condition + "/operator", "in"},
      {condition + "/operator", "contains_any"},
      {condition + "/value", nullptr},
      {condition + "/value", Json::array({1})},
  };
  for (const auto& [path, value] : changes) {
    Json response = valid_response();
    response[Json::json_pointer(path)] = value;
    EXPECT_THROW(parse_snapshot(response.dump()), Error) << path << " = " << value;
  }
  for (const char* path : {"/version", "/snapshot/flags", "/snapshot/flags/flag/rules",
                           "/snapshot/flags/flag/rollout_percentage"}) {
    Json response = valid_response();
    response = response.patch({{{"op", "remove"}, {"path", path}}});
    EXPECT_THROW(parse_snapshot(response.dump()), Error) << path;
  }
}

TEST(SnapshotTest, RejectsExtremeNesting) {
  const Json response = valid_response();
  std::string nested = R"({"attribute":"x","operator":"equals","value":1})";
  for (int i = 0; i < 1000; ++i) nested = R"({"all":[)" + nested + "]}";
  std::string body = response.dump();
  const std::string original = response.at("/snapshot/flags/flag/rules/0/condition"_json_pointer).dump();
  body.replace(body.find(original), original.size(), nested);
  EXPECT_THROW(parse_snapshot(body), Error);
}

}  // namespace
}  // namespace configmesh
