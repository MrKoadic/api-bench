import asyncio
import csv
import io
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from api_bench import BenchmarkConfig, benchmark
from api_bench.cli import main
from api_bench.report import render


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503 if self.path == "/fail" else 200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    instance = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{instance.server_port}"
    instance.shutdown()
    instance.server_close()
    thread.join()


def test_local_http_and_cli(server):
    report = asyncio.run(benchmark(BenchmarkConfig(server, requests=12, concurrency=3)))
    assert report.completed == 12
    assert report.status_counts == {"200": 12}
    assert report.failed == 0
    assert report.p99_ms >= report.p50_ms >= 0
    result = subprocess.run(
        [sys.executable, "-m", "api_bench", server, "-n", "3", "-c", "2", "--format", "json"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["completed"] == 3


def test_http_failures(server):
    report = asyncio.run(benchmark(BenchmarkConfig(server + "/fail", requests=2)))
    assert report.failed == 2
    assert report.status_counts == {"503": 2}


def test_transport_failure_and_reports():
    async def handler(request):
        raise httpx.ConnectError("secret", request=request)

    report = asyncio.run(
        benchmark(
            BenchmarkConfig("http://localhost", requests=3), transport=httpx.MockTransport(handler)
        )
    )
    assert report.error_counts == {"ConnectError": 3}
    assert "secret" not in render(report, "json")
    assert list(csv.DictReader(io.StringIO(render(report, "csv"))))[0]["completed"] == "3"
    assert "Requests" in render(report, "text")


def test_redirect_not_followed():
    async def handler(request):
        return httpx.Response(302, headers={"Location": "http://example.org"})

    report = asyncio.run(
        benchmark(
            BenchmarkConfig("http://localhost", requests=1), transport=httpx.MockTransport(handler)
        )
    )
    assert report.status_counts == {"302": 1}


@pytest.mark.parametrize(
    "options",
    [
        {"url": "ftp://localhost"},
        {"url": "http://u:p@localhost"},
        {"requests": 0},
        {"requests": True},
        {"concurrency": 0},
        {"concurrency": 1001},
        {"timeout": float("nan")},
        {"timeout": 0},
        {"headers": (("X", "a\nb"),)},
    ],
)
def test_invalid_config(options):
    with pytest.raises((ValueError, TypeError)):
        BenchmarkConfig(**({"url": "http://localhost"} | options))


def test_cli_invalid_and_file(server, tmp_path, capsys):
    assert main([server, "--header", "broken"]) == 2
    assert "Error" in capsys.readouterr().err
    path = tmp_path / "report.json"
    assert main([server, "-n", "1", "--format", "json", "--output", str(path)]) == 0
    assert json.loads(path.read_text())["completed"] == 1
    assert main([server, "-n", "1", "--output", str(tmp_path / "missing" / "file")]) == 2


def test_total_timeout():
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            while True:
                await asyncio.sleep(0.005)
                yield b"a"

    async def handler(request):
        return httpx.Response(200, stream=SlowStream())

    report = asyncio.run(
        benchmark(
            BenchmarkConfig("http://localhost", requests=1, timeout=0.02),
            transport=httpx.MockTransport(handler),
        )
    )
    assert report.error_counts == {"TimeoutError": 1}
    assert report.duration_seconds < 1
    with pytest.raises(TypeError):
        report.error_counts["x"] = 1


def test_invalid_format():
    from api_bench.core import BenchmarkReport
    from api_bench.report import render

    with pytest.raises(ValueError):
        render(BenchmarkReport(1, 0, 1, 1, 1, 1, 1, 1, 1, {}, {}), "invalid")


@pytest.mark.parametrize(
    "url", ["http://localhost:bad", "http://localhost:999999", 12, "http://[bad"]
)
def test_malformed_url(url):
    with pytest.raises(ValueError):
        BenchmarkConfig(url)


def test_mutable_headers_rejected():
    with pytest.raises(ValueError):
        BenchmarkConfig("http://localhost", headers=(["X-Key", "value"],))
