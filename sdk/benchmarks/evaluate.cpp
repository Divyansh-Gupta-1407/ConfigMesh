// Measures how long the SDK needs to evaluate a flag in memory. See docs/performance.md.

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <functional>
#include <string>
#include <thread>
#include <vector>

#include "../tests/http_server.hpp"
#include "configmesh/client.hpp"

namespace {

using configmesh::Json;
using Clock = std::chrono::steady_clock;

constexpr int kFlags = 200;
constexpr int kUsers = 1000;
constexpr int kIterations = 200'000;

Json flag(int percentage, Json rules) {
  return {{"enabled", true},
          {"value", true},
          {"default_value", false},
          {"rollout_percentage", percentage},
          {"rules", std::move(rules)}};
}

std::string configuration() {
  Json flags = Json::object();
  for (int i = 0; i < kFlags; ++i) flags["flag_" + std::to_string(i)] = flag(20, Json::array());
  // Ten rules with two conditions each, of which none matches: the slowest case.
  Json rules = Json::array();
  for (int i = 0; i < 10; ++i) {
    const Json country = {
        {"attribute", "country"}, {"operator", "in"}, {"value", {"DE", "FR", "JP"}}};
    const Json age = {{"attribute", "age"}, {"operator", "greater_than"}, {"value", 90}};
    rules.push_back({{"key", "rule-" + std::to_string(i)},
                     {"condition", {{"any", {country, age}}}},
                     {"rollout_percentage", 100}});
  }
  flags["with_rules"] = flag(20, rules);
  return Json{{"version", 1}, {"snapshot", {{"schema_version", 2}, {"flags", flags}}}}.dump();
}

/// Runs the function in several threads and prints the time of single calls.
void measure(const char* name, int threads, const std::function<bool(int)>& evaluate) {
  std::vector<std::vector<double>> times(threads);
  std::vector<std::thread> workers;
  const auto start = Clock::now();
  for (int t = 0; t < threads; ++t) {
    workers.emplace_back([&, t] {
      times[t].reserve(kIterations);
      for (int i = 0; i < kIterations; ++i) {
        const auto before = Clock::now();
        // The result must be used, or the compiler could remove the call.
        volatile bool enabled = evaluate(i);
        static_cast<void>(enabled);
        times[t].push_back(std::chrono::duration<double, std::micro>(Clock::now() - before).count());
      }
    });
  }
  for (auto& worker : workers) worker.join();
  const double seconds = std::chrono::duration<double>(Clock::now() - start).count();

  std::vector<double> all;
  for (const auto& part : times) all.insert(all.end(), part.begin(), part.end());
  std::sort(all.begin(), all.end());
  const auto percentile = [&](double p) {
    return all[static_cast<std::size_t>(p * static_cast<double>(all.size() - 1))];
  };
  std::printf("%-34s %d thread(s)  median %6.2f us  p99 %6.2f us  p99.9 %7.2f us  %6.0f k/s\n", name,
              threads, percentile(0.5), percentile(0.99), percentile(0.999),
              static_cast<double>(all.size()) / seconds / 1000);
}

}  // namespace

int main() {
  const std::string body = configuration();
  HttpServer server;
  server.respond(200, body);
  configmesh::Options options;
  options.base_url = server.url();
  options.api_key = "cmk_id_secret";
  options.automatic_updates = false;
  configmesh::Client client(options);
  client.initialize();

  std::vector<configmesh::User> users;
  for (int i = 0; i < kUsers; ++i) {
    users.push_back({"user_" + std::to_string(i), {{"country", "IN"}, {"age", 30}}});
  }
  std::printf("%d flags, %zu KiB of configuration\n", kFlags + 1, body.size() / 1024);

  measure("empty loop (cost of measuring)", 1, [](int i) { return i % 2 == 0; });
  for (const int threads : {1, 2}) {
    measure("percentage rollout", threads,
            [&](int i) { return client.is_enabled("flag_7", users[i % kUsers]); });
    measure("10 rules, none matches", threads,
            [&](int i) { return client.is_enabled("with_rules", users[i % kUsers]); });
  }
}
