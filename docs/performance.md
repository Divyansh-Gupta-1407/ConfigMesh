# Performance

Measured on 2027-01-01, with targets derived from the results. Nothing here is an estimate.

## Conditions

These are results of a small, busy computer, not of a server:

- Linux in a virtual machine with 2 processors (Intel Core i5-1335U) and 3.3 GB of memory, shared with an editor and another project's containers.
- One backend instance, started with Docker Compose. Client, backend and databases run on the same computer, so there is no real network between them.
- One environment with about 100 flags.
- The benchmarks ran twice; tables show the worse value of both runs. "95%" means that 95 of 100 were at least this fast.

An earlier run, while the computer was short of memory, was about three to four times slower for API requests. Measure on your own machine before relying on any number.

## Results and targets

The targets are for the same conditions, with room for a busy moment. They are meant for noticing when something gets much slower. Automatic tests do not check them, because times on shared machines vary too much.

### Evaluating a flag in the application

| | Median | 99% | Target (median) |
|---|---|---|---|
| Percentage rollout | 0.16 µs | 0.38 µs | under 1 µs |
| 10 rules, none of which matches | 1.1 µs | 2.4 µs | under 5 µs |

One thread makes 0.7 to 3.8 million evaluations per second, depending on the rules. These numbers are for C++; calls from Python add the cost of converting values, which was not measured.

An evaluation is therefore thousands of times faster than asking the API. This is the reason for evaluating inside the application.

### API

| Request | Median | 95% | Target (95%) |
|---|---|---|---|
| Read one flag | 6.4 ms | 12 ms | under 50 ms |
| List 100 flags | 9.6 ms | 15 ms | under 75 ms |
| Change a flag | 15 ms | 36 ms | under 100 ms |
| Download the configuration | 4.2 ms | 10 ms | under 50 ms |
| Check for a newer one; there is none | 3.4 ms | 6.5 ms | under 50 ms |

With 10 requests at the same time, one backend answered about 150 per second, each in 59 ms (median). Its single Python process is the limit. That is enough for people who manage flags, and applications do not ask for every evaluation.

### Updates

| | Median | 95% | Target (95%) |
|---|---|---|---|
| SDK starts and loads 100 flags | 5.4 ms | 15 ms | under 100 ms |
| A saved change is in use in the SDK | 371 ms | 380 ms | under 1 s |

Most of the 371 ms is waiting: the backend looks for new events every 0.5 seconds. `CONFIGMESH_OUTBOX_POLL_SECONDS` can shorten this, at the price of more database queries.

### Recovery

Time from the end of an outage until an SDK used a change made during the outage. Ten SDKs, several outages each:

| Outage | Median | 95% | Slowest | Target (slowest) |
|---|---|---|---|---|
| 1 second | 0.3 s | 1.8 s | 1.8 s | under 5 s |
| 5 seconds | 1.3 s | 6.6 s | 6.7 s | under 10 s |
| 20 seconds | 3.2 s | 6.8 s | 9.9 s | under 30 s |

SDKs pause longer after each failed attempt, up to 30 seconds, so that a returning backend is not flooded. Longer outages therefore need longer to recover, but never much more than 30 seconds. Applications keep working during all of this.

### Many connected SDKs

| SDKs | All have connected after | Last one hears of a change after | Backend memory |
|---|---|---|---|
| 100 | 0.5 s | 0.24 s | 147 to 186 MiB |
| 500 | 2.0 s | 0.33 s | 164 to 186 MiB |
| 1,000 | 8.2 s | 0.53 s | 184 to 186 MiB |

Target: 1,000 SDKs on one instance, all told within 1 second, with less than 300 MiB.

- The API was not slower with 1,000 connections: listing flags took 9 ms.
- The backend starts with about 140 MiB. It kept some memory after a run (up to 202 MiB) but did not grow further in the second. Longer runs were not tested.
- The clients here only listened. If 1,000 real SDKs download a change at the same moment, the last download takes correspondingly longer.
- More than 1,000 were not tested.

## Problems found and fixed

| Problem | Effect | Fix |
|---|---|---|
| An SDK could miss the moment its connection ended | One recovery took 23.8 s after a 1-second outage. Since the fix, 100 such recoveries took at most 1.8 s | The SDK [reports it at once](failure-testing.md#a-defect-found-this-way) |
| The backend container could open only 1,024 files | The test with 1,000 SDKs failed | `compose.yaml` allows 65,536 |

Without Docker, the limit of your terminal applies; `ulimit -n` shows it.

## Measure it yourself

With the platform running and an administrator account, from the repository root. This takes about three minutes, creates an organization, and asks for your login:

```bash
docker compose build demo
docker compose run --rm demo python benchmark.py
```

For evaluations in C++, with the [SDK's requirements](../sdk/README.md#requirements) installed:

```bash
cmake -S sdk -B sdk/build -DCONFIGMESH_BUILD_BENCHMARKS=ON
cmake --build sdk/build -j2
sdk/build/configmesh_benchmark
```

Close other programs first, and repeat it to see how much the results vary.
