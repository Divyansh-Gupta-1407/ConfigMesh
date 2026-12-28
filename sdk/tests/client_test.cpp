#include "configmesh/client.hpp"

#include <gtest/gtest.h>

#include <atomic>
#include <thread>
#include <vector>

#include "http_server.hpp"

namespace configmesh {
namespace {

/// A configuration in which every flag's state is tied to the version number.
std::string response(int version, bool enabled = true) {
  const auto flag = [&](const Json& value, const Json& default_value) {
    return Json{{"enabled", enabled},
                {"value", value},
                {"default_value", default_value},
                {"rollout_percentage", 100},
                {"rules", Json::array()}};
  };
  const Json flags = {{"on", flag(true, false)}, {"timeout", flag(version, 30)}};
  return Json{{"version", version}, {"snapshot", {{"schema_version", 2}, {"flags", flags}}}}
      .dump();
}

class ClientTest : public testing::Test {
 protected:
  Options options() const {
    Options options;
    options.base_url = server.url();
    options.organization_id = "org";
    options.environment = "production";
    options.timeout = std::chrono::milliseconds(2000);
    return options;
  }

  HttpServer server;
};

TEST_F(ClientTest, UsesFallbacksBeforeInitialization) {
  const Client client(options());
  EXPECT_FALSE(client.is_enabled("on"));
  EXPECT_TRUE(client.is_enabled("on", {}, true));
  EXPECT_EQ(client.get_value("timeout", {}, 10), 10);
  EXPECT_EQ(client.evaluate("on").reason, Reason::kClientNotReady);
  EXPECT_EQ(client.config_version(), std::nullopt);
  EXPECT_EQ(server.request_count(), 0);
}

TEST_F(ClientTest, EvaluatesLocallyAfterOneDownload) {
  server.respond(200, response(4));
  Client client(options());
  client.initialize();
  server.stop();

  for (int i = 0; i < 1000; ++i) {
    EXPECT_TRUE(client.is_enabled("on", User{"user_" + std::to_string(i), {{"country", "IN"}}}));
  }
  EXPECT_EQ(client.get_value("timeout"), 4);
  EXPECT_EQ(client.config_version(), 4);
  EXPECT_EQ(server.request_count(), 1);
}

TEST_F(ClientTest, UsesFallbackOnlyWhenThereIsNoAnswer) {
  server.respond(200, response(1, false));
  Client client(options());
  client.initialize();
  EXPECT_FALSE(client.is_enabled("on", {}, true)) << "a disabled flag is an answer";
  EXPECT_EQ(client.get_value("timeout", {}, 10), 30);
  EXPECT_TRUE(client.is_enabled("unknown", {}, true));
  EXPECT_EQ(client.get_value("unknown", {}, "x"), "x");
  EXPECT_EQ(client.get_value("timeout", {}, "text"), "text") << "different type";
  EXPECT_EQ(client.get_value("timeout", {}, 1.5), 30) << "all numbers are one type";
}

TEST_F(ClientTest, SendsPathAndApiKey) {
  server.respond(200, response(1));
  Options with_key = options();
  with_key.base_url += "/";
  with_key.environment = "a/b c";
  with_key.api_key = "secret";
  Client(with_key).initialize();
  const std::string request = server.last_request();
  EXPECT_EQ(request.rfind(
                "GET /api/v1/organizations/org/environments/a%2Fb%20c/configuration HTTP/1.1", 0),
            0u)
      << request;
  EXPECT_NE(request.find("Authorization: Bearer secret\r\n"), std::string::npos);

  Client(options()).initialize();
  EXPECT_EQ(server.last_request().find("Authorization"), std::string::npos);
}

TEST_F(ClientTest, FailedDownloadKeepsExistingConfiguration) {
  server.respond(200, response(4));
  Options short_timeout = options();
  short_timeout.timeout = std::chrono::milliseconds(200);
  Client client(short_timeout);
  client.initialize();

  const auto expect_failure = [&](const char* situation) {
    EXPECT_THROW(client.initialize(), Error) << situation;
    EXPECT_EQ(client.config_version(), 4) << situation;
    EXPECT_TRUE(client.is_enabled("on")) << situation;
  };
  server.respond(503, response(5));
  expect_failure("error status");
  server.respond(302, response(5));
  expect_failure("redirect");
  server.respond(200, "{\"version\": 5}");
  expect_failure("incomplete configuration");
  server.respond_truncated(response(5));
  expect_failure("connection lost");
  server.respond(200, response(5), std::chrono::milliseconds(600));
  expect_failure("timeout");
  server.stop();
  expect_failure("server down");
}

TEST_F(ClientTest, InitializeAgainLoadsNewerConfiguration) {
  server.respond(200, response(1));
  Client client(options());
  client.initialize();
  server.respond(200, response(2, false));
  client.initialize();
  EXPECT_EQ(client.config_version(), 2);
  EXPECT_FALSE(client.is_enabled("on"));
}

TEST_F(ClientTest, EvaluationsDuringUpdatesSeeOneCompleteVersion) {
  server.respond(200, response(1));
  Client client(options());
  client.initialize();

  std::atomic<bool> done{false};
  std::atomic<int> mixed{0};
  std::vector<std::thread> readers;
  for (int i = 0; i < 4; ++i) {
    readers.emplace_back([&] {
      while (!done) {
        const Evaluation result = client.evaluate("timeout", {"user"});
        if (result.value != *result.config_version) ++mixed;
      }
    });
  }
  for (int version = 2; version <= 50; ++version) {
    server.respond(200, response(version));
    client.initialize();
  }
  done = true;
  for (std::thread& reader : readers) reader.join();
  EXPECT_EQ(mixed, 0);
  EXPECT_EQ(client.config_version(), 50);
}

TEST_F(ClientTest, RejectsUnusableOptions) {
  const std::vector<void (*)(Options&)> changes = {
      [](Options& o) { o.base_url.clear(); },
      [](Options& o) { o.organization_id.clear(); },
      [](Options& o) { o.environment.clear(); },
      [](Options& o) { o.timeout = std::chrono::milliseconds(0); },
      [](Options& o) { o.api_key = "key\r\nX-Injected: 1"; },
  };
  for (const auto change : changes) {
    Options invalid = options();
    change(invalid);
    EXPECT_THROW(Client{invalid}, std::invalid_argument);
  }
  Options wrong_protocol = options();
  wrong_protocol.base_url = "file:///etc/passwd?";
  EXPECT_THROW(Client(wrong_protocol).initialize(), Error);
}

}  // namespace
}  // namespace configmesh
