#pragma once

#include <optional>
#include <string>

#include "configmesh/client.hpp"

namespace configmesh::detail {

/// The copy on disk of the last configuration, for starting without the backend.
class SnapshotFile {
 public:
  /// Creates the directory if needed. Throws std::invalid_argument if it cannot be
  /// used, so that a mistake is noticed at the start and not during an outage.
  explicit SnapshotFile(const Options& options);

  /// Returns the stored response, or nothing if there is none.
  std::optional<std::string> read() const;

  /// Replaces the file in one step: after a crash, it holds the old or the new content,
  /// never a part. Throws Error on failure and then leaves the old content.
  void write(const std::string& body) const;

 private:
  std::string directory_;
  std::string path_;
};

}  // namespace configmesh::detail
