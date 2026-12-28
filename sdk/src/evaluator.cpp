#include "evaluator.hpp"

#include <algorithm>

#include "hashing.hpp"

namespace configmesh::detail {
namespace {

// Json's == already follows the specification: 18 equals 18.0, but true does not equal 1.
bool contains(const Json& list, const Json& value) {
  return std::any_of(list.begin(), list.end(),
                     [&](const Json& item) { return item == value; });
}

bool compare(Operator op, const Json& actual, const Json& expected) {
  switch (op) {
    case Operator::kEquals:
      return actual == expected;
    case Operator::kNotEquals:
      return !(actual == expected);
    case Operator::kIn:
      return contains(expected, actual);
    case Operator::kNotIn:
      return !contains(expected, actual);
    case Operator::kContains:
      return actual.is_array() && contains(actual, expected);
    default:
      break;
  }

  if (!actual.is_number()) return false;
  const auto left = actual.get<double>();
  const auto right = expected.get<double>();
  switch (op) {
    case Operator::kGreaterThan:
      return left > right;
    case Operator::kGreaterThanOrEqual:
      return left >= right;
    case Operator::kLessThan:
      return left < right;
    case Operator::kLessThanOrEqual:
      return left <= right;
    default:
      return false;
  }
}

bool matches(const Condition& condition, const User& user) {
  const auto child_matches = [&](const Condition& child) { return matches(child, user); };
  const auto& children = condition.children;
  switch (condition.kind) {
    case Condition::Kind::kAll:
      return std::all_of(children.begin(), children.end(), child_matches);
    case Condition::Kind::kAny:
      return std::any_of(children.begin(), children.end(), child_matches);
    case Condition::Kind::kComparison:
      break;
  }

  // An unknown attribute matches nothing, not even not_equals or not_in.
  if (condition.attribute == "user_id") {
    return !user.id.empty() && compare(condition.op, user.id, condition.value);
  }
  const auto found = user.attributes.find(condition.attribute);
  if (found == user.attributes.end() || found->is_null()) return false;
  return compare(condition.op, *found, condition.value);
}

void roll_out(Evaluation& result, const Flag& flag, std::string_view flag_key, const User& user,
              int percentage, Reason reason) {
  result.reason = reason;
  result.rollout_percentage = percentage;
  if (!user.id.empty()) {
    result.bucket = get_bucket(flag_key, user.id);
    result.enabled = *result.bucket < percentage;
  } else {
    // Without a user there is no bucket, but 0% and 100% do not need one.
    result.enabled = percentage == 100;
    if (percentage > 0 && percentage < 100) result.reason = Reason::kUserIdRequired;
  }
  result.value = result.enabled ? flag.value : flag.default_value;
}

}  // namespace

Evaluation evaluate(const Snapshot& snapshot, std::string_view flag_key, const User& user) {
  Evaluation result;
  result.config_version = snapshot.version;

  const auto found = snapshot.flags.find(flag_key);
  if (found == snapshot.flags.end()) {
    result.reason = Reason::kFlagNotFound;
    return result;
  }
  const Flag& flag = found->second;
  if (!flag.enabled) {
    result.reason = Reason::kFlagDisabled;
    result.value = flag.default_value;
    return result;
  }

  for (const Rule& rule : flag.rules) {
    if (matches(rule.condition, user)) {
      result.rule_key = rule.key;
      roll_out(result, flag, flag_key, user, rule.rollout_percentage, Reason::kTargetingRule);
      return result;
    }
  }
  roll_out(result, flag, flag_key, user, flag.rollout_percentage, Reason::kPercentageRollout);
  return result;
}

}  // namespace configmesh::detail
