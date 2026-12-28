#pragma once

#include <functional>
#include <map>
#include <string>
#include <vector>

#include "configmesh/client.hpp"

namespace configmesh::detail {

enum class Operator {
  kEquals,
  kNotEquals,
  kIn,
  kNotIn,
  kContains,
  kGreaterThan,
  kGreaterThanOrEqual,
  kLessThan,
  kLessThanOrEqual,
};

struct Condition {
  enum class Kind { kAll, kAny, kComparison };

  Kind kind = Kind::kComparison;
  std::vector<Condition> children;  // For kAll and kAny.
  std::string attribute;            // The rest is for kComparison.
  Operator op = Operator::kEquals;
  Json value;
};

struct Rule {
  std::string key;
  Condition condition;
  int rollout_percentage = 100;
};

struct Flag {
  bool enabled = false;
  Json value;
  Json default_value;
  int rollout_percentage = 100;
  std::vector<Rule> rules;
};

/// One complete configuration. Never modified after it has been parsed.
struct Snapshot {
  int version = 0;
  std::map<std::string, Flag, std::less<>> flags;
};

/// Reads a response of the configuration endpoint. Throws Error unless every part of
/// it is understood, so a damaged or unsupported configuration is never used.
Snapshot parse_snapshot(const std::string& body);

}  // namespace configmesh::detail
