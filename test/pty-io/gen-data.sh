#!/usr/bin/env bash
# Generates the throughput corpora used by throughput.py, matching the
# sizes in the 1.4 pty pipelining PR (ascii.txt 6.5 MB, unicode.txt 8 MB).
#
# Uses Ghostty's own synthetic data generator. Generate once and reuse
# the same files for every build you compare.
#
# Usage: test/pty-io/gen-data.sh [output-dir]   (default: /tmp/ghostty-bench)
set -euo pipefail

repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
out=${1:-/tmp/ghostty-bench}
mkdir -p "$out"

# The generator's speed doesn't matter, but use ReleaseFast like the
# benchmark tools docs recommend so this stays quick.
build_args=(-Demit-bench -Doptimize=ReleaseFast)
if [[ "$(uname)" == "Darwin" ]]; then
  build_args+=(-Demit-macos-app=false)
fi
(cd "$repo" && zig build "${build_args[@]}")

gen="$repo/zig-out/bin/ghostty-gen"

# ghostty-gen streams forever, so cut it to size. The generator exits
# with an error when head closes the pipe; that's expected.
"$gen" +ascii --line-min=20 --line-max=200 | head -c 6500000 >"$out/ascii.txt" || true
"$gen" +utf8 --seed=1 | head -c 8000000 >"$out/unicode.txt" || true

ls -l "$out"/ascii.txt "$out"/unicode.txt
