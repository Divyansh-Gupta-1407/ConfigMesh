#pragma once

#include <string_view>

#include "snapshot.hpp"

namespace configmesh::detail {

/// Decides whether a user receives a flag, as specified in docs/architecture/evaluation.md.
Evaluation evaluate(const Snapshot& snapshot, std::string_view flag_key, const User& user);

}  // namespace configmesh::detail
