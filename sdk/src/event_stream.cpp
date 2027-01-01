#include "event_stream.hpp"

#include <algorithm>
#include <utility>

#include "configmesh/client.hpp"

namespace configmesh::detail {
namespace {

// Real events are far smaller. Protects memory if the server is not ConfigMesh.
constexpr std::size_t kMaxEventBytes = 64 * 1024;

}  // namespace

std::optional<int> EventParser::feed(std::string_view piece) {
  std::optional<int> newest;
  while (!piece.empty()) {
    const std::size_t end = piece.find('\n');
    if (line_.size() + std::min(end, piece.size()) + data_.size() > kMaxEventBytes) {
      throw Error("an event is too large");
    }
    if (end == std::string_view::npos) {
      line_.append(piece);
      break;
    }
    line_.append(piece.substr(0, end));
    piece.remove_prefix(end + 1);
    if (!line_.empty() && line_.back() == '\r') line_.pop_back();
    if (const auto version = read_line(line_)) newest = std::max(newest.value_or(0), *version);
    line_.clear();
  }
  return newest;
}

std::optional<int> EventParser::read_line(std::string_view line) {
  if (!line.empty()) {
    const std::size_t colon = line.find(':');
    const std::string_view field = line.substr(0, colon);
    std::string_view value = colon == std::string_view::npos ? "" : line.substr(colon + 1);
    if (!value.empty() && value.front() == ' ') value.remove_prefix(1);
    if (field == "event") event_ = value;
    if (field == "data") data_.append(value).append("\n");
    return std::nullopt;  // Other fields, and comments (an empty field), have no meaning here.
  }

  // An empty line ends the event.
  const std::string event = std::exchange(event_, {});
  const std::string data = std::exchange(data_, {});
  if (event != "configuration_updated") return std::nullopt;
  const Json json = Json::parse(data, nullptr, /*allow_exceptions=*/false);
  if (!json.is_object()) return std::nullopt;
  const auto version = json.find("version");
  if (version == json.end() || !version->is_number_integer()) return std::nullopt;
  return version->get<int>();
}

EventStream::EventStream(std::string url, std::string api_key,
                         std::chrono::milliseconds connect_timeout,
                         std::chrono::milliseconds silence_limit)
    : url_(std::move(url)), connect_timeout_(connect_timeout), silence_limit_(silence_limit) {
  initialize_curl();
  append_header(headers_, "Accept: text/event-stream");
  append_authorization(headers_, api_key);
  multi_.reset(curl_multi_init());
  if (!multi_) throw Error("out of memory");
}

EventStream::~EventStream() { close(); }

void EventStream::open() {
  if (is_open()) return;
  CurlHandle handle = create_curl_handle(url_);
  curl_easy_setopt(handle.get(), CURLOPT_HTTPHEADER, headers_.get());
  curl_easy_setopt(handle.get(), CURLOPT_CONNECTTIMEOUT_MS,
                   static_cast<long>(connect_timeout_.count()));
  curl_easy_setopt(handle.get(), CURLOPT_WRITEFUNCTION, receive);
  curl_easy_setopt(handle.get(), CURLOPT_WRITEDATA, this);
  if (curl_multi_add_handle(multi_.get(), handle.get()) != CURLM_OK) {
    throw Error("could not open the event stream");
  }
  handle_ = std::move(handle);
  parser_ = EventParser();
  last_data_ = std::chrono::steady_clock::now();
}

void EventStream::close() {
  if (!is_open()) return;
  curl_multi_remove_handle(multi_.get(), handle_.get());
  handle_.reset();
}

std::optional<int> EventStream::wait(std::chrono::milliseconds limit) {
  const bool was_open = is_open();
  transfer();
  // If the stream just closed, nothing would end the pause: the caller must know now.
  if (!announced_ && is_open() == was_open) {
    // Never longer than a second, so that silence is noticed in time.
    const auto pause = std::clamp(limit, std::chrono::milliseconds(0),
                                  std::chrono::milliseconds(is_open() ? 1000 : 60000));
    curl_multi_poll(multi_.get(), nullptr, 0, static_cast<int>(pause.count()), nullptr);
    transfer();
  }
  return std::exchange(announced_, std::nullopt);
}

void EventStream::wake() { curl_multi_wakeup(multi_.get()); }

void EventStream::transfer() {
  if (!is_open()) return;
  int running = 0;
  const CURLMcode code = curl_multi_perform(multi_.get(), &running);
  const auto silence = std::chrono::steady_clock::now() - last_data_;
  if (code != CURLM_OK || running == 0 || silence > silence_limit_) close();
}

// Called by libcurl during transfer(). Any return value but the size ends the stream.
std::size_t EventStream::receive(char* data, std::size_t size, std::size_t count, void* self) {
  auto& stream = *static_cast<EventStream*>(self);
  const std::size_t bytes = size * count;
  try {
    long status = 0;
    curl_easy_getinfo(stream.handle_.get(), CURLINFO_RESPONSE_CODE, &status);
    if (status != 200) return 0;
    stream.last_data_ = std::chrono::steady_clock::now();
    if (const auto version = stream.parser_.feed({data, bytes})) stream.announced_ = version;
  } catch (...) {
    return 0;  // Exceptions must not pass through libcurl, which is C code.
  }
  return bytes;
}

}  // namespace configmesh::detail
