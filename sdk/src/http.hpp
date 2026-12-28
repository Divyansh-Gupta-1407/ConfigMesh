#pragma once

#include <chrono>
#include <string>

namespace configmesh::detail {

/// Makes text safe to use as one part of a URL path.
std::string escape_url_part(const std::string& text);

/// Returns the body of a successful response. Throws Error for anything else.
std::string http_get(const std::string& url, const std::string& bearer_token,
                     std::chrono::milliseconds timeout);

}  // namespace configmesh::detail
