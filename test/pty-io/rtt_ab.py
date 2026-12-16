#!/usr/bin/env python3
"""Interleaved A/B terminal query round-trip benchmark for two builds.

For every run, launches a fresh app instance whose only command is
dsr_rtt.py, waits for it to finish, and collects its results. Builds are
run in ABBA order and medians across runs are reported.

Usage:
    test/pty-io/rtt_ab.py \\
        --app base=/tmp/ghostty-bench/Ghostty-base.app \\
        --app pr=/tmp/ghostty-bench/Ghostty-pr.app \\
        --rounds 10
"""

import argparse
import json
import shlex
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from throughput import CONFIG

HERE = Path(__file__).resolve().parent


def run_once(app: Path, count: int, warmup: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "rtt.json"
        command = " ".join(
            shlex.quote(part)
            for part in [
                sys.executable,
                str(HERE / "dsr_rtt.py"),
                f"--count={count}",
                f"--warmup={warmup}",
                f"--json={out}",
            ]
        )
        binary = app / "Contents" / "MacOS" / "ghostty"
        proc = subprocess.Popen(
            [str(binary), *CONFIG, f"--command={command}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            # The window closes when the command exits, and the app
            # quits with its last window.
            proc.wait(timeout=120)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if not out.exists():
            raise RuntimeError(f"{app} produced no results")
        return json.loads(out.read_text())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", action="append", required=True)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--warmup", type=int, default=200)
    parser.add_argument("--json", help="write raw results to this file")
    args = parser.parse_args()

    apps = {}
    for spec in args.app:
        name, _, path = spec.partition("=")
        apps[name] = Path(path)
    names = list(apps)
    results: dict[str, list[dict]] = {n: [] for n in names}

    for r in range(args.rounds):
        order = names if r % 2 == 0 else list(reversed(names))
        for name in order:
            res = run_once(apps[name], args.count, args.warmup)
            results[name].append(res)
            print(
                f"round {r + 1:>2}/{args.rounds} {name:<6} "
                f"median {res['median_us']:7.1f} us  "
                f"p99 {res['p99_us']:7.1f} us",
                flush=True,
            )

    print("\nMedian across runs:")
    medians = {}
    for name in names:
        medians[name] = {
            key: statistics.median(run[key] for run in results[name])
            for key in ("median_us", "p90_us", "p99_us")
        }
        m = medians[name]
        print(
            f"  {name:<6} median {m['median_us']:7.1f} us  "
            f"p90 {m['p90_us']:7.1f} us  p99 {m['p99_us']:7.1f} us"
        )
    if len(names) == 2:
        a, b = (medians[n]["median_us"] for n in names)
        print(f"  {names[1]} vs {names[0]}: {(b / a - 1) * 100:+.1f}% median")

    if args.json:
        with open(args.json, "w") as f:
            json.dump({"runs": results, "summary": medians}, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
