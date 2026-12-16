# pty I/O benchmarks

Tools for A/B testing changes to the pty read path (`src/termio/Exec.zig`)
on macOS. They follow the method from the 1.4 pty pipelining PR
(ghostty-org/ghostty#13209) as closely as its description allows, and add a
round-trip test that targets small-batch latency.

| File            | What it measures                                                         |
| --------------- | ------------------------------------------------------------------------ |
| `build-ab.sh`   | Builds ReleaseFast apps for the base and this branch                     |
| `gen-data.sh`   | Generates `ascii.txt` (6.5 MB) and `unicode.txt` (8 MB) with ghostty-gen |
| `throughput.py` | `cat file > /dev/ttysN` into fresh instances, interleaved A/B, medians   |
| `rtt_ab.py`     | Terminal query round trip (pty read + parse + reply), interleaved A/B    |
| `dsr_rtt.py`    | The round-trip test itself; can also be run by hand in any terminal      |
| `readsize.c`    | Histogram of pty read sizes (reproduces the macOS 1 KiB read cap)        |

Everything below assumes the defaults: data and builds in `/tmp/ghostty-bench`.

## Setup

Requires Xcode and the Zig version from `build.zig.zon`. `hyperfine` is
optional (`brew install hyperfine`).

```sh
test/pty-io/build-ab.sh        # builds two apps, a few minutes each
test/pty-io/gen-data.sh        # writes ascii.txt and unicode.txt
```

`build-ab.sh` compares `HEAD` against `git merge-base HEAD origin/main`. Set
`BASE=<rev>` to compare against something else.

## 1. Confirm the read cap

```sh
cc -O2 -o /tmp/readsize test/pty-io/readsize.c
/tmp/readsize /tmp/ghostty-bench/ascii.txt
```

On macOS nearly every read should be exactly 1024 bytes even with a 64 KiB
buffer. (On Linux, reads are typically ~4 KiB.)

## 2. Throughput (Mitchell's method)

```sh
test/pty-io/throughput.py \
  --app base=/tmp/ghostty-bench/Ghostty-base.app \
  --app pr=/tmp/ghostty-bench/Ghostty-pr.app \
  --file /tmp/ghostty-bench/ascii.txt \
  --file /tmp/ghostty-bench/unicode.txt \
  --rounds 10 --json /tmp/ghostty-bench/throughput.json
```

Each run launches a fresh instance (no user config, 160x50 window), then
times `cat` into its tty from outside. Keep the machine idle, plugged in,
and the windows visible.

**Expected for this PR:** no change. Bulk output still goes through the
pipeline. A drop here would be a regression.

## 3. Small-output latency (the point of this PR)

```sh
test/pty-io/rtt_ab.py \
  --app base=/tmp/ghostty-bench/Ghostty-base.app \
  --app pr=/tmp/ghostty-bench/Ghostty-pr.app \
  --rounds 10 --json /tmp/ghostty-bench/rtt.json
```

Each run sends 2,000 cursor-position queries (`ESC [ 6 n`) and times each
reply. Every query is a 4-byte write, so it takes the inline-parse path in
the PR build and the thread handoff in the base build. Rendering isn't
involved, so this isolates pty read + parse latency.

**Expected for this PR:** lower median and p90 for `pr`. The saving is one
thread wakeup per batch, so think tens of microseconds, not milliseconds.

To spot-check by hand, run `python3 test/pty-io/dsr_rtt.py` directly in a
terminal (not inside tmux or ssh, which answer or relay the query).

## 4. Animated output: DOOM-fire

Mitchell's PR also reported DOOM-Fire-Zig fps.

```sh
git clone https://github.com/const-void/DOOM-fire-zig /tmp/doom-fire
cd /tmp/doom-fire && zig build -Doptimize=ReleaseFast
```

Its build may need a different Zig version from Ghostty's; check its README.
Run the binary it builds (in `zig-out/bin/`) in a fresh window of each build at the same
window size, let it run ~30 seconds, quit, and read the fps it prints. Do
several alternating runs per build.

## 5. Keystroke-to-screen latency

`rtt_ab.py` covers the pty side only. For end-to-end latency including
rendering, use [Typometer](https://pavelfatin.com/typometer/) (Java, needs
Screen Recording permission). Run it against each build with the same font,
window size, and an empty shell prompt, and compare medians from several
alternating sessions.

## 6. In-terminal alternative (Linux reviewer's method)

Inside a window of each build:

```sh
hyperfine --warmup 3 --runs 20 \
  'clear; cat /tmp/ghostty-bench/ascii.txt > /dev/tty'
```

This is less isolated than `throughput.py` (each run reuses one instance)
but is the command used for the Linux numbers in the 1.4 PR.

## Notes

- Never run two benchmarks at once on the same machine.
- `ascii.txt` comes from `ghostty-gen +ascii`, which has no seed option, so
  regenerating it gives different (but statistically similar) content.
  Generate once and reuse the same files for every build.
- The 1.4 PR doesn't say how its files were made or how many runs it used,
  so absolute numbers won't match it exactly. Compare A against B on your
  machine.
