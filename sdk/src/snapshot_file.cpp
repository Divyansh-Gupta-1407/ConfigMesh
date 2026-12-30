#include "snapshot_file.hpp"

#include <unistd.h>

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <utility>

#include "http.hpp"

namespace configmesh::detail {
namespace {

/// A file descriptor that is always closed.
class Descriptor {
 public:
  explicit Descriptor(int value) : value_(value) {}
  ~Descriptor() { close(); }
  Descriptor(const Descriptor&) = delete;
  Descriptor& operator=(const Descriptor&) = delete;

  int get() const { return value_; }
  bool close() {
    if (value_ < 0) return true;
    return ::close(std::exchange(value_, -1)) == 0;
  }

 private:
  int value_;
};

bool write_all(int file, const std::string& text) {
  std::size_t written = 0;
  while (written < text.size()) {
    const ssize_t count = ::write(file, text.data() + written, text.size() - written);
    if (count < 0 && errno == EINTR) continue;
    if (count <= 0) return false;
    written += static_cast<std::size_t>(count);
  }
  return true;
}

}  // namespace

SnapshotFile::SnapshotFile(const Options& options)
    : directory_(options.cache_directory),
      // Escaping removes "/" and "+", so names cannot leave the directory or collide.
      path_(directory_ + "/" + escape_url_part(options.organization_id) + "+" +
            escape_url_part(options.environment) + ".json") {
  std::error_code error;
  std::filesystem::create_directories(directory_, error);
  if (error || ::access(directory_.c_str(), R_OK | W_OK | X_OK) != 0) {
    throw std::invalid_argument("cache_directory cannot be used: " + directory_);
  }
}

std::optional<std::string> SnapshotFile::read() const {
  std::ifstream file(path_, std::ios::binary);
  if (!file) return std::nullopt;
  return std::string(std::istreambuf_iterator<char>(file), {});
}

void SnapshotFile::write(const std::string& body) const {
  // Several processes may share the directory, so each writes to a file of its own.
  // mkstemp makes it readable only for this user: configurations may be sensitive.
  std::string temporary = path_ + ".XXXXXX";
  Descriptor file(::mkstemp(temporary.data()));
  if (file.get() < 0) throw Error("could not create a file in " + directory_);
  // fsync before rename: otherwise a power failure could leave an empty file.
  if (!write_all(file.get(), body) || ::fsync(file.get()) != 0 || !file.close() ||
      ::rename(temporary.c_str(), path_.c_str()) != 0) {
    const std::string reason = std::strerror(errno);
    ::unlink(temporary.c_str());
    throw Error("could not save the configuration: " + reason);
  }
}

}  // namespace configmesh::detail
