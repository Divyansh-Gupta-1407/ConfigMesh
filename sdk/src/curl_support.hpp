// Shared helpers for using libcurl, a C library, safely from C++.
#pragma once

#include <curl/curl.h>

#include <memory>
#include <string>

namespace configmesh::detail {

// RAII: these release libcurl's resources on every path, including exceptions.
struct CurlDeleter {
  void operator()(CURL* handle) const { curl_easy_cleanup(handle); }
  void operator()(curl_slist* list) const { curl_slist_free_all(list); }
  void operator()(char* text) const { curl_free(text); }
};
// Separate, because CURL and CURLM are the same type (void) to the compiler.
struct CurlMultiDeleter {
  void operator()(CURLM* handle) const { curl_multi_cleanup(handle); }
};
using CurlHandle = std::unique_ptr<CURL, CurlDeleter>;
using CurlMultiHandle = std::unique_ptr<CURLM, CurlMultiDeleter>;
using CurlHeaders = std::unique_ptr<curl_slist, CurlDeleter>;
using CurlText = std::unique_ptr<char, CurlDeleter>;

/// Initializes libcurl if necessary. Call before using any other part of it.
void initialize_curl();

/// A handle with the settings that every request of the SDK shares.
CurlHandle create_curl_handle(const std::string& url);

void append_header(CurlHeaders& headers, const std::string& header);

/// Adds the API key, if there is one.
void append_authorization(CurlHeaders& headers, const std::string& api_key);

}  // namespace configmesh::detail
