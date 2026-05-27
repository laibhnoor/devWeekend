#!/usr/bin/env python3
"""Generate mixed-format log files for testing."""

import argparse
import json
import random
import time
from datetime import datetime, timezone


METHODS = ["GET", "POST", "PUT", "DELETE"]
PATHS = [
    "/api/users",
    "/api/login",
    "/api/orders",
    "/api/products",
    "/health",
]
STATUS_CODES = [200, 200, 200, 201, 204, 301, 400, 401, 403, 404, 500, 502, 503]
USER_AGENTS = [
    "Mozilla Firefox",
    "Chrome",
    "curl/7.88",
    "PostmanRuntime",
]


def random_ip() -> str:
    return ".".join(str(random.randint(1, 254)) for _ in range(4))


def random_response_time_ms() -> int:
    base = random.randint(20, 900)
    if random.random() < 0.1:
        base += random.randint(500, 1500)
    return base


def format_response_time(ms: int) -> str:
    choice = random.random()
    if choice < 0.4:
        return f"{ms}ms"
    if choice < 0.7:
        return f"{ms / 1000:.3f}s"
    return str(ms)


def format_timestamp(dt_value: datetime, mode: str) -> str:
    if mode == "iso":
        return dt_value.strftime("%Y-%m-%dT%H:%M:%SZ")
    if mode == "slash":
        return dt_value.strftime("%Y/%m/%d %H:%M:%S")
    if mode == "alt":
        return dt_value.strftime("%d-%b-%Y %H:%M:%S")
    if mode == "epoch":
        return str(int(dt_value.timestamp()))
    return dt_value.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_standard_entry() -> str:
    now = datetime.now(timezone.utc)
    ts = format_timestamp(now, "iso")
    ip = random_ip()
    method = random.choice(METHODS)
    path = random.choice(PATHS)
    status = random.choice(STATUS_CODES)
    rt = format_response_time(random_response_time_ms())
    extra = ""
    if random.random() < 0.3:
        extra = f" \"{random.choice(USER_AGENTS)}\""
        if random.random() < 0.3:
            extra += " \"https://google.com\""
    return f"{ts} {ip} {method} {path} {status} {rt}{extra}"


def generate_alt_timestamp_entry() -> str:
    now = datetime.now(timezone.utc)
    ts_mode = random.choice(["slash", "alt", "epoch"])
    ts = format_timestamp(now, ts_mode)
    ip = random_ip()
    method = random.choice(METHODS)
    path = random.choice(PATHS)
    status = random.choice(STATUS_CODES)
    rt = format_response_time(random_response_time_ms())
    return f"{ts} {ip} {method} {path} {status} {rt}"


def generate_missing_status_entry() -> str:
    now = datetime.now(timezone.utc)
    ts = format_timestamp(now, "iso")
    ip = random_ip()
    method = random.choice(METHODS)
    path = random.choice(PATHS)
    rt = format_response_time(random_response_time_ms())
    return f"{ts} {ip} {method} {path} - {rt}"


def generate_json_entry() -> str:
    now = datetime.now(timezone.utc)
    record = {
        "timestamp": format_timestamp(now, random.choice(["iso", "slash", "alt", "epoch"])),
        "ip": random_ip(),
        "method": random.choice(METHODS),
        "path": random.choice(PATHS),
        "status": random.choice(STATUS_CODES),
        "response_time": format_response_time(random_response_time_ms()),
    }
    if random.random() < 0.1:
        record["status"] = "-"
    return json.dumps(record)


def generate_malformed_entry() -> str:
    options = [
        "BROKEN ENTRY",
        "Exception:",
        "NullPointerException",
        "%%%%%%%",
        "incomplete log",
    ]
    return random.choice(options)


def generate_file(path: str, lines: int) -> None:
    counts = {
        "standard": int(lines * 0.80),
        "alt_ts": int(lines * 0.05),
        "missing_status": int(lines * 0.05),
        "json": int(lines * 0.05),
        "malformed": int(lines * 0.05),
    }
    remaining = lines - sum(counts.values())
    counts["standard"] += remaining

    generators = (
        [generate_standard_entry] * counts["standard"]
        + [generate_alt_timestamp_entry] * counts["alt_ts"]
        + [generate_missing_status_entry] * counts["missing_status"]
        + [generate_json_entry] * counts["json"]
        + [generate_malformed_entry] * counts["malformed"]
    )
    random.shuffle(generators)

    with open(path, "w", encoding="utf-8") as handle:
        for gen in generators:
            handle.write(gen())
            handle.write("\n")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate test log data.")
    parser.add_argument("--lines", type=int, default=1000, help="Number of log lines to generate")
    parser.add_argument("--output", default="generated.log", help="Output log file path")
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()
    random.seed(time.time())
    generate_file(args.output, args.lines)
    print(f"Wrote {args.lines} lines to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
