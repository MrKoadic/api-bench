import asyncio
import math
import re
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, fields
from types import MappingProxyType
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class BenchmarkConfig:
    url: str
    requests: int = 100
    concurrency: int = 10
    timeout: float = 10.0
    headers: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.url, str):
            raise ValueError("URL must be a string")
        parsed = urlsplit(self.url)
        try:
            httpx.URL(self.url)
            parsed.port
        except (ValueError, httpx.InvalidURL) as error:
            raise ValueError("Invalid URL") from error
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError("URL must be HTTP(S), without credentials or fragments")
        for name, upper in (("requests", 1000000), ("concurrency", 1000)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= upper:
                raise ValueError(f"{name} must be an integer between 1 and {upper}")
        if (
            isinstance(self.timeout, bool)
            or not isinstance(self.timeout, (float, int))
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError("timeout must be a positive finite number")
        if not isinstance(self.headers, tuple):
            raise ValueError("headers must be an immutable tuple of pairs")
        try:
            if any(not isinstance(pair, tuple) or len(pair) != 2 for pair in self.headers):
                raise ValueError("Headers must contain immutable name/value pairs")
            for name, value in self.headers:
                if (
                    not isinstance(name, str)
                    or not isinstance(value, str)
                    or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                    or any(ord(character) < 32 or ord(character) == 127 for character in value)
                ):
                    raise ValueError("Invalid header")
            httpx.Headers(self.headers)
        except (ValueError, TypeError, UnicodeError) as error:
            raise ValueError("Invalid headers") from error


@dataclass(frozen=True)
class BenchmarkReport:
    completed: int
    failed: int
    duration_seconds: float
    requests_per_second: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    min_ms: float
    max_ms: float
    status_counts: Mapping[str, int]
    error_counts: Mapping[str, int]

    def __post_init__(self) -> None:
        object.__setattr__(self, "status_counts", MappingProxyType(dict(self.status_counts)))
        object.__setattr__(self, "error_counts", MappingProxyType(dict(self.error_counts)))

    def to_dict(self) -> dict:
        return {
            field.name: dict(value)
            if isinstance(value := getattr(self, field.name), Mapping)
            else value
            for field in fields(self)
        }


def _percentile(values: tuple[float, ...], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


async def benchmark(
    config: BenchmarkConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> BenchmarkReport:
    worker_count = min(config.requests, config.concurrency)
    limits = httpx.Limits(max_connections=worker_count, max_keepalive_connections=worker_count)

    async def measure(client: httpx.AsyncClient) -> tuple[float, str | None, str | None]:
        started = time.perf_counter()
        try:
            async with asyncio.timeout(config.timeout):
                async with client.stream("GET", config.url) as response:
                    async for _ in response.aiter_bytes():
                        pass
                    status, error = str(response.status_code), None
        except (httpx.HTTPError, TimeoutError) as failure:
            status, error = None, type(failure).__name__
        return (time.perf_counter() - started) * 1000, status, error

    async def worker(
        client: httpx.AsyncClient, count: int
    ) -> tuple[tuple[float, str | None, str | None], ...]:
        return tuple([await measure(client) for _ in range(count)])

    async with httpx.AsyncClient(
        timeout=config.timeout,
        headers=config.headers,
        follow_redirects=False,
        limits=limits,
        transport=transport,
        trust_env=False,
    ) as client:
        started = time.perf_counter()
        batches = await asyncio.gather(
            *(
                worker(
                    client,
                    config.requests // worker_count + (index < config.requests % worker_count),
                )
                for index in range(worker_count)
            )
        )
        duration = time.perf_counter() - started
    measurements = tuple(item for batch in batches for item in batch)
    latencies = tuple(item[0] for item in measurements)
    statuses = dict(Counter(item[1] for item in measurements if item[1] is not None))
    errors = dict(Counter(item[2] for item in measurements if item[2] is not None))
    failed = sum(count for status, count in statuses.items() if int(status) >= 400) + sum(
        errors.values()
    )
    return BenchmarkReport(
        len(measurements),
        failed,
        duration,
        len(measurements) / duration if duration else 0,
        _percentile(latencies, 0.5),
        _percentile(latencies, 0.95),
        _percentile(latencies, 0.99),
        min(latencies),
        max(latencies),
        statuses,
        errors,
    )
