api-bench
=========

A Python command-line tool that measures HTTP GET performance with bounded concurrency and exports text, JSON or CSV reports.

Install from source
-------------------

Requires Python 3.11 or newer.

```sh
git clone https://github.com/MrKoadic/api-bench.git
cd api-bench
python -m venv .venv
. .venv/bin/activate
python -m pip install .
api-bench --help
```

On Windows, activate with `.venv\Scripts\activate`.

Run a benchmark
---------------

```sh
api-bench http://localhost:8000/health -n 1000 -c 20 --timeout 5
api-bench http://localhost:8000/health -n 100 -c 5 --format json --output results.json
api-bench http://localhost:8000/health -n 100 -c 5 --format csv --output results.csv
```

Only benchmark services you own or have permission to test. Start with low concurrency. Every run sends exactly the requested number of GET attempts unless interrupted or a configuration error occurs. Requests are divided across a fixed worker pool, with at most `min(requests, concurrency)` tasks issuing traffic. There is no automatic retry or rate limiter.

Options
-------

| Option | Default | Meaning |
| --- | --- | --- |
| `-n`, `--requests` | 100 | Total requests, between 1 and 1,000,000 |
| `-c`, `--concurrency` | 10 | Worker count, between 1 and 1,000 |
| `--timeout` | 10 | Total budget per request in seconds, including response body |
| `--header` | none | Repeatable `Name: value` request header |
| `--format` | text | `text`, `json` or `csv` |
| `--output` | stdout | UTF-8 output file |

TLS certificate verification is enabled. Redirects are recorded and never followed. Environment proxy variables are ignored so a benchmark does not silently route through another server. Response bodies are consumed in streaming chunks and discarded. There is no payload persistence, authentication discovery, POST support or remote execution.

Header values, URLs, response content and exception messages are excluded from reports. Avoid putting credentials in shell arguments, where other local processes or shell history may expose them. For authenticated benchmarks, call the Python API and obtain headers from your own secret provider. The supplied URL may include a query string, but may not include credentials or a fragment.

Read the results
----------------

Reports include completed attempts, failed attempts, wall-clock duration, overall requests per second, minimum and maximum latency, p50/p95/p99 latency, status counts and transport error class counts. HTTP 400 and above and transport errors count as failed. Redirects count as completed non-failures. Percentiles use linear interpolation over all attempt latencies, including errors, measured from dispatch to complete response consumption or failure. Duration excludes client setup and teardown; connection establishment during requests is included. This is a fixed request workload, without warm-up or a sustained arrival rate.

Latency samples use O(requests) memory, while worker count remains bounded. A million attempts can consume significant memory. Output reports contain a single summary row for CSV; status and error count columns contain JSON objects.

Python API
----------

```python
import asyncio
import os

from api_bench import BenchmarkConfig, benchmark


async def main():
    config = BenchmarkConfig(
        url="http://localhost:8000/health",
        requests=100,
        concurrency=5,
        timeout=3,
        headers=(("Authorization", "Bearer " + os.environ["BENCH_TOKEN"]),),
    )
    report = await benchmark(config)
    print(report.to_dict())


asyncio.run(main())
```

Exit status
-----------

`0` means the run completed and its report was written, even if requests failed. `2` means invalid arguments, configuration or an output error. `130` means interrupted. Inspect `failed` in JSON or CSV when using this tool in automation.

Development
-----------

```sh
python -m pip install -e '.[dev]'
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m build
```

Tests run a local HTTP server and use HTTP transport stubs. The test command enforces at least 80% statement coverage. Installation is documented from source; this project does not claim a public package registry release.

Contributing and license
------------------------

See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md). Released under the [MIT license](LICENSE).
