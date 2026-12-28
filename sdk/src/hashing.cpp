#include "hashing.hpp"

#include <cstddef>
#include <string>

namespace configmesh::detail {
namespace {

std::uint32_t rotate_left(std::uint32_t value, int bits) {
  return (value << bits) | (value >> (32 - bits));
}

std::uint32_t scramble(std::uint32_t block) {
  block *= 0xCC9E2D51u;
  block = rotate_left(block, 15);
  return block * 0x1B873593u;
}

// Combines bytes explicitly, so the result does not depend on the processor's byte order.
std::uint32_t read_little_endian(std::string_view bytes) {
  std::uint32_t value = 0;
  for (std::size_t i = 0; i < bytes.size(); ++i) {
    value |= static_cast<std::uint32_t>(static_cast<unsigned char>(bytes[i])) << (8 * i);
  }
  return value;
}

}  // namespace

std::uint32_t murmur3_32(std::string_view data) {
  std::uint32_t state = 0;
  const std::size_t full_blocks_end = data.size() - data.size() % 4;
  for (std::size_t start = 0; start < full_blocks_end; start += 4) {
    state ^= scramble(read_little_endian(data.substr(start, 4)));
    state = rotate_left(state, 13);
    state = state * 5 + 0xE6546B64u;
  }

  // The last 0 to 3 bytes. Zero remaining bytes leave the state unchanged.
  state ^= scramble(read_little_endian(data.substr(full_blocks_end)));

  state ^= static_cast<std::uint32_t>(data.size());
  state ^= state >> 16;
  state *= 0x85EBCA6Bu;
  state ^= state >> 13;
  state *= 0xC2B2AE35u;
  state ^= state >> 16;
  return state;
}

int get_bucket(std::string_view flag_key, std::string_view user_id) {
  std::string text;
  text.reserve(flag_key.size() + 1 + user_id.size());
  text.append(flag_key).append(":").append(user_id);
  return static_cast<int>(murmur3_32(text) % 100);
}

}  // namespace configmesh::detail
