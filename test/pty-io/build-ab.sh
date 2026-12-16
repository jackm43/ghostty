#!/usr/bin/env bash
# Builds two ReleaseFast copies of the macOS app for an A/B comparison:
#
#   <out>/Ghostty-base.app  from BASE (default: merge-base with origin/main)
#   <out>/Ghostty-pr.app    from HEAD (this branch)
#
# Each revision is built in its own git worktree so the build caches
# don't mix and your checkout is left alone.
#
# Usage: test/pty-io/build-ab.sh [output-dir]   (default: /tmp/ghostty-bench)
# Env:   BASE=<rev>  to compare against something other than origin/main.
set -euo pipefail

if [[ "$(uname)" != "Darwin" ]]; then
  echo "build-ab.sh builds the macOS app and must run on macOS" >&2
  exit 1
fi

repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
out=${1:-/tmp/ghostty-bench}
base=${BASE:-$(git -C "$repo" merge-base HEAD origin/main)}
head=$(git -C "$repo" rev-parse HEAD)
mkdir -p "$out"

build() {
  local name=$1 rev=$2
  local tree="$out/worktree-$name"

  echo "==> building $name ($rev)"
  git -C "$repo" worktree remove --force "$tree" 2>/dev/null || true
  git -C "$repo" worktree add --detach "$tree" "$rev"
  (cd "$tree" && zig build -Doptimize=ReleaseFast)

  rm -rf "$out/Ghostty-$name.app"
  cp -R "$tree/macos/build/ReleaseLocal/Ghostty.app" "$out/Ghostty-$name.app"
  echo "$rev" >"$out/Ghostty-$name.rev"
}

build base "$base"
build pr "$head"

echo
echo "Built:"
echo "  $out/Ghostty-base.app  ($base)"
echo "  $out/Ghostty-pr.app    ($head)"
