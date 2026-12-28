// Runs the test data shared with the Python backend, so both must give the same answers.
#include <gtest/gtest.h>

#include <fstream>

#include "evaluator.hpp"
#include "hashing.hpp"

namespace configmesh {
namespace {

Json read_spec(const std::string& name) {
  std::ifstream file(std::string(SPEC_DIR) + "/" + name);
  EXPECT_TRUE(file.is_open()) << name;
  return Json::parse(file);
}

template <typename T>
Json to_json(const std::optional<T>& value) {
  return value ? Json(*value) : Json();
}

TEST(HashingTest, MatchesSharedVectors) {
  const Json spec = read_spec("hash-vectors.json");
  ASSERT_FALSE(spec.at("vectors").empty());
  for (const Json& vector : spec.at("vectors")) {
    const auto flag_key = vector.at("flag_key").get<std::string>();
    const auto user_id = vector.at("user_id").get<std::string>();
    EXPECT_EQ(detail::murmur3_32(flag_key + ":" + user_id), vector.at("hash")) << vector;
    EXPECT_EQ(detail::get_bucket(flag_key, user_id), vector.at("bucket")) << vector;
  }
}

TEST(EvaluationTest, MatchesSharedCases) {
  const Json spec = read_spec("evaluation-cases.json");
  const Json response = {{"version", 7}, {"snapshot", spec.at("snapshot")}};
  const detail::Snapshot snapshot = detail::parse_snapshot(response.dump());

  ASSERT_FALSE(spec.at("cases").empty());
  for (const Json& item : spec.at("cases")) {
    User user;
    if (!item.at("user_id").is_null()) user.id = item.at("user_id").get<std::string>();
    user.attributes = item.at("attributes");
    const Evaluation result =
        detail::evaluate(snapshot, item.at("flag_key").get<std::string>(), user);

    const Json actual = {{"enabled", result.enabled},
                         {"value", result.value},
                         {"reason", to_string(result.reason)},
                         {"bucket", to_json(result.bucket)},
                         {"rollout_percentage", to_json(result.rollout_percentage)},
                         {"rule_key", to_json(result.rule_key)}};
    EXPECT_EQ(actual, item.at("expected")) << item.at("name");
    EXPECT_EQ(result.config_version, 7);
  }
}

}  // namespace
}  // namespace configmesh
