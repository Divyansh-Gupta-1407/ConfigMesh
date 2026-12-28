#include "http.hpp"

#include <curl/curl.h>

#include <memory>

#include "configmesh/client.hpp"

namespace configmesh::detail {
namespace {

constexpr std::size_t kMaxResponseBytes = 64 * 1024 * 1024;

// RAII: these release libcurl's resources on every path, including exceptions.
struct CurlDeleter {
  void operator()(CURL* handle) const { curl_easy_cleanup(handle); }
  void operator()(curl_slist* list) const { curl_slist_free_all(list); }
  void operator()(char* text) const { curl_free(text); }
};
using Handle = std::unique_ptr<CURL, CurlDeleter>;
using Headers = std::unique_ptr<curl_slist, CurlDeleter>;
using EscapedText = std::unique_ptr<char, CurlDeleter>;

Handle create_handle() {
  // C++ runs this once, even if several threads arrive together.
  static const CURLcode global = curl_global_init(CURL_GLOBAL_DEFAULT);
  Handle handle(global == CURLE_OK ? curl_easy_init() : nullptr);
  if (!handle) throw Error("libcurl could not be initialized");
  return handle;
}

void append_header(Headers& headers, const std::string& header) {
  curl_slist* extended = curl_slist_append(headers.get(), header.c_str());
  if (extended == nullptr) throw Error("out of memory");
  // The new list includes the old one, so the old pointer must not be freed.
  static_cast<void>(headers.release());
  headers.reset(extended);
}

// Called by libcurl for each piece of the response. Any other return value aborts.
std::size_t append_body(char* data, std::size_t size, std::size_t count, void* target) {
  auto& body = *static_cast<std::string*>(target);
  const std::size_t bytes = size * count;
  if (body.size() + bytes > kMaxResponseBytes) return 0;
  try {
    body.append(data, bytes);
  } catch (...) {
    return 0;  // Exceptions must not pass through libcurl, which is C code.
  }
  return bytes;
}

}  // namespace

std::string escape_url_part(const std::string& text) {
  const Handle handle = create_handle();
  const EscapedText escaped(
      curl_easy_escape(handle.get(), text.c_str(), static_cast<int>(text.size())));
  if (!escaped) throw Error("out of memory");
  return escaped.get();
}

std::string http_get(const std::string& url, const std::string& bearer_token,
                     std::chrono::milliseconds timeout) {
  const Handle handle = create_handle();
  Headers headers;
  append_header(headers, "Accept: application/json");
  if (!bearer_token.empty()) append_header(headers, "Authorization: Bearer " + bearer_token);

  std::string body;
  char details[CURL_ERROR_SIZE] = "";
  CURL* curl = handle.get();
  curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
  curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers.get());
  curl_easy_setopt(curl, CURLOPT_PROTOCOLS_STR, "http,https");
  curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, static_cast<long>(timeout.count()));
  curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);  // Required in programs with threads.
  curl_easy_setopt(curl, CURLOPT_ERRORBUFFER, details);
  curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, append_body);
  curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);

  const CURLcode code = curl_easy_perform(curl);
  if (code != CURLE_OK) {
    const std::string reason = details[0] != '\0' ? details : curl_easy_strerror(code);
    throw Error("could not reach ConfigMesh: " + reason);
  }
  long status = 0;
  curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status);
  if (status != 200) throw Error("ConfigMesh answered with HTTP status " + std::to_string(status));
  return body;
}

}  // namespace configmesh::detail
