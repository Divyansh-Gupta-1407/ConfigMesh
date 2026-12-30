#include "curl_support.hpp"

#include "configmesh/client.hpp"

namespace configmesh::detail {

void initialize_curl() {
  // C++ runs this once, even if several threads arrive together.
  static const CURLcode result = curl_global_init(CURL_GLOBAL_DEFAULT);
  if (result != CURLE_OK) throw Error("libcurl could not be initialized");
}

CurlHandle create_curl_handle(const std::string& url) {
  initialize_curl();
  CurlHandle handle(curl_easy_init());
  if (!handle) throw Error("out of memory");
  curl_easy_setopt(handle.get(), CURLOPT_URL, url.c_str());
  curl_easy_setopt(handle.get(), CURLOPT_PROTOCOLS_STR, "http,https");
  curl_easy_setopt(handle.get(), CURLOPT_NOSIGNAL, 1L);  // Required in programs with threads.
  return handle;
}

void append_header(CurlHeaders& headers, const std::string& header) {
  curl_slist* extended = curl_slist_append(headers.get(), header.c_str());
  if (extended == nullptr) throw Error("out of memory");
  // The new list includes the old one, so the old pointer must not be freed.
  static_cast<void>(headers.release());
  headers.reset(extended);
}

void append_authorization(CurlHeaders& headers, const std::string& api_key) {
  if (!api_key.empty()) append_header(headers, "Authorization: Bearer " + api_key);
}

}  // namespace configmesh::detail
