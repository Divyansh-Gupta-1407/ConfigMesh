#pragma once

#include <chrono>
#include <cstddef>
#include <optional>
#include <string>
#include <string_view>

#include "curl_support.hpp"

namespace configmesh::detail {

/// Reads the Server-Sent Events format, which may arrive cut at any position.
class EventParser {
 public:
  /// Returns the newest version announced in this piece, if any.
  /// Throws Error if the data cannot be an event stream.
  std::optional<int> feed(std::string_view piece);

 private:
  std::optional<int> read_line(std::string_view line);

  std::string line_;  // The start of a line whose end has not arrived yet.
  std::string event_;
  std::string data_;
};

/// A connection on which the backend announces new versions.
///
/// Belongs to one thread. Only wake() may be called from others.
class EventStream {
 public:
  /// The stream closes if nothing, not even a heartbeat, arrives for this long.
  EventStream(std::string url, std::string api_key, std::chrono::milliseconds connect_timeout,
              std::chrono::milliseconds silence_limit);
  ~EventStream();
  EventStream(const EventStream&) = delete;
  EventStream& operator=(const EventStream&) = delete;

  /// Starts connecting. Does nothing if the stream is already open.
  void open();
  bool is_open() const { return handle_ != nullptr; }

  /// Waits until a version is announced, the stream closes, wake() is called or the
  /// time is over. Also works as a plain, wakeable pause while the stream is closed.
  std::optional<int> wait(std::chrono::milliseconds limit);

  /// Ends a wait() that is running, or else the next one.
  void wake();

 private:
  static std::size_t receive(char* data, std::size_t size, std::size_t count, void* self);
  void transfer();
  void close();

  const std::string url_;
  const std::chrono::milliseconds connect_timeout_;
  const std::chrono::milliseconds silence_limit_;
  CurlHeaders headers_;
  CurlMultiHandle multi_;
  CurlHandle handle_;
  EventParser parser_;
  std::optional<int> announced_;
  std::chrono::steady_clock::time_point last_data_;
};

}  // namespace configmesh::detail
