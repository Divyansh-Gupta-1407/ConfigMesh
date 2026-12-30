#include "http.hpp"

#include "configmesh/client.hpp"
#include "curl_support.hpp"

namespace configmesh::detail {
namespace {

constexpr std::size_t kMaxResponseBytes = 64 * 1024 * 1024;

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

// Called by libcurl about once per second, even while nothing arrives. Non-zero aborts.
int check_cancelled(void* cancelled, curl_off_t, curl_off_t, curl_off_t, curl_off_t) {
  return *static_cast<const std::atomic<bool>*>(cancelled) ? 1 : 0;
}

}  // namespace

std::optional<std::string> download_configuration(const ConfigurationRequest& request,
                                                  const std::atomic<bool>& cancelled) {
  CurlHeaders headers;
  append_header(headers, "Accept: application/json");
  append_authorization(headers, request.api_key);
  if (request.known_version) {
    append_header(headers, "If-None-Match: \"" + std::to_string(*request.known_version) + "\"");
  }

  std::string body;
  char details[CURL_ERROR_SIZE] = "";
  const CurlHandle handle = create_curl_handle(request.url);
  CURL* curl = handle.get();
  curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers.get());
  curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, static_cast<long>(request.timeout.count()));
  curl_easy_setopt(curl, CURLOPT_ERRORBUFFER, details);
  curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, append_body);
  curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);
  curl_easy_setopt(curl, CURLOPT_NOPROGRESS, 0L);
  curl_easy_setopt(curl, CURLOPT_XFERINFOFUNCTION, check_cancelled);
  curl_easy_setopt(curl, CURLOPT_XFERINFODATA, &cancelled);

  const CURLcode code = curl_easy_perform(curl);
  if (code != CURLE_OK) {
    const std::string reason = details[0] != '\0' ? details : curl_easy_strerror(code);
    throw Error("could not reach ConfigMesh: " + reason);
  }
  long status = 0;
  curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status);
  if (status == 304 && request.known_version) return std::nullopt;
  if (status != 200) throw Error("ConfigMesh answered with HTTP status " + std::to_string(status));
  return body;
}

std::string escape_url_part(const std::string& text) {
  initialize_curl();
  // The handle argument has been unused since libcurl 7.82.
  const CurlText escaped(curl_easy_escape(nullptr, text.c_str(), static_cast<int>(text.size())));
  if (!escaped) throw Error("out of memory");
  return escaped.get();
}

}  // namespace configmesh::detail
