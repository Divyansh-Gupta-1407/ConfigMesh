# ConfigMesh SDK

A C++17 library that keeps an environment's configuration in memory, evaluates feature flags there, receives changes automatically, and keeps working while the backend is unavailable. Python applications can use the same C++ code through the module in `python/`.

## Requirements

A C++17 compiler (tested with GCC 13, 14 and 15), CMake 3.24 or newer, and the libcurl development files:

```bash
sudo apt install libcurl4-openssl-dev
```

CMake downloads nlohmann/json 3.12.0, and GoogleTest 1.18.0 for the tests, and verifies their checksums.

## Build and test

From the repository root:

```bash
cmake -S sdk -B sdk/build
cmake --build sdk/build -j2
ctest --test-dir sdk/build --output-on-failure
```

To measure how fast flags are evaluated, add `-DCONFIGMESH_BUILD_BENCHMARKS=ON` to the first command and run `sdk/build/configmesh_benchmark`. [Performance](../docs/performance.md) has our results.

## Use in C++

Add the SDK to your CMake project:

```cmake
add_subdirectory(path/to/ConfigMesh/sdk configmesh)
target_link_libraries(your_application PRIVATE configmesh::configmesh)
```

```cpp
#include <configmesh/client.hpp>
#include <iostream>

int main() {
  configmesh::Options options;
  options.base_url = "http://127.0.0.1:8000";
  options.api_key = "YOUR_API_KEY";  // Better: read it from an environment variable.
  configmesh::Client client(options);

  try {
    client.initialize();
  } catch (const configmesh::Error& error) {
    std::cerr << error.what() << "\n";  // The client still works; see "During outages".
  }

  const configmesh::User user{"user_123", {{"country", "IN"}, {"age", 30}}};
  if (client.is_enabled("new_payment_gateway", user)) {
    std::cout << "new gateway\n";
  } else {
    std::cout << "existing gateway\n";
  }
}
```

An Organization Administrator creates the API key for one environment, with `POST …/environments/{env}/api-keys`. The key determines which configuration the client receives.

| Method | Returns |
|---|---|
| `initialize()` | Nothing. Downloads the latest configuration and starts automatic updates; throws `Error` if the download fails, but the client remains usable |
| `is_enabled(flag, user, fallback)` | Whether the user receives the flag |
| `get_value(flag, user, fallback)` | The user's value, for string, number and JSON flags |
| `evaluate(flag, user)` | The result with its reason, bucket, percentage, rule and version |
| `config_version()` | The version in use, if any |
| `receives_updates()` | Whether the backend is currently announcing changes to this client |

- `user` and `fallback` are optional. A partial rollout needs a user; without one the flag counts as not enabled.
- The fallback is used only when there is no answer: nothing has been downloaded, or the flag does not exist. A disabled flag *is* an answer.
- Create one client per process and share it between threads.

### Automatic updates

After a successful `initialize()`, one background thread keeps a connection to the backend open and downloads each new version. It also compares versions regularly, in case an announcement was lost.

| Option | Default | Meaning |
|---|---|---|
| `automatic_updates` | `true` | Set to `false` to load changes only through `initialize()` |
| `reconcile_interval` | 30 s | Pause between regular checks |
| `cache_directory` | none | Where to save a copy of the configuration for the next start |

- Background failures are not reported. `receives_updates()` shows whether the client is connected.
- Threads do not survive `fork()`. With a server that forks workers, create the client in each worker.

### During outages

- **While running:** the client keeps its configuration and reconnects by itself, with pauses that grow from 0.5 to 30 seconds.
- **At the start:** `initialize()` throws if ConfigMesh cannot be reached. Catch the error and continue: the client then uses the copy in `cache_directory`, or fallback values if there is none, and keeps trying in the background. `config_version()` tells you whether it has a configuration.

The directory is created if needed, and the constructor throws if it cannot be written. Each API key has its own file, so after changing the key the first start needs ConfigMesh. The file contains sensitive values in plain text and is readable only by its owner. See [Reliability and Recovery](../docs/architecture/reliability.md) for details.

### Differences from the original sketch

| Original | Now | Reason |
|---|---|---|
| `Client client({.api_key = ...})` | Set the fields of `Options` one by one | That syntax is C++20 |
| `is_enabled(flag)` only | Optional user and fallback | Rollouts and targeting depend on the user |

## Use in Python

```bash
pip install ./sdk/python
```

```python
from configmesh import Client

client = Client(
    base_url="http://127.0.0.1:8000",
    api_key="YOUR_API_KEY",
)
client.initialize()
client.is_enabled("new_payment_gateway", "user_123", {"country": "IN"})
```

A failed `initialize()` raises `ConfigMeshError`. The options are `automatic_updates`, `reconcile_interval_seconds` and `cache_directory`.

## How it works

```mermaid
flowchart LR
    B[ConfigMesh backend] -- "new version announced" --> T[Background thread]
    T -- "older or same version" --> I[Ignore]
    T -- "newer: download" --> P[Check the complete snapshot]
    P -- valid --> S[(Snapshot in memory)]
    P -- invalid --> X[Error; keep the previous snapshot]
    A[Application] -- is_enabled --> E[Evaluate]
    S --> E
    E --> A
```

- **Nothing partial is used.** A snapshot is checked completely before it replaces the current one. An unknown operator or a newer `schema_version` is an error, not a guess.
- **Updates do not disturb evaluations.** A snapshot never changes. An update swaps a pointer, and evaluations in progress finish with the snapshot they started with.
- **Older versions are ignored.** A snapshot is used only if its version is higher than the current one, so late or repeated messages do no harm. See [Configuration Distribution](../docs/architecture/distribution.md).
- **Same answers everywhere.** The SDK follows the [evaluation specification](../docs/architecture/evaluation.md) and passes the same test cases as the backend.

| File | Role |
|---|---|
| `include/configmesh/client.hpp` | The public interface |
| `src/client.cpp` | Holds the current snapshot; runs the background thread |
| `src/event_stream.cpp` | Receives announcements (Server-Sent Events) |
| `src/http.cpp` | Downloads configurations |
| `src/curl_support.cpp` | Shared libcurl setup and cleanup |
| `src/snapshot.cpp` | Reads and checks a snapshot |
| `src/snapshot_file.cpp` | Saves the copy on disk |
| `src/backoff.hpp` | Pauses between attempts |
| `src/evaluator.cpp` | Rules and percentages |
| `src/hashing.cpp` | Buckets |
| `python/bindings.cpp` | Converts between Python and C++ types |

### Why a native Python module

| Option | Assessment |
|---|---|
| **pybind11 module (chosen)** | Runs the C++ code inside the application; errors and types convert naturally. Must be compiled for each platform |
| `ctypes` with a C interface | No extra library, but needs a hand-written C layer and manual memory management |
| Separate SDK process | Works with any language, but every check would need a call to another process |
| Rewrite in Python | A second implementation to keep identical, and it would not demonstrate the C++ SDK |
