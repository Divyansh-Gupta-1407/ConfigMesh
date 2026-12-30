// Automatic updates: the background thread of the client.
#include <gtest/gtest.h>

#include <functional>
#include <thread>

#include "configmesh/client.hpp"
#include "http_server.hpp"
#include "responses.hpp"

namespace configmesh {
namespace {

using std::chrono::milliseconds;
using Clock = std::chrono::steady_clock;

bool eventually(const std::function<bool()>& condition) {
  const auto deadline = Clock::now() + milliseconds(5000);
  while (!condition()) {
    if (Clock::now() > deadline) return false;
    std::this_thread::sleep_for(milliseconds(5));
  }
  return true;
}

class UpdatesTest : public testing::Test {
 protected:
  UpdatesTest() {
    server.respond(200, response(1));
    server.set_stream_greeting(announcement(1));
  }

  /// By default the regular check never happens during a test.
  Options options(milliseconds reconcile_interval = std::chrono::hours(1)) const {
    Options options;
    options.base_url = server.url();
    options.organization_id = "org";
    options.environment = "production";
    options.api_key = "secret";
    options.timeout = milliseconds(2000);
    options.reconcile_interval = reconcile_interval;
    return options;
  }

  HttpServer server;
};

TEST_F(UpdatesTest, AnnouncedVersionIsLoaded) {
  Client client(options());
  EXPECT_FALSE(client.receives_updates());
  client.initialize();
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  EXPECT_EQ(server.request_count(), 1) << "the current version is not downloaded twice";

  for (int version = 2; version <= 5; ++version) {
    server.respond(200, response(version));
    server.send_to_streams(announcement(version));
    ASSERT_TRUE(eventually([&] { return client.config_version() == version; })) << version;
  }
  EXPECT_EQ(client.get_value("timeout"), 5);
  EXPECT_EQ(server.request_count(), 5);
  EXPECT_EQ(server.stream_count(), 1);
}

TEST_F(UpdatesTest, KnownAndOlderVersionsAreIgnored) {
  server.respond(200, response(5));
  server.set_stream_greeting(announcement(5));
  Client client(options());
  client.initialize();
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  for (const int version : {5, 4, 5, 1}) server.send_to_streams(announcement(version));

  server.respond(200, response(6));
  server.send_to_streams(announcement(6));
  ASSERT_TRUE(eventually([&] { return client.config_version() == 6; }));
  EXPECT_EQ(server.request_count(), 2) << "only the start and version 6 caused a download";
}

TEST_F(UpdatesTest, ChangeBetweenDownloadAndStreamIsNoticed) {
  server.set_stream_greeting(announcement(2));
  Client client(options());
  server.respond(200, response(1));
  client.initialize();
  server.respond(200, response(2));
  // The greeting may arrive before version 2 is available; then only a new
  // announcement can help, so send it again.
  EXPECT_TRUE(eventually([&] {
    server.send_to_streams(announcement(2));
    return client.config_version() == 2;
  }));
}

TEST_F(UpdatesTest, RegularCheckFindsChangeWithoutAnnouncement) {
  Client client(options(milliseconds(50)));
  client.initialize();
  server.respond(200, response(2));
  EXPECT_TRUE(eventually([&] { return client.config_version() == 2; }));
}

TEST_F(UpdatesTest, LostStreamIsOpenedAgainAtTheRegularCheck) {
  Client client(options(milliseconds(300)));
  client.initialize();
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  server.close_streams();
  EXPECT_TRUE(eventually([&] { return !client.receives_updates(); }));
  EXPECT_TRUE(eventually([&] { return client.receives_updates(); }));
  EXPECT_GE(server.stream_count(), 2);
}

TEST_F(UpdatesTest, FailedUpdateKeepsConfigurationUntilAnUpdateWorks) {
  Client client(options(milliseconds(100)));
  client.initialize();
  server.respond(500, "");
  server.send_to_streams(announcement(2));
  const int before = server.request_count();
  ASSERT_TRUE(eventually([&] { return server.request_count() >= before + 3; }));
  EXPECT_EQ(client.config_version(), 1);
  EXPECT_TRUE(client.is_enabled("on"));

  server.respond(200, response(2));
  EXPECT_TRUE(eventually([&] { return client.config_version() == 2; }));
}

TEST_F(UpdatesTest, CanBeSwitchedOff) {
  Options manual = options(milliseconds(10));
  manual.automatic_updates = false;
  Client client(manual);
  client.initialize();
  std::this_thread::sleep_for(milliseconds(100));
  EXPECT_EQ(server.request_count(), 1);
  EXPECT_EQ(server.stream_count(), 0);
}

TEST_F(UpdatesTest, DestructionIsQuickInEveryState) {
  const auto destruction_time = [&](const std::function<void(Client&)>& prepare) {
    auto client = std::make_unique<Client>(options());
    client->initialize();
    prepare(*client);
    const auto start = Clock::now();
    client.reset();
    return Clock::now() - start;
  };
  const auto limit = milliseconds(1500);
  EXPECT_LT(destruction_time([](Client&) {}), limit) << "while connecting";
  EXPECT_LT(destruction_time([](Client& client) {
              eventually([&] { return client.receives_updates(); });
            }),
            limit)
      << "with an open stream";
  EXPECT_LT(destruction_time([&](Client& client) {
              eventually([&] { return client.receives_updates(); });
              server.close_streams();
              eventually([&] { return !client.receives_updates(); });
            }),
            limit)
      << "without a stream";
}

TEST_F(UpdatesTest, SeveralThreadsMayInitializeAndEvaluate) {
  Client client(options(milliseconds(5)));
  std::vector<std::thread> threads;
  for (int i = 0; i < 4; ++i) {
    threads.emplace_back([&] {
      for (int j = 0; j < 20; ++j) {
        client.initialize();
        EXPECT_TRUE(client.is_enabled("on", {"user"}));
      }
    });
  }
  for (std::thread& thread : threads) thread.join();
}

}  // namespace
}  // namespace configmesh
