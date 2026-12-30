// A minimal HTTP server, so that client tests use real network connections.
#pragma once

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

class HttpServer {
 public:
  HttpServer() : socket_(::socket(AF_INET, SOCK_STREAM, 0)) {
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);  // Port 0: the system picks one.
    socklen_t length = sizeof(address);
    auto* generic = reinterpret_cast<sockaddr*>(&address);
    if (::bind(socket_, generic, length) != 0 || ::listen(socket_, 64) != 0 ||
        ::getsockname(socket_, generic, &length) != 0) {
      throw std::runtime_error("could not start the test server");
    }
    url_ = "http://127.0.0.1:" + std::to_string(ntohs(address.sin_port));
    thread_ = std::thread([this] { serve(); });
  }
  ~HttpServer() { stop(); }

  /// Closes the port, as if the backend had gone down.
  void stop() {
    if (!thread_.joinable()) return;
    ::shutdown(socket_, SHUT_RDWR);
    thread_.join();
    ::close(socket_);
    close_streams();
  }

  void respond(int status, std::string body, std::chrono::milliseconds delay = {}) {
    const std::lock_guard<std::mutex> lock(mutex_);
    status_ = status;
    body_ = std::move(body);
    delay_ = delay;
    declared_extra_bytes_ = 0;
  }

  /// Announces more bytes than it sends, like a connection lost during a download.
  void respond_truncated(std::string body) {
    respond(200, std::move(body));
    const std::lock_guard<std::mutex> lock(mutex_);
    declared_extra_bytes_ = 100;
  }

  /// The version for which a request with If-None-Match is answered with 304.
  void set_unchanged_version(int version) {
    const std::lock_guard<std::mutex> lock(mutex_);
    unchanged_header_ = "If-None-Match: \"" + std::to_string(version) + "\"\r\n";
  }

  /// Sent when a stream is opened, like the backend does with the current version.
  void set_stream_greeting(std::string text) {
    const std::lock_guard<std::mutex> lock(mutex_);
    greeting_ = std::move(text);
  }

  void send_to_streams(const std::string& text) {
    const std::lock_guard<std::mutex> lock(mutex_);
    for (const int stream : streams_) ::send(stream, text.data(), text.size(), MSG_NOSIGNAL);
  }

  void close_streams() {
    const std::lock_guard<std::mutex> lock(mutex_);
    for (const int stream : streams_) ::close(stream);
    streams_.clear();
  }

  /// How often a stream was opened. These do not count as requests.
  int stream_count() const { return stream_count_; }

  const std::string& url() const { return url_; }
  int request_count() const { return request_count_; }
  std::string last_request() const {
    const std::lock_guard<std::mutex> lock(mutex_);
    return last_request_;
  }

 private:
  void serve() {
    for (;;) {
      const int connection = ::accept(socket_, nullptr, nullptr);
      if (connection < 0) return;
      std::string request;
      char buffer[4096];
      while (request.find("\r\n\r\n") == std::string::npos) {
        const auto count = ::recv(connection, buffer, sizeof(buffer), 0);
        if (count <= 0) break;
        request.append(buffer, static_cast<std::size_t>(count));
      }
      if (request.find("/events HTTP/1.1\r\n") != std::string::npos) {
        const std::lock_guard<std::mutex> lock(mutex_);
        const std::string start =
            "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n" + greeting_;
        ::send(connection, start.data(), start.size(), MSG_NOSIGNAL);
        streams_.push_back(connection);
        ++stream_count_;
        continue;
      }
      ++request_count_;
      std::string response;
      std::chrono::milliseconds delay;
      {
        const std::lock_guard<std::mutex> lock(mutex_);
        last_request_ = request;
        delay = delay_;
        response = "HTTP/1.1 " + std::to_string(status_) + " Status\r\nContent-Length: " +
                   std::to_string(body_.size() + declared_extra_bytes_) +
                   "\r\nConnection: close\r\n\r\n" + body_;
        if (!unchanged_header_.empty() && request.find(unchanged_header_) != std::string::npos) {
          response = "HTTP/1.1 304 Not Modified\r\nConnection: close\r\n\r\n";
        }
      }
      std::this_thread::sleep_for(delay);
      ::send(connection, response.data(), response.size(), MSG_NOSIGNAL);
      ::close(connection);
    }
  }

  int socket_;
  std::string url_;
  std::thread thread_;
  std::atomic<int> request_count_{0};
  mutable std::mutex mutex_;
  int status_ = 200;
  std::string body_;
  std::chrono::milliseconds delay_{0};
  std::size_t declared_extra_bytes_ = 0;
  std::string last_request_;
  std::string unchanged_header_;
  std::string greeting_;
  std::vector<int> streams_;
  std::atomic<int> stream_count_{0};
};
