#include "snapshot.hpp"

#include <limits>
#include <utility>

namespace configmesh::detail {
namespace {

// The backend allows 5. The margin permits raising that without breaking old SDKs,
// while still protecting the call stack.
constexpr int kMaxConditionDepth = 50;

int read_int(const Json& value, int minimum, int maximum, const char* name) {
  // get<int>() alone would silently cut 5.9 to 5 and wrap very large numbers.
  if (value.is_number_integer()) {
    const auto number = value.get<double>();
    if (number >= minimum && number <= maximum) return value.get<int>();
  }
  throw Error(std::string("invalid ") + name);
}

Operator parse_operator(const std::string& name) {
  static const std::map<std::string, Operator> kOperators = {
      {"equals", Operator::kEquals},
      {"not_equals", Operator::kNotEquals},
      {"in", Operator::kIn},
      {"not_in", Operator::kNotIn},
      {"contains", Operator::kContains},
      {"greater_than", Operator::kGreaterThan},
      {"greater_than_or_equal", Operator::kGreaterThanOrEqual},
      {"less_than", Operator::kLessThan},
      {"less_than_or_equal", Operator::kLessThanOrEqual},
  };
  const auto found = kOperators.find(name);
  if (found == kOperators.end()) throw Error("unknown operator '" + name + "'");
  return found->second;
}

void check_value_suits_operator(const Condition& condition) {
  bool valid = false;
  switch (condition.op) {
    case Operator::kIn:
    case Operator::kNotIn:
      valid = condition.value.is_array();
      break;
    case Operator::kGreaterThan:
    case Operator::kGreaterThanOrEqual:
    case Operator::kLessThan:
    case Operator::kLessThanOrEqual:
      valid = condition.value.is_number();
      break;
    case Operator::kEquals:
    case Operator::kNotEquals:
    case Operator::kContains:
      valid = condition.value.is_primitive() && !condition.value.is_null();
      break;
  }
  if (!valid) throw Error("a condition's value does not suit its operator");
}

Condition parse_condition(const Json& json, int depth) {
  if (depth > kMaxConditionDepth) throw Error("conditions are nested too deeply");

  Condition condition;
  const bool is_all = json.contains("all");
  if (is_all || json.contains("any")) {
    condition.kind = is_all ? Condition::Kind::kAll : Condition::Kind::kAny;
    const Json& children = json.at(is_all ? "all" : "any");
    if (!children.is_array() || children.empty()) throw Error("a condition group is empty");
    for (const Json& child : children) {
      condition.children.push_back(parse_condition(child, depth + 1));
    }
    return condition;
  }
  condition.attribute = json.at("attribute").get<std::string>();
  condition.op = parse_operator(json.at("operator").get<std::string>());
  condition.value = json.at("value");
  check_value_suits_operator(condition);
  return condition;
}

Flag parse_flag(const Json& json, int schema_version) {
  Flag flag;
  flag.enabled = json.at("enabled").get<bool>();
  flag.value = json.at("value");
  flag.default_value = json.at("default_value");
  // The client relies on null meaning "no such flag".
  if (flag.value.is_null() || flag.default_value.is_null()) throw Error("a flag value is null");
  // Version 1 predates rollouts: enabled meant enabled for everyone.
  if (schema_version == 1) return flag;

  flag.rollout_percentage = read_int(json.at("rollout_percentage"), 0, 100, "rollout_percentage");
  const Json& rules = json.at("rules");
  if (!rules.is_array()) throw Error("rules must be a list");
  for (const Json& item : rules) {
    Rule rule;
    rule.key = item.at("key").get<std::string>();
    rule.condition = parse_condition(item.at("condition"), 1);
    rule.rollout_percentage =
        read_int(item.at("rollout_percentage"), 0, 100, "rollout_percentage");
    flag.rules.push_back(std::move(rule));
  }
  return flag;
}

}  // namespace

Snapshot parse_snapshot(const std::string& body) {
  try {
    const Json json = Json::parse(body);
    Snapshot snapshot;
    snapshot.version = read_int(json.at("version"), 1, std::numeric_limits<int>::max(), "version");

    const Json& content = json.at("snapshot");
    // Fails for newer layouts: guessing at unknown rules could enable a feature wrongly.
    const int schema_version = read_int(content.at("schema_version"), 1, 2, "schema_version");
    const Json& flags = content.at("flags");
    if (!flags.is_object()) throw Error("flags must be an object");
    for (const auto& [key, flag] : flags.items()) {
      snapshot.flags.emplace(key, parse_flag(flag, schema_version));
    }
    return snapshot;
  } catch (const nlohmann::json::exception& error) {
    throw Error(std::string("ConfigMesh returned an invalid configuration: ") + error.what());
  } catch (const Error& error) {
    throw Error(std::string("ConfigMesh returned an unusable configuration: ") + error.what());
  }
}

}  // namespace configmesh::detail
