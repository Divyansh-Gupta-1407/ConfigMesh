#pragma once

#include <algorithm>
#include <chrono>
#include <random>

namespace configmesh::detail {

/// Pauses between attempts, which double after each failure up to a limit.
///
/// Half of each pause is random. Otherwise all applications that lost their connection
/// together would also return together, just when the backend is starting again.
class Backoff {
 public:
  using Milliseconds = std::chrono::milliseconds;

  Milliseconds next() {
    const auto half = limit_.count() / 2;
    std::uniform_int_distribution<Milliseconds::rep> extra(0, half);
    const Milliseconds pause(half + extra(random_));
    limit_ = std::min(limit_ * 2, kLongest);
    return pause;
  }

  void reset() { limit_ = kShortest; }

  static constexpr Milliseconds kShortest{500};
  static constexpr Milliseconds kLongest{30000};

 private:
  Milliseconds limit_ = kShortest;
  std::minstd_rand random_{std::random_device{}()};
};

}  // namespace configmesh::detail
