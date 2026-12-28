#pragma once

#include <cstdint>
#include <string_view>

namespace configmesh::detail {

/// MurmurHash3_x86_32 with seed 0.
std::uint32_t murmur3_32(std::string_view data);

/// The user's permanent bucket, 0 to 99, for this flag.
int get_bucket(std::string_view flag_key, std::string_view user_id);

}  // namespace configmesh::detail
