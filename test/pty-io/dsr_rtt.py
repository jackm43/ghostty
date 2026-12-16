#!/usr/bin/env python3
"""Measure terminal query round-trip time from inside a terminal.

Sends a cursor position query (DSR, ESC [ 6 n) and times how long the
terminal takes to answer (ESC [ row ; col R), many times in a row.

The round trip covers exactly the small-output path:

    this program writes 4 bytes -> terminal reads the pty -> the VT
    parser handles the query -> the reply is queued -> the terminal
    writes it back to the pty -> this program reads it.

Rendering is not involved, so this isolates pty read and parse
latency. It is the most direct way to see the effect of parsing small
batches inline on the gather thread.

Run it directly inside the terminal being measured (not inside tmux or
ssh, which would answer or relay the query themselves):

    python3 dsr_rtt.py [--count N] [--warmup N] [--json FILE]
"""

import argparse
import json
import os
import select
import statistics
import sys
import termios
import time
import tty

QUERY = b"\x1b[6n"


def read_reply(fd: int, timeout: float) -> bytes:
    """Read until the end of a CPR reply ("R"), or raise on timeout."""
    data = b""
    deadline = time.perf_counter() + timeout
    while not data.endswith(b"R"):
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("no reply to DSR query")
        ready, _, _ = select.select([fd], [], [], remaining)
        if ready:
            data += os.read(fd, 64)
    return data


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))
    return ordered[index]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--warmup", type=int, default=200)
    parser.add_argument("--json", help="also write results to this file")
    parser.add_argument("--label", default="", help="label stored in JSON")
    args = parser.parse_args()

    if not sys.stdin.isatty():
        print("must be run in a terminal", file=sys.stderr)
        return 1

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    samples_us: list[float] = []
    try:
        tty.setraw(fd)
        for i in range(args.warmup + args.count):
            start = time.perf_counter()
            os.write(sys.stdout.fileno(), QUERY)
            read_reply(fd, timeout=2.0)
            elapsed = (time.perf_counter() - start) * 1e6
            if i >= args.warmup:
                samples_us.append(elapsed)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)

    result = {
        "label": args.label,
        "count": len(samples_us),
        "median_us": statistics.median(samples_us),
        "mean_us": statistics.fmean(samples_us),
        "p90_us": percentile(samples_us, 90),
        "p99_us": percentile(samples_us, 99),
        "min_us": min(samples_us),
    }

    print()
    print(f"DSR round trip over {result['count']} queries:")
    for key in ("median_us", "mean_us", "p90_us", "p99_us", "min_us"):
        print(f"  {key[:-3]:>6}: {result[key]:8.1f} us")

    if args.json:
        with open(args.json, "w") as f:
            json.dump(result, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
