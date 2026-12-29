import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from .core import BenchmarkConfig, benchmark
from .report import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure HTTP GET latency and throughput")
    parser.add_argument("url")
    parser.add_argument("-n", "--requests", type=int, default=100)
    parser.add_argument("-c", "--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--header", action="append", default=[])
    parser.add_argument("--format", choices=("text", "json", "csv"), default="text")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if any(":" not in header for header in args.header):
            raise ValueError("Headers must use Name: value syntax")
        headers = tuple(
            tuple(part.strip() for part in header.split(":", 1)) for header in args.header
        )
        config = BenchmarkConfig(args.url, args.requests, args.concurrency, args.timeout, headers)
        result = render(asyncio.run(benchmark(config)), args.format)
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
        return 0
    except (ValueError, OSError, httpx.HTTPError) as error:
        print(
            f"Error: {type(error).__name__}. Check URL, options and output path.", file=sys.stderr
        )
        return 2
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
