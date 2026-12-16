#!/usr/bin/env python3
"""Interleaved A/B pty throughput benchmark for two Ghostty builds.

Follows the method from the 1.4 pty pipelining PR: for every run, launch
a fresh app instance, then time `cat file > /dev/ttysN` into its
terminal from outside. Builds are run in ABBA order so slow drift
(thermals, background load) affects both equally, and medians are
reported.

Every instance uses the same config: no user config files, a fixed
window size, and no saved window state.

Usage:
    test/pty-io/throughput.py \\
        --app base=/tmp/ghostty-bench/Ghostty-base.app \\
        --app pr=/tmp/ghostty-bench/Ghostty-pr.app \\
        --file /tmp/ghostty-bench/ascii.txt \\
        --file /tmp/ghostty-bench/unicode.txt \\
        --rounds 10

Keep the windows visible and the machine otherwise idle while it runs.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Config shared by every instance so runs are comparable.
CONFIG = [
    "--config-default-files=false",
    "--window-save-state=never",
    "--window-width=160",
    "--window-height=50",
    "--confirm-close-surface=false",
    "--quit-after-last-window-closed=true",
]


def launch(app: Path, tty_file: Path) -> subprocess.Popen:
    """Launch a fresh instance whose shell records its tty and idles."""
    binary = app / "Contents" / "MacOS" / "ghostty"
    command = f"tty > {tty_file}; exec sleep 3600"
    return subprocess.Popen(
        [str(binary), *CONFIG, f"--command={command}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wait_for_tty(tty_file: Path, timeout: float = 15.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if tty_file.exists():
            path = tty_file.read_text().strip()
            if path.startswith("/dev/"):
                return path
        time.sleep(0.05)
    raise TimeoutError(f"instance never reported its tty ({tty_file})")


def run_once(app: Path, data: Path, settle: float) -> float:
    """Returns seconds taken to write the whole file into a fresh instance."""
    with tempfile.TemporaryDirectory() as tmp:
        tty_file = Path(tmp) / "tty"
        proc = launch(app, tty_file)
        try:
            tty_path = wait_for_tty(tty_file)
            # Let the window finish appearing and the first frames render.
            time.sleep(settle)
            with open(tty_path, "wb", buffering=0) as tty_out:
                start = time.perf_counter()
                subprocess.run(["cat", str(data)], stdout=tty_out, check=True)
                return time.perf_counter() - start
        finally:
            proc.kill()
            proc.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--app",
        action="append",
        required=True,
        help="NAME=PATH to a Ghostty.app (pass twice for A/B)",
    )
    parser.add_argument("--file", action="append", required=True)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--settle", type=float, default=1.0)
    parser.add_argument("--json", help="write raw results to this file")
    args = parser.parse_args()

    apps = {}
    for spec in args.app:
        name, _, path = spec.partition("=")
        apps[name] = Path(path)
        if not (apps[name] / "Contents" / "MacOS" / "ghostty").exists():
            print(f"not a Ghostty.app: {path}", file=sys.stderr)
            return 1
    names = list(apps)
    files = [Path(f) for f in args.file]

    times: dict[str, dict[str, list[float]]] = {
        f.name: {n: [] for n in names} for f in files
    }

    for r in range(args.rounds):
        # ABBA ordering: alternate which build goes first each round.
        order = names if r % 2 == 0 else list(reversed(names))
        for data in files:
            for name in order:
                elapsed = run_once(apps[name], data, args.settle)
                times[data.name][name].append(elapsed)
                mbps = data.stat().st_size / elapsed / 1e6
                print(
                    f"round {r + 1:>2}/{args.rounds} {data.name:<12} "
                    f"{name:<6} {elapsed * 1000:8.1f} ms  {mbps:7.1f} MB/s",
                    flush=True,
                )

    print("\nMedians:")
    summary = {}
    for data in files:
        size = data.stat().st_size
        row = {}
        for name in names:
            med = statistics.median(times[data.name][name])
            row[name] = {"median_s": med, "mb_per_s": size / med / 1e6}
        summary[data.name] = row
        parts = [
            f"{name} {row[name]['mb_per_s']:7.1f} MB/s" for name in names
        ]
        line = f"  {data.name:<12} " + "   ".join(parts)
        if len(names) == 2:
            a, b = (row[n]["mb_per_s"] for n in names)
            line += f"   ({(b / a - 1) * 100:+.1f}% {names[1]} vs {names[0]})"
        print(line)

    if args.json:
        with open(args.json, "w") as f:
            json.dump({"raw_s": times, "summary": summary}, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
