#!/usr/bin/env bash
# Review one leaf: trial-merge with WIP, rebuild the packet, then R1 (Terra since 2026-11-14); R2 (Grok) only after R1 approves.
# Usage: sr/tools/rv.sh <NODE_ID> <worktree-dir-name>
set -u
ID=$1; WT=$2
. "$(dirname "$0")/env.sh"
# Sol through Codex for 70% of leaves, Cursor for 30% (maintainer 2026-11-07); fixed per leaf so its rounds stay comparable.
if [ "${R1:-}" = gpt-5.6-sol-high ] && [ $(( $(printf %s "$ID" | cksum | cut -d' ' -f1) % 10 )) -lt 7 ]; then R1=gpt-6.1-sol; fi
S=$ROOT/sr/tools/specy-road; LOG=$ROOT/work/grind-logs; mkdir -p "$LOG"
cd "$ROOT" || exit 2
# A plain leaf (tier from the integration line's sheet, raised by a path floor: sr/tools/tier.py) gets the
# low-effort pair, cheapest first (maintainer 2026-11-09). Behavioural and trust leaves keep the configured pair.
TIER=$("$PY" "$ROOT/sr/tools/tier.py" "$ID" "sr/work/.worktrees/$WT" 2>/dev/null || echo behavioural)
if [ "$TIER" = plain ]; then R1=gpt-6.1-terra-low; R2=grok-4.7-low; fi   # Terra instead of Sol (maintainer 2026-11-14)
# While Cursor's Opus and GPT/Sol models are capped (flag file present), never route a Sol review through Cursor;
# Grok through Cursor still works. gpt-5.6-sol-high is the Cursor-routed Sol id; use Codex Sol instead.
[ -e "$ROOT/sr/work/orchestrator-2026-11-04/cursor-capped" ] && { [ "${R1:-}" = gpt-5.6-sol-high ] && R1=gpt-6.1-sol; [ "${R2:-}" = gpt-5.6-sol-high ] && R2=gpt-6.1-sol; }
# One reviewer turn; since M8.3 a refused one-shot record ("rerun requested") gets one automatic retry.
# A landing rewrites the checkout the reviewer's tooling imports from; an ImportError mid-run is that race, not
# the leaf: wait for the coordinator's git lock (held for the whole landing) and run the reviewer once more.
LOCK=$ROOT/sr/work/orchestrator-2026-11-04/git.lock
review_once() { $S prompt "$ID" --role reviewer --model "$1" --channel cli --run --repo-root "$PWD" > "$2" 2>&1
  if grep -qE "cannot import name|ImportError|ModuleNotFoundError" "$2"; then
    echo "--- retry after an import error (a landing was rewriting the checkout) ---" >> "$2"
    [ -e "$LOCK" ] && flock "$LOCK" true; sleep 10
    $S prompt "$ID" --role reviewer --model "$1" --channel cli --run --repo-root "$PWD" >> "$2" 2>&1
  elif grep -q "rerun requested" "$2" && grep -qE '"verdict": *"block"' "$2"; then
    # A refused answer that holds a block is never re-rolled into a fresh review that could approve (maintainer 2026-12-01).
    echo "--- no retry: the refused answer holds a block; the coordinator reads it ---" >> "$2"
    echo "$(date +%T) ATTN LOST BLOCK $ID $1: the reviewer's answer held a block but was refused (text after the JSON); not re-run; read $2" >> "$ROOT/sr/work/orchestrator-2026-11-04/dispatch.log"
  elif grep -q "rerun requested" "$2"; then echo "--- retry after a refused record ---" >> "$2"
    $S prompt "$ID" --role reviewer --model "$1" --channel cli --run --repo-root "$PWD" >> "$2" 2>&1; fi; }
# Real conflicts only: finish-this-task resolves the generated bookkeeping files itself.
real_conflicts() { git -C "$1" merge-tree --write-tree --name-only origin/WIP/improvements-0-3-1 HEAD 2>/dev/null | sed -n '2,/^$/p' | grep -v -E '^$|^sr/roadmap/registry\.yaml$|^sr/roadmap-context\.md$|^sr/roadmap\.md$'; }
git fetch -q origin WIP/improvements-0-3-1 2>/dev/null
B=$(git -C "sr/work/.worktrees/$WT" branch --show-current)
C=$(real_conflicts "sr/work/.worktrees/$WT")
if [ -n "$C" ]; then echo "$ID: MERGE CONFLICT with WIP:" $C; exit 3; fi
$S review-packet "$ID" --ref "$B" >/dev/null 2>&1
Z=$(grep '^- `.*outside touch zones\*\*' "sr/work/reviews/$ID/PACKET.md" | sed 's/  \*\*.*//')
if [ -n "$Z" ]; then echo "$ID: OUT OF ZONE: $Z"; exit 4; fi
# Review rules v2 (operator-approved 2026-11-11): the round (1 = no earlier reviewed commit) and the trust paths in the
# fix diff (since the first blocked commit; tier.TRUST less the sheet's "Path floor reviewed:" names) go to the reviewers.
CTX="sr/work/reviews/$ID/rules-v2-context.md"
"$PY" - "$ID" "sr/work/.worktrees/$WT" "$ROOT" > "$CTX" 2>/dev/null <<'PYEOF' || printf '\n## Rules v2 context\n\nThe round could not be read: treat this as round 2 on and write fix_trust.\n' > "$CTX"
import re, subprocess, sys
from pathlib import Path
leaf, wt, root = sys.argv[1:]
sys.path.insert(0, f"{root}/sr/tools")
import tier
git = lambda *a: subprocess.run(["git", "-C", wt, *a], capture_output=True, text=True, check=True).stdout
head, d = git("rev-parse", "HEAD").strip(), Path(root, "sr/work/reviews", leaf)
def field(f, k):
    m = re.search(rf"^{k}: (\S+)", f.read_text(errors="replace"), re.M)
    return m.group(1).strip("'\"") if m else ""
recs = sorted((d / "history").glob("*.md")) + sorted(d.glob("REVIEW-*.md"), key=lambda f: f.stat().st_mtime)
earlier = [f for f in recs if field(f, "commit") and field(f, "commit") != head]
print("\n## Rules v2 context\n")
if not earlier:
    print("Round 1: no earlier reviewed commit. Add the input-class inventory (review-addendum, rules v2).")
    sys.exit()
first = next((field(f, "commit") for f in recs if field(f, "verdict") == "block"), None)
mine = set(git("diff", "--name-only", git("merge-base", "origin/WIP/improvements-0-3-1", head).strip(), head).split())
paths = [p for p in git("diff", "--name-only", first, head).split()
         if p in mine and tier.TRUST.match(p) and not tier.reviewed_covers(leaf, p)] if first else []
print(f"Round 2 on. Trust paths in the fix diff (since the first blocked commit {str(first)[:8]}): "
      + (", ".join(paths) + ". Write fix_trust." if paths else "none; fix_trust is not needed."))
PYEOF
cat "$CTX" >> "sr/work/reviews/$ID/PACKET.md"
cd "sr/work/.worktrees/$WT/sr" || exit 2
review_once "${R1:-cursor-grok-4.6-high}" "$LOG/$ID-r1.log"
cd "$ROOT"
V=$(grep -m1 '^verdict' "sr/work/reviews/$ID/REVIEW-${R1:-cursor-grok-4.6-high}.md" 2>/dev/null | awk '{print $2}')
# Era C17.68 (operator 2026-12-14 "yes, fix all four checks and restart"): since M16.8.59 reviewers file verdict "pass"; "approve" stays valid for older records.
if [ "$V" != "approve" ] && [ "$V" != "pass" ]; then echo "$ID: ${R1:-cursor-grok-4.6-high} ${V:-no-record}"; exit 5; fi
# A leaf Grok wrote: a Grok review does not count for it, so the second family is Claude (maintainer 2026-11-08).
if compgen -G "sr/work/reviews/$ID/READY-grok*" >/dev/null || compgen -G "sr/work/reviews/$ID/READY-cursor-grok*" >/dev/null; then R2=$(cat "$ROOT/sr/work/orchestrator-2026-11-04/claude-reviewer.txt" 2>/dev/null || echo claude-opus-5-5-review); fi   # file: maintainer 2026-11-20
cd "sr/work/.worktrees/$WT/sr" || exit 2
review_once "${R2:-gpt-5.6-sol-high}" "$LOG/$ID-r2.log"
cd "$ROOT"
$S handoff status "$ID" 2>&1 | grep -E "policy" | sed "s/^/$ID: /"
