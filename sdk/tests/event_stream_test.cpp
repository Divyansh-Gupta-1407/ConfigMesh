#include "event_stream.hpp"

#include <gtest/gtest.h>

#include <thread>

#include "http_server.hpp"
#include "responses.hpp"

namespace configmesh {
namespace {

using detail::EventParser;
using detail::EventStream;
using std::chrono::milliseconds;
using Clock = std::chrono::steady_clock;

TEST(EventParserTest, ReadsEventsCutAtAnyPosition) {
  const std::string text = ": heartbeat\n\n" + announcement(3) + announcement(12);
  for (std::size_t first = 0; first <= text.size(); ++first) {
    for (std::size_t second = first; second <= text.size(); ++second) {
      EventParser parser;
      int newest = 0;
      for (const auto& piece : {text.substr(0, first), text.substr(first, second - first),
                                text.substr(second)}) {
        newest = std::max(newest, parser.feed(piece).value_or(0));
      }
      ASSERT_EQ(newest, 12) << first << " " << second;
    }
  }
}

TEST(EventParserTest, AcceptsVariationsOfTheFormat) {
  EXPECT_EQ(EventParser().feed(
                "event:configuration_updated\r\ndata:{\"version\":\r\ndata:7}\r\n\r\n"),
            7);
}

TEST(EventParserTest, IgnoresWhatItDoesNotKnow) {
  for (const char* text : {
           "event: something_else\ndata: {\"version\": 7}\n\n",
           "data: {\"version\": 7}\n\n",
           "event: configuration_updated\ndata: {\"version\": \"7\"}\n\n",
           "event: configuration_updated\ndata: {}\n\n",
           "event: configuration_updated\ndata: broken\n\n",
           "event: configuration_updated\ndata: 7\n\n",
           "event: configuration_updated\ndata: {\"version\": 7}\n",
       }) {
    EXPECT_EQ(EventParser().feed(text), std::nullopt) << text;
  }
}

TEST(EventParserTest, RejectsEndlessLinesAndEvents) {
  EventParser lines;
  EXPECT_THROW(for (int i = 0; i < 100; ++i) lines.feed(std::string(1000, 'x')), Error);
  EventParser events;
  EXPECT_THROW(
      for (int i = 0; i < 100; ++i) events.feed("data: " + std::string(1000, 'x') + "\n"), Error);
}

TEST(EventStreamTest, ClosesWhenNothingArrives) {
  HttpServer server;
  server.set_stream_greeting(announcement(1));
  EventStream stream(server.url() + "/events", "", milliseconds(2000), milliseconds(300));
  stream.open();
  const auto start = Clock::now();
  std::optional<int> announced;
  while (stream.is_open() && Clock::now() - start < milliseconds(5000)) {
    if (const auto version = stream.wait(milliseconds(50))) announced = version;
  }
  EXPECT_EQ(announced, 1);
  EXPECT_FALSE(stream.is_open());
  EXPECT_GE(Clock::now() - start, milliseconds(300));
}

// The connection may end between two calls of wait(). Nothing would end a pause that
// started after that, so the client would not reconnect until its next regular check.
TEST(EventStreamTest, EndBetweenWaitsIsReportedAtOnce) {
  HttpServer server;
  server.set_stream_greeting(announcement(1));
  EventStream stream(server.url() + "/events", "", milliseconds(2000), milliseconds(5000));
  stream.open();
  while (!stream.wait(milliseconds(100))) ASSERT_TRUE(stream.is_open());

  server.close_streams();
  std::this_thread::sleep_for(milliseconds(200));  // Until the end has certainly arrived.
  const auto start = std::chrono::steady_clock::now();
  stream.wait(milliseconds(3000));
  EXPECT_FALSE(stream.is_open());
  EXPECT_LT(std::chrono::steady_clock::now() - start, milliseconds(1500));
}

TEST(EventStreamTest, ClosesOnErrorStatus) {
  HttpServer server;
  server.respond(404, announcement(1));
  EventStream stream(server.url() + "/missing", "", milliseconds(2000), milliseconds(5000));
  stream.open();
  const auto start = Clock::now();
  while (stream.is_open() && Clock::now() - start < milliseconds(4000)) {
    EXPECT_EQ(stream.wait(milliseconds(50)), std::nullopt);
  }
  EXPECT_FALSE(stream.is_open());
}

TEST(EventStreamTest, WakeEndsWaitingWithoutConnection) {
  EventStream stream("http://127.0.0.1:1", "", milliseconds(1000), milliseconds(1000));
  std::thread waker([&] {
    std::this_thread::sleep_for(milliseconds(50));
    stream.wake();
  });
  const auto start = Clock::now();
  stream.wait(milliseconds(30000));
  EXPECT_LT(Clock::now() - start, milliseconds(5000));
  waker.join();
}

}  // namespace
}  // namespace configmesh
