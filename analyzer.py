#!/usr/bin/env python3
"""Log analyzer CLI.

Parses mixed-format log files line by line and produces operational summaries.
Designed to be resilient against malformed input.
"""

import argparse
import datetime as dt
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple


ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ALT_TS_RE = re.compile(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}$")
ALT_TS_RE2 = re.compile(r"^\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2}$")
EPOCH_RE = re.compile(r"^\d{10}$")
IP_RE = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
METHOD_RE = re.compile(r"^[A-Z]{3,8}$")
PATH_RE = re.compile(r"^/\S*$")
STATUS_RE = re.compile(r"^\d{3}$")


@dataclass
class Record:
    timestamp: dt.datetime
    ip: str
    method: str
    path: str
    status: Optional[int]
    response_time_ms: int


@dataclass
class ParseResult:
    record: Optional[Record]
    is_json: bool = False
    missing_status: bool = False
    unknown_timestamp: bool = False


def parse_timestamp(value: str) -> Tuple[Optional[dt.datetime], bool]:
    if ISO_TS_RE.match(value):
        try:
            return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ"), False
        except ValueError:
            return None, True
    if ALT_TS_RE.match(value):
        try:
            return dt.datetime.strptime(value, "%Y/%m/%d %H:%M:%S"), False
        except ValueError:
            return None, True
    if ALT_TS_RE2.match(value):
        try:
            return dt.datetime.strptime(value, "%d-%b-%Y %H:%M:%S"), False
        except ValueError:
            return None, True
    if EPOCH_RE.match(value):
        try:
            return dt.datetime.utcfromtimestamp(int(value)), False
        except (ValueError, OSError, OverflowError):
            return None, True
    return None, True


def parse_response_time(value: str) -> Optional[int]:
    raw = value.strip()
    if raw.endswith("ms"):
        num = raw[:-2]
        try:
            return int(float(num))
        except ValueError:
            return None
    if raw.endswith("s"):
        num = raw[:-1]
        try:
            return int(float(num) * 1000)
        except ValueError:
            return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def parse_text_line(line: str) -> ParseResult:
    parts = line.strip().split()
    if len(parts) < 6:
        return ParseResult(record=None)

    ts_token = parts[0]
    timestamp, ts_unknown = parse_timestamp(ts_token)
    idx = 1
    if timestamp is None and len(parts) >= 7:
        ts_token = f"{parts[0]} {parts[1]}"
        timestamp, ts_unknown = parse_timestamp(ts_token)
        if timestamp is not None:
            idx = 2

    if timestamp is None:
        return ParseResult(record=None, unknown_timestamp=True)

    if len(parts) < idx + 5:
        return ParseResult(record=None)

    ip = parts[idx]
    method = parts[idx + 1]
    path = parts[idx + 2]
    status_token = parts[idx + 3]
    rt_token = parts[idx + 4]

    if not IP_RE.match(ip) or not METHOD_RE.match(method) or not PATH_RE.match(path):
        return ParseResult(record=None)

    missing_status = False
    status = None
    if status_token == "-":
        missing_status = True
    elif STATUS_RE.match(status_token):
        status = int(status_token)
    else:
        return ParseResult(record=None)

    rt_ms = parse_response_time(rt_token)
    if rt_ms is None:
        return ParseResult(record=None)

    record = Record(
        timestamp=timestamp,
        ip=ip,
        method=method,
        path=path,
        status=status,
        response_time_ms=rt_ms,
    )
    return ParseResult(record=record, missing_status=missing_status, unknown_timestamp=ts_unknown)


def parse_json_line(line: str) -> ParseResult:
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return ParseResult(record=None)

    if not isinstance(data, dict):
        return ParseResult(record=None)

    ts_value = str(data.get("timestamp", "")).strip()
    ip = str(data.get("ip", "")).strip()
    method = str(data.get("method", "")).strip().upper()
    path = str(data.get("path", "")).strip()
    status_value = data.get("status", None)
    rt_value = data.get("response_time", "")

    if not IP_RE.match(ip) or not METHOD_RE.match(method) or not PATH_RE.match(path):
        return ParseResult(record=None, is_json=True)

    timestamp, ts_unknown = parse_timestamp(ts_value)
    if timestamp is None:
        return ParseResult(record=None, is_json=True, unknown_timestamp=True)

    missing_status = False
    status = None
    if status_value in (None, "-"):
        missing_status = True
    else:
        try:
            status = int(status_value)
        except (TypeError, ValueError):
            return ParseResult(record=None, is_json=True)

    rt_ms = parse_response_time(str(rt_value))
    if rt_ms is None:
        return ParseResult(record=None, is_json=True)

    record = Record(
        timestamp=timestamp,
        ip=ip,
        method=method,
        path=path,
        status=status,
        response_time_ms=rt_ms,
    )
    return ParseResult(
        record=record,
        is_json=True,
        missing_status=missing_status,
        unknown_timestamp=ts_unknown,
    )


def parse_line(line: str) -> ParseResult:
    stripped = line.strip()
    if not stripped:
        return ParseResult(record=None)

    if stripped.startswith("{") and stripped.endswith("}"):
        result = parse_json_line(stripped)
        if result.record is not None or result.is_json:
            return result

    return parse_text_line(stripped)


def percentile(values: Iterable[int], pct: float) -> Optional[float]:
    data = sorted(values)
    if not data:
        return None
    k = (len(data) - 1) * pct
    f = int(k)
    c = min(f + 1, len(data) - 1)
    if f == c:
        return float(data[int(k)])
    d0 = data[f] * (c - k)
    d1 = data[c] * (k - f)
    return float(d0 + d1)


def analyze(path: str) -> int:
    total_lines = 0
    valid_entries = 0
    malformed_entries = 0

    json_entries = 0
    missing_status = 0
    unknown_timestamps = 0

    status_counts = Counter()
    endpoint_counts = Counter()
    endpoint_rt_values: Dict[str, list] = defaultdict(list)
    ip_counts = Counter()
    endpoint_4xx = Counter()
    endpoint_5xx = Counter()
    all_response_times = []

    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                total_lines += 1
                result = parse_line(line)
                if result.is_json:
                    json_entries += 1
                if result.missing_status:
                    missing_status += 1
                if result.unknown_timestamp:
                    unknown_timestamps += 1

                if result.record is None:
                    malformed_entries += 1
                    continue

                valid_entries += 1
                record = result.record
                ip_counts[record.ip] += 1
                endpoint_key = f"{record.method} {record.path}"
                endpoint_counts[endpoint_key] += 1
                endpoint_rt_values[endpoint_key].append(record.response_time_ms)
                all_response_times.append(record.response_time_ms)

                if record.status is not None:
                    status_counts[str(record.status)] += 1
                    if 400 <= record.status < 500:
                        endpoint_4xx[endpoint_key] += 1
                    if 500 <= record.status < 600:
                        endpoint_5xx[endpoint_key] += 1

    except FileNotFoundError:
        print(f"File not found: {path}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Failed to read file: {exc}", file=sys.stderr)
        return 2

    print("Log Analysis Report")
    print("=" * 60)
    print("File Statistics")
    print(f"Total lines: {total_lines}")
    print(f"Valid entries: {valid_entries}")
    print(f"Malformed entries: {malformed_entries}")
    print()

    print("Status Code Distribution")
    if status_counts:
        for code, count in status_counts.most_common():
            print(f"{code} -> {count}")
    else:
        print("No status codes found")
    print()

    print("Most Frequently Accessed Endpoints")
    if endpoint_counts:
        for endpoint, count in endpoint_counts.most_common(10):
            print(f"{endpoint} -> {count}")
    else:
        print("No endpoints found")
    print()

    print("Most Active Client IP Addresses")
    if ip_counts:
        for ip, count in ip_counts.most_common(10):
            print(f"{ip} -> {count}")
    else:
        print("No client IPs found")
    print()

    print("Endpoint Performance Analysis")
    if endpoint_rt_values:
        for endpoint, values in endpoint_rt_values.items():
            avg_ms = int(statistics.mean(values))
            print(f"{endpoint} -> {avg_ms}ms")
    else:
        print("No response times found")
    print()

    print("Slowest Endpoints (Top 10)")
    if endpoint_rt_values:
        slowest = sorted(
            ((endpoint, int(statistics.mean(values))) for endpoint, values in endpoint_rt_values.items()),
            key=lambda item: item[1],
            reverse=True,
        )[:10]
        for endpoint, avg_ms in slowest:
            print(f"{endpoint} -> {avg_ms}ms")
    else:
        print("No response times found")
    print()

    print("Error Endpoint Analysis")
    if endpoint_4xx:
        print("4xx endpoints:")
        for endpoint, count in endpoint_4xx.most_common(10):
            print(f"{endpoint} -> {count}")
    else:
        print("4xx endpoints: None")

    if endpoint_5xx:
        print("5xx endpoints:")
        for endpoint, count in endpoint_5xx.most_common(10):
            print(f"{endpoint} -> {count}")
    else:
        print("5xx endpoints: None")
    print()

    print("Response Time Summary (ms)")
    if all_response_times:
        print(f"min: {min(all_response_times)}")
        print(f"p50: {percentile(all_response_times, 0.50):.1f}")
        print(f"p95: {percentile(all_response_times, 0.95):.1f}")
        print(f"max: {max(all_response_times)}")
    else:
        print("No response times found")
    print()

    print("Format Anomaly Summary")
    print(f"JSON entries: {json_entries}")
    print(f"Missing status codes: {missing_status}")
    print(f"Malformed entries: {malformed_entries}")
    print(f"Unknown timestamps: {unknown_timestamps}")
    print()

    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyze server log files.")
    parser.add_argument("logfile", help="Path to the log file")
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()
    return analyze(args.logfile)


if __name__ == "__main__":
    sys.exit(main())
