#!/usr/bin/env python3
"""``specy-road worktree prune <ID>``: list what removing a leaf's worktree deletes; remove it with ``--yes``.

The checks are :func:`specy_road.worktree_prune.plan_prune`'s: the leaf's branch
merged into the integration branch, and nothing uncommitted, untracked, stashed
or held by no branch, in the worktree or in a ``nested_repos`` repository in it,
and no other repository's worktree or checkout inside it.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Collection

from specy_road.cli_entry import run_cli
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root
from specy_road.worktree_prune import plan_prune, remove


def _print_paths(heading: str, paths: Collection[str]) -> None:
    if paths:
        print(heading)
        for path in paths:
            print(f"  {path}")


def cmd_prune(ns: argparse.Namespace) -> int:
    plan = plan_prune(resolve_repo_root(ns), ns.node_id)
    if plan.refusals:
        print(f"error: not removing {plan.worktree}:", file=sys.stderr)
        for reason in plan.refusals:
            print(f"  - {reason}", file=sys.stderr)
        return 1
    print(f"{plan.worktree} ({plan.branch}) is merged and holds no unsaved work.")
    for _src, d, linked in plan.nested:
        print(f"  nested {'worktree' if linked else 'clone'} {d} goes with it")
    _print_paths("Removing it preserves these review files:", plan.handoffs.keys())
    _print_paths("Removing it deletes these ignored files:", plan.ignored)
    if not (plan.handoffs or plan.ignored):
        print("It holds no ignored files.")
    if not ns.yes:
        print("Nothing removed. Re-run with --yes to remove it.")
        return 0
    failure = remove(plan)
    if failure:
        print(f"error: {failure}", file=sys.stderr)
        return 1
    print(f"[ok] removed worktree {plan.worktree}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="specy-road")
    sub = p.add_subparsers(dest="cmd", required=True)
    wt = sub.add_parser("worktree", help="Retire a leaf's worktree.")
    wsub = wt.add_subparsers(dest="worktree_cmd", required=True)
    prune = wsub.add_parser(
        "prune",
        description=(
            "Remove work/.worktrees/<codename> for NODE_ID only when the worktree's HEAD and "
            "feature/rm-<codename>, local, remote-tracking and on the remote wherever they exist, are "
            "merged into the remote's actual integration tip (read with git ls-remote whatever the "
            "fetch refspec says, its commits fetched by name; a remote that cannot be read refuses), and "
            "it has no uncommitted changes, untracked non-ignored files, or stashes whose subject does not name another branch. Each nested_repos "
            "repository in it must also hold no uncommitted changes, stashes, or commits that no "
            "branch or remote-tracking ref of the main checkout's copy holds (a full clone's own "
            "branches and remote-tracking refs included). Any other directory in it holding a .git (another "
            "repository's linked worktree, checkout or submodule) or a bare repository, found by walking "
            "the filesystem, refuses, as does a directory that walk cannot read, naming its repository, branch and the commits "
            "its upstream lacks. Lists the local review files to preserve and each ignored file "
            "removal deletes, including those inside ignored directories. With --yes, saves "
            "review files for known roadmap nodes under the coordinating checkout's "
            "work/reviews/<ID>/recovered/<worktree-name>/ before removing any checkout."
        ),
    )
    prune.set_defaults(func=cmd_prune)
    prune.add_argument("node_id", metavar="NODE_ID")
    prune.add_argument("--yes", action="store_true", help="Remove the worktree after the checks pass.")
    add_repo_root_arg(prune)
    return p


def main(argv: list[str] | None = None) -> None:
    run_cli(build_parser, argv)


if __name__ == "__main__":
    main()
