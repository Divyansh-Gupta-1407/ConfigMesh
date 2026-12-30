// Outages: reconnection, and starting from the copy on disk.
#include <gtest/gtest.h>
#include <sys/stat.h>

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <memory>

#include "backoff.hpp"
#include "configmesh/client.hpp"
#include "eventually.hpp"
#include "http_server.hpp"
#include "responses.hpp"

namespace configmesh {
namespace {

namespace fs = std::filesystem;
using std::chrono::milliseconds;

class RecoveryTest : public testing::Test {
 protected:
  RecoveryTest() {
    std::string name = (fs::temp_directory_path() / "configmesh-test-XXXXXX").string();
    if (::mkdtemp(name.data()) == nullptr) throw std::runtime_error("no temporary directory");
    directory = name;
    server.respond(200, response(1));
    server.set_stream_greeting(announcement(1));
  }
  ~RecoveryTest() override { fs::remove_all(directory); }

  /// The regular check never happens during a test, so only retries can help.
  Options options() const {
    Options options;
    options.base_url = server.url();
    options.api_key = "cmk_id_secret";
    options.timeout = milliseconds(2000);
    options.reconcile_interval = std::chrono::hours(1);
    options.cache_directory = (directory / "cache").string();
    return options;
  }

  Options manual_options() const {
    Options manual = options();
    manual.automatic_updates = false;
    return manual;
  }

  fs::path copy() const { return directory / "cache" / "cmk_id.json"; }

  std::string read_copy() const {
    std::ifstream file(copy());
    return {std::istreambuf_iterator<char>(file), {}};
  }

  void write_copy(const std::string& text) const {
    fs::create_directories(copy().parent_path());
    std::ofstream(copy()) << text;
  }

  std::size_t files_in_cache() const {
    const fs::directory_iterator files(directory / "cache");
    return static_cast<std::size_t>(std::distance(begin(files), end(files)));
  }

  fs::path directory;
  HttpServer server;
};

TEST_F(RecoveryTest, StartsFromTheCopyWithoutBackend) {
  Client(manual_options()).initialize();
  server.stop();

  Client client(manual_options());
  EXPECT_FALSE(client.config_version()) << "the constructor loads nothing";
  EXPECT_THROW(client.initialize(), Error) << "the caller learns that it may be outdated";
  EXPECT_EQ(client.config_version(), 1);
  EXPECT_TRUE(client.is_enabled("on"));
}

TEST_F(RecoveryTest, CopyFollowsEveryUpdate) {
  Client client(options());
  client.initialize();
  EXPECT_EQ(read_copy(), response(1));
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  server.respond(200, response(2));
  server.send_to_streams(announcement(2));
  EXPECT_TRUE(eventually([&] { return read_copy() == response(2); }));
  EXPECT_EQ(files_in_cache(), 1u) << "no temporary files remain";
}

TEST_F(RecoveryTest, CopyIsReadableOnlyByItsOwner) {
  Client(manual_options()).initialize();
  struct stat info {};
  ASSERT_EQ(::stat(copy().c_str(), &info), 0);
  EXPECT_EQ(info.st_mode & 0777, 0600u);
}

TEST_F(RecoveryTest, DamagedCopyIsIgnoredAndReplaced) {
  const std::string complete = response(1);
  for (const std::string& damaged :
       {std::string(), std::string("not JSON"), complete.substr(0, complete.size() / 2)}) {
    write_copy(damaged);
    server.respond(500, "");
    Client client(manual_options());
    EXPECT_THROW(client.initialize(), Error);
    EXPECT_FALSE(client.config_version()) << damaged;
    server.respond(200, complete);
    client.initialize();
    EXPECT_EQ(read_copy(), complete);
  }
}

TEST_F(RecoveryTest, InvalidDownloadDoesNotReplaceTheCopy) {
  Client client(manual_options());
  client.initialize();
  server.respond_truncated(response(2));
  EXPECT_THROW(client.initialize(), Error);
  server.respond(200, "{}");
  EXPECT_THROW(client.initialize(), Error);
  EXPECT_EQ(client.config_version(), 1);
  EXPECT_EQ(read_copy(), response(1));
}

TEST_F(RecoveryTest, FirstDownloadReplacesTheCopyWhateverItsVersion) {
  // As if PostgreSQL had been restored from an older backup.
  write_copy(response(9));
  server.respond(200, response(2));
  Client client(manual_options());
  client.initialize();
  EXPECT_EQ(client.config_version(), 2);
  EXPECT_EQ(server.last_request().find("If-None-Match"), std::string::npos);
  EXPECT_EQ(read_copy(), response(2));

  server.respond(200, response(1));
  EXPECT_NO_THROW(client.initialize());
  EXPECT_EQ(client.config_version(), 2) << "after that, older versions are refused";
}

TEST_F(RecoveryTest, KeysDoNotShareACopy) {
  Client(manual_options()).initialize();
  server.stop();
  Options other = manual_options();
  other.api_key = "cmk_other_secret";
  Client client(other);
  EXPECT_THROW(client.initialize(), Error);
  EXPECT_FALSE(client.config_version());
}

TEST_F(RecoveryTest, RevokedKeyKeepsTheLastConfiguration) {
  Client client(manual_options());
  client.initialize();
  server.respond(401, "{}");
  EXPECT_THROW(client.initialize(), Error);
  EXPECT_TRUE(client.is_enabled("on"));
}

TEST_F(RecoveryTest, UnusableDirectoryIsReportedImmediately) {
  std::ofstream(directory / "file") << "x";
  Options wrong = manual_options();
  wrong.cache_directory = (directory / "file").string();
  EXPECT_THROW(Client{wrong}, std::invalid_argument);
}

TEST_F(RecoveryTest, FailureToSaveDoesNotPreventAnUpdate) {
  Client client(manual_options());
  fs::remove_all(directory / "cache");
  EXPECT_NO_THROW(client.initialize());
  EXPECT_EQ(client.config_version(), 1);
}

TEST_F(RecoveryTest, RecoversByItselfAfterAFailedStart) {
  server.respond(503, "");
  server.set_stream_greeting("");
  Client client(options());
  EXPECT_THROW(client.initialize(), Error);
  EXPECT_FALSE(client.config_version());
  server.respond(200, response(1));
  EXPECT_TRUE(eventually([&] { return client.config_version() == 1; }));
}

TEST_F(RecoveryTest, FindsChangeMadeWhileDisconnected) {
  Client client(options());
  client.initialize();
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  server.respond(200, response(2));
  server.set_stream_greeting(announcement(2));
  server.close_streams();
  EXPECT_TRUE(eventually([&] { return client.config_version() == 2; }));
}

TEST_F(RecoveryTest, RetriesAnAnnouncedVersionThatFailedToDownload) {
  Client client(options());
  client.initialize();
  ASSERT_TRUE(eventually([&] { return client.receives_updates(); }));
  server.respond(503, "");
  server.send_to_streams(announcement(2));
  ASSERT_TRUE(eventually([&] { return server.request_count() == 2; }));
  EXPECT_EQ(client.config_version(), 1);
  server.respond(200, response(2));
  EXPECT_TRUE(eventually([&] { return client.config_version() == 2; }));
}

TEST_F(RecoveryTest, DoesNotFloodAFailingBackend) {
  server.respond(503, "");
  server.set_stream_greeting("");
  Client client(options());
  EXPECT_THROW(client.initialize(), Error);
  std::this_thread::sleep_for(milliseconds(2000));
  // Pauses of at least 250, 500 and 1000 ms, so at most three retries.
  EXPECT_LE(server.request_count(), 1 + 3);
}

TEST_F(RecoveryTest, DestructionIsQuickDuringAnOutage) {
  auto client = std::make_unique<Client>(options());
  client->initialize();
  server.stop();
  ASSERT_TRUE(eventually([&] { return !client->receives_updates(); }));
  const auto start = std::chrono::steady_clock::now();
  client.reset();
  EXPECT_LT(std::chrono::steady_clock::now() - start, milliseconds(1500));
}

TEST(BackoffTest, PausesGrowUpToALimitAndStartAgain) {
  detail::Backoff backoff;
  auto limit = detail::Backoff::kShortest;
  for (int attempt = 0; attempt < 12; ++attempt) {
    const auto pause = backoff.next();
    EXPECT_GE(pause, limit / 2);
    EXPECT_LE(pause, limit);
    limit = std::min(limit * 2, detail::Backoff::kLongest);
  }
  EXPECT_EQ(limit, detail::Backoff::kLongest);
  backoff.reset();
  EXPECT_LE(backoff.next(), detail::Backoff::kShortest);
}

}  // namespace
}  // namespace configmesh
