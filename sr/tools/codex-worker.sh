#!/bin/sh
# codex-worker.sh <model> <fresh|resume> <session or -> <prompt file> <reviews dir>: one Codex executor turn.
# Like claude-worker.sh, it sources env.sh so the turn's shell has this checkout's specy-road shim and interpreter
# first on PATH (a bare Codex launch inherits the dispatcher's PATH, which has neither).
# It also grants the narrow writable roots the maintainer approved on 2026-12-08 (M16.8.38): the linked worktree's
# git dir, the common git dir's objects, refs and logs, the shared sessions directory and this leaf's review
# directory. .git config and hooks stay read-only. On resume, -c carries the grant (codex exec resume has no --add-dir).
# network_access=true (maintainer 2026-12-08): Codex's seccomp filter refuses socketpair() without it, which hangs the
# PM GUI tests' in-process Starlette client; the switch also allows outbound network for the turn.
model=$1 mode=$2 session=$3 prompt=$4 reviews=$5
. "$(dirname "$0")/env.sh"
gd=$(git rev-parse --path-format=absolute --git-dir) || exit 2
cd_=$(git rev-parse --path-format=absolute --git-common-dir) || exit 2
roots="\"$gd\",\"$cd_/objects\",\"$cd_/refs\",\"$cd_/logs\",\"$ROOT/sr/work/.sessions\""
[ -n "$reviews" ] && { mkdir -p "$reviews" && roots="$roots,\"$reviews\""; }
mkdir -p "$ROOT/sr/work/.sessions"
set -- --json -m "$model" -c sandbox_mode=workspace-write -c approval_policy=never \
  -c "sandbox_workspace_write.writable_roots=[$roots]" -c sandbox_workspace_write.network_access=true --skip-git-repo-check
if [ "$mode" = resume ]; then exec codex exec resume "$@" "$session" - < "$prompt"; fi
exec codex exec "$@" - < "$prompt"
