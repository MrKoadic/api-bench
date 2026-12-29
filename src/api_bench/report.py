import csv
import io
import json

from .core import BenchmarkReport


def render(report: BenchmarkReport, format: str) -> str:
    values = report.to_dict()
    if format == "json":
        return json.dumps(values, indent=2) + "\n"
    if format == "csv":
        output = io.StringIO(newline="")
        row = {
            key: json.dumps(value, sort_keys=True) if isinstance(value, dict) else value
            for key, value in values.items()
        }
        writer = csv.DictWriter(output, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
        return output.getvalue()
    if format != "text":
        raise ValueError("Unsupported report format")
    return (
        f"Requests: {report.completed} | Failed: {report.failed}\n"
        f"Duration: {report.duration_seconds:.3f}s | Rate: {report.requests_per_second:.2f} req/s\n"
        f"Latency: p50={report.p50_ms:.2f}ms p95={report.p95_ms:.2f}ms p99={report.p99_ms:.2f}ms\n"
        f"Statuses: {json.dumps(dict(report.status_counts), sort_keys=True)}\n"
        f"Errors: {json.dumps(dict(report.error_counts), sort_keys=True)}\n"
    )
