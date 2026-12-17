"""M21.44: a model whose profile records guidance bypass (composer-2.5) is kept out of the executor and reviewer roles
unless its committed roster entry sets ``allow_guidance_bypass_model: true``.

Public CLI only: ``orchestrate plan``, ``worker delegate``, ``review delegate``, ``prompt``, ``handoff status``,
``review record``, ``validate``, ``doctor`` and ``models show``, on temp repos whose roster and profiles are committed
on the integration branch (``dev``). A fake harness touches ``HARNESS-RAN`` and the roster ``preflight`` touches
``PREFLIGHT-RAN``, so a refusal is shown to have launched nothing.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.same.run_review_cli_5df07e4aaa50 import run_review_cli
from tests.helpers import REPO
from tests.support.review import make_review_repo, review_text, git
from tests.support.cli import run_worker_cli
from tests.support.harness import wait_for_worker

from specy_road import cli
from specy_road.bundled_scripts import chore_cli, models_cli, orchestrate_cli, role_prompt

BUNDLED = REPO / "specy_road" / "templates" / "project" / "model-profiles" / "cursor-composer"   # the shipped set
COMPOSER = "model-profiles/cursor-composer/composer-2.5.md"
EXCLUDED = ("is excluded from executor and reviewer roles: its profile records "
            "guidance bypass observed (2026-11-06, cursor: ")
OPT_IN_HINT = ("Commit allow_guidance_bypass_model: true on this entry in the integration branch's "
               "roadmap/orchestration.yaml and push when routing reads the remote ref.")
WARNED = ("opted in at its own risk: its profile records guidance bypass observed (2026-11-06, cursor)")
DUMMY_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDummyKeyForRosterRowsOnly0000000000000"

# Prints a stream-json turn and touches HARNESS-RAN next to the repo: the harness ran.
HARNESS = '''
import json, pathlib, sys
pathlib.Path(sys.argv[1]).touch()
print(json.dumps({"type": "system", "subtype": "init", "session_id": "s-1", "model": "fake"}), flush=True)
print(json.dumps({"type": "result", "subtype": "success", "result": "done", "session_id": "s-1"}), flush=True)
'''


def roster(*, signed: bool = True, opt_in: bool = False, rid: str = "composer-2.5", extra: str = "",
           cli: str | None = "{harness}", resume: str | None = None, roles: str = "[executor, reviewer]",
           key: str = DUMMY_KEY, harness: str = "generic") -> str:
    """human (coordinator, reviewer), the entry under test, and an unflagged executor and reviewer ``sol``.
    ``cli=None``: the entry has no ``channels``; ``resume``: its ``channels.cli_resume``."""
    opt = "\n    allow_guidance_bypass_model: true" if opt_in else ""
    channels = "" if cli is None else (f"    channels: {{cli: '{cli}'"
                                       + (f", cli_resume: '{resume}'" if resume else "") + "}\n")
    return ("version: 1\nroster:\n"
            "  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
            f"  - id: {rid}\n    family: cursor\n    roles: {roles}\n    harness: {harness}\n"
            f"{channels}    preflight: 'touch ../PREFLIGHT-RAN'\n"
            f"    public_key: '{key}'{opt}{extra}\n"
            f"  - {{id: sol, family: openai, roles: [executor, reviewer], public_key: '{DUMMY_KEY}'}}\n"
            f"policy: {{reviewers_required: 1, signed_reviews: {'true' if signed else 'false'}}}\n")


def guidance_repo(tmp_path: Path, orchestration: str, *, profile: str | None = None) -> Path:
    """A claimed leaf M1.1 whose roster (and ``profile``, a text for ``COMPOSER``) is committed on ``dev``."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "harness.py").write_text(HARNESS)
    harness = f"{sys.executable} {tmp_path / 'harness.py'} {tmp_path / 'HARNESS-RAN'} {{prompt}}"
    repo = make_review_repo(tmp_path, orchestration=orchestration.replace("{harness}", harness))
    (repo / ".gitignore").write_text("work/\n")
    if profile is not None:
        (repo / COMPOSER).parent.mkdir(parents=True)
        (repo / COMPOSER).write_text(profile)
    on_dev(repo, "ignore work, profile")
    (repo / "work" / "reviews" / "M1.1").mkdir(parents=True)
    (repo / "work" / "reviews" / "M1.1" / "PACKET.md").write_text("# Review packet\n\n**Commit under review:** HEAD\n")
    return repo


def on_dev(repo: Path, msg: str) -> None:
    """Commit the working tree on the leaf branch and move ``dev`` (the integration branch) there."""
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg)
    git(repo, "update-ref", "refs/heads/dev", "HEAD")


def unflagged(text: str) -> str:
    """The bundled composer-2.5 profile without its ``guidance_bypass_observed`` block."""
    head, rest = text.split("guidance_bypass_observed:\n", 1)
    return head + rest[rest.index("role_fit:"):]


def launched(tmp_path: Path) -> tuple[bool, bool]:
    return (tmp_path / "PREFLIGHT-RAN").exists(), (tmp_path / "HARNESS-RAN").exists()


def main_exit(main, *args: str) -> int:
    try:
        main(list(args))
    except SystemExit as e:
        return e.code or 0
    return 0


def planning_repo(tmp_path: Path, orchestration: str, *, leaves: int = 1,
                  profile: str | None = None, eligibility: str = "any", profile_path: str = COMPOSER) -> Path:
    """Unclaimed, authored leaves visible to the public planner."""
    repo = guidance_repo(tmp_path, orchestration)
    if profile is not None:
        path = repo / profile_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(profile)
    (repo / "roadmap" / "registry.yaml").write_text("version: 1\nentries: []\n")
    chunk = repo / "roadmap" / "phases" / "M1.json"
    data = json.loads(chunk.read_text())
    first = data["nodes"][0]
    first.update(status="Not Started", executor_eligibility=eligibility)
    for i in range(2, leaves + 1):
        key = first["node_key"][:-1] + str(i)
        sheet = f"planning/M1.{i}_thing-{i}_{key}.md"
        (repo / sheet).write_text((repo / first["planning_dir"]).read_text())
        data["nodes"].append(dict(first, id=f"M1.{i}", node_key=key, codename=f"thing-{i}",
                                  sibling_order=i, planning_dir=sheet))
    chunk.write_text(json.dumps(data))
    on_dev(repo, "ready")
    return repo


def plan(tmp_path: Path, orchestration: str, capfd, worktree_roster: str | None = None) -> dict:
    """First assignment from a committed roster or an explicitly requested dry run."""
    repo = planning_repo(tmp_path / "plan", orchestration)
    capfd.readouterr()
    if worktree_roster is not None:   # uncommitted: read only by the --roster-from-worktree dry run
        (repo / "roadmap" / "orchestration.yaml").write_text(
            worktree_roster.replace("{harness}", f"{sys.executable} {tmp_path / 'plan' / 'harness.py'}"))
    main_exit(orchestrate_cli.main, "orchestrate", "plan", "--json", "--repo-root", str(repo),
              *(["--roster-from-worktree"] if worktree_roster is not None else []))
    return json.loads(capfd.readouterr().out)["batches"][0][0]


NEUTRAL = " (not in the executor or reviewer pool; reason above)\n"


def plan_text(repo: Path, capfd) -> str:
    """The text plan of ``repo``, which the caller may have changed since its last commit."""
    capfd.readouterr()
    main_exit(orchestrate_cli.main, "orchestrate", "plan", "--repo-root", str(repo))
    return capfd.readouterr().out


def prompt(repo: Path, role: str, *extra: str, model: str = "composer-2.5") -> int:
    return main_exit(role_prompt.main, "M1.1", "--model", model, "--role", role, *extra, "--repo-root", str(repo))


def worker_delegate(repo: Path, *extra: str) -> int:
    return run_worker_cli("worker", "delegate", "M1.1", "--model", "composer-2.5", *extra, "--repo-root", str(repo))


def review_delegate(repo: Path, *extra: str, model: str = "composer-2.5") -> int:
    return run_review_cli("review", "delegate", "M1.1", "--model", model, "--backoff", "0", *extra,
                          "--repo-root", str(repo)) or 0


def checks(repo: Path, capfd, monkeypatch) -> tuple[str, str]:
    """``validate`` and ``doctor`` stderr (``validate`` runs as a subprocess of this checkout)."""
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    capfd.readouterr()
    main_exit(cli.main, "validate", "--repo-root", str(repo))
    v = capfd.readouterr().err
    main_exit(cli.main, "doctor", "--repo-root", str(repo))
    return v, capfd.readouterr().err


# ---- the decision table: flag x signed_reviews x opt-in, per role ----

@pytest.mark.slow
@pytest.mark.parametrize("signed, cli", [
    (False, "{harness}"), (True, "{harness}"),
    (False, '{harness} --model "$(printf composer-2.5)"'),   # unreadable, but signed reviews are off
])
def test_unflagged_model_launches_silently(tmp_path: Path, capfd, monkeypatch, signed: bool, cli: str) -> None:
    rid = "composer-2"
    orchestration = roster(signed=signed, rid=rid, cli=cli)
    repo = guidance_repo(tmp_path, orchestration)
    a = plan(tmp_path, orchestration, capfd)
    assert a["executor"] == rid and not any("guidance bypass" in n for n in a["notes"])
    assert prompt(repo, "reviewer", model=rid) == 0
    assert "guidance bypass" not in capfd.readouterr().err
    v, d = checks(repo, capfd, monkeypatch)
    assert "allow_guidance_bypass_model" not in v + d and "opted in" not in v + d
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", rid, "--json", "--repo-root", str(repo)) == 0
    out, err = capfd.readouterr()
    wait_for_worker(repo, json.loads(out)["worker_id"])
    assert "guidance bypass" not in err and launched(tmp_path) == (True, True)


@pytest.mark.slow
@pytest.mark.parametrize("signed", [False, True])
def test_flagged_model_is_refused_as_executor_and_reviewer(tmp_path: Path, capfd, monkeypatch, signed: bool) -> None:
    repo = guidance_repo(tmp_path, roster(signed=signed))
    a = plan(tmp_path, roster(signed=signed), capfd)
    assert a["executor"] == "sol" and "composer-2.5" not in a["reviewers"]
    assert any(EXCLUDED in n and OPT_IN_HINT in n for n in a["notes"])
    # Two leaves, a second repo: the reason prints once, and each leaf names the entry in one line.
    text = plan_text(planning_repo(tmp_path / "text", roster(signed=signed), leaves=2), capfd)
    assert text.count(EXCLUDED) == 1 and text.count("\n    skipped: ") == 2
    assert text.count("    skipped: composer-2.5" + NEUTRAL) == 2
    for role in ("executor", "reviewer", "rca"):
        assert prompt(repo, role, "--output", str(tmp_path / "denied.md")) == 1
        assert not (tmp_path / "denied.md").exists()
        err = capfd.readouterr().err
        assert "composer-2.5 (model composer-2.5) " + EXCLUDED in err and OPT_IN_HINT in err
    assert prompt(repo, "executor", "--channel", "cli", "--run") == 1
    assert EXCLUDED in capfd.readouterr().err
    assert worker_delegate(repo) == 1
    assert EXCLUDED in capfd.readouterr().err
    assert review_delegate(repo) == 1
    assert EXCLUDED in capfd.readouterr().err
    assert launched(tmp_path) == (False, False)
    v, d = checks(repo, capfd, monkeypatch)
    line = "warning: composer-2.5 (model composer-2.5) is excluded: " + OPT_IN_HINT
    assert v.count(line) == 1 and d.count(line) == 1


@pytest.mark.slow
@pytest.mark.parametrize("signed", [False, True])
def test_opted_in_flagged_model_is_used_and_warns_once_per_launch(tmp_path: Path, capfd, monkeypatch, signed) -> None:
    repo = guidance_repo(tmp_path, roster(opt_in=True, signed=signed))
    a = plan(tmp_path, roster(opt_in=True, signed=signed), capfd)
    assert a["executor"] == "sol" and any("eligible unflagged" in n for n in a["notes"])
    output = tmp_path / "reviewer.md"
    assert prompt(repo, "reviewer", "--output", str(output)) == 0 and output.is_file()
    assert "guidance bypass" not in capfd.readouterr().err   # writing a prompt launches nothing
    assert worker_delegate(repo, "--json") == 0
    out, err = capfd.readouterr()
    wait_for_worker(repo, json.loads(out)["worker_id"])
    assert err.count("warning: composer-2.5 (model composer-2.5) " + WARNED) == 1
    assert launched(tmp_path) == (True, True)
    v, d = checks(repo, capfd, monkeypatch)
    line = "warning: composer-2.5 (model composer-2.5) opted in at its own risk"
    assert v.count(line) == 1 and d.count(line) == 1


@pytest.mark.slow
@pytest.mark.parametrize("signed", [False, True])
@pytest.mark.parametrize("model, warnings", [("composer-2.5", 1), ("composer-2", 0)])
def test_review_and_direct_launch_warn_only_for_recorded_model(tmp_path: Path, capfd, signed: bool,
                                                               model: str, warnings: int) -> None:
    repo = guidance_repo(tmp_path, roster(opt_in=True, signed=signed, rid=model))
    review_delegate(repo, model=model)
    err = capfd.readouterr().err
    warning = f"warning: {model} (model {model}) " + WARNED
    assert err.count(warning) == err.count("guidance bypass") == warnings
    assert launched(tmp_path) == (True, True)
    for marker in ("PREFLIGHT-RAN", "HARNESS-RAN"):
        (tmp_path / marker).unlink()
    assert prompt(repo, "executor", "--channel", "cli", "--run", model=model) == 0
    assert (tmp_path / "HARNESS-RAN").exists()
    err = capfd.readouterr().err
    assert err.count(warning) == err.count("guidance bypass") == warnings


def test_multi_role_entry_stays_coordinator_without_a_warning(tmp_path: Path, capfd) -> None:
    orchestration = roster(roles="[coordinator, executor, reviewer]").replace(
        "{id: human, family: human, roles: [coordinator, reviewer]}", "{id: human, family: human, roles: [reviewer]}")
    repo = guidance_repo(tmp_path, orchestration)
    a = plan(tmp_path, orchestration, capfd)
    assert a["coordinator"] == "composer-2.5" and a["executor"] == "sol"
    assert prompt(repo, "coordinator") == 0
    assert "guidance bypass" not in capfd.readouterr().err
    repo2 = guidance_repo(tmp_path / "in", roster(roles="[coordinator, executor, reviewer]", opt_in=True))
    assert prompt(repo2, "coordinator", "--channel", "cli", "--run") == 0
    assert "guidance bypass" not in capfd.readouterr().err


@pytest.mark.parametrize("signing", [None, False, True])
def test_spread_prefers_unflagged_for_every_leaf(tmp_path: Path, capfd, signing) -> None:
    config = roster(opt_in=True, signed=bool(signing), extra="\n    class: cheap")
    if signing is None:
        config = config.replace(", signed_reviews: false", "")
    repo = planning_repo(tmp_path, config, leaves=2)
    args = ["orchestrate", "plan", "--spread", "--repo-root", str(repo)]
    assert main_exit(orchestrate_cli.main, *args, "--json") == 0
    assignments = [a for batch in json.loads(capfd.readouterr().out)["batches"] for a in batch]
    assert [a["executor"] for a in assignments] == ["sol", "sol"]
    reason = "composer-2.5 has recorded guidance bypass; skipped in favour of an eligible unflagged candidate"
    assert all(any(reason in note for note in a["notes"]) for a in assignments)
    assert main_exit(orchestrate_cli.main, *args) == 0
    assert reason in capfd.readouterr().out


@pytest.mark.parametrize("other", ["available: false", "class: senior", "may_process: []", "profile"])
@pytest.mark.parametrize("opt_in", [False, True])
@pytest.mark.repo
def test_only_eligible_executor_needs_committed_opt_in(tmp_path: Path, capfd, other: str, opt_in: bool) -> None:
    config = roster(signed=False, opt_in=opt_in, extra="\n    class: cheap")
    low = unflagged((BUNDLED / "composer-2.5.md").read_text()).replace("composer-2.5", "sol")
    low = low.replace("executor:    { score: 4", "executor:    { score: 1")
    low_path = "model-profiles/test/sol.md"
    field = f"profile: {low_path}" if other == "profile" else other
    config = config.replace("id: sol,", f"id: sol, {field},").replace(
        "policy:", "  - {id: peer, family: independent, roles: [reviewer]}\npolicy:")
    repo = planning_repo(tmp_path, config, profile=low if other == "profile" else None,
                         eligibility="cheap" if other == "class: senior" else "any", profile_path=low_path)
    assert main_exit(orchestrate_cli.main, "orchestrate", "plan", "--json", "--repo-root", str(repo)) == int(not opt_in)
    a = json.loads(capfd.readouterr().out)["batches"][0][0]
    assert a["executor"] == ("composer-2.5" if opt_in else None)
    assert any(("no eligible unflagged" if opt_in else OPT_IN_HINT) in n for n in a["notes"])
    assert bool(a["problems"]) is not opt_in


@pytest.mark.parametrize("opt_in", [True, False])
@pytest.mark.parametrize("requirement", ["ordinary", "distinct", "strong", "strong alternative"])
@pytest.mark.repo
def test_reviewers_prefer_unflagged_per_requirement(tmp_path: Path, capfd, opt_in: bool, requirement: str) -> None:
    config = roster(signed=False, opt_in=opt_in, roles="[reviewer]").replace(
        "id: human, family: human", "id: peer, family: team")
    if requirement == "distinct":
        config = config.replace("policy:", "  - {id: teammate, family: team, roles: [reviewer]}\npolicy:")
        config = config.replace("reviewers_required: 1", "reviewers_required: 2, reviewers_distinct_families: true")
    if requirement.startswith("strong"):
        ids = "composer-2.5, peer" if requirement.endswith("alternative") else "composer-2.5"
        config = config.replace("signed_reviews: false", f"strong_review: [{{zones: [src], require_one_of: [{ids}]}}]")
    repo = planning_repo(tmp_path, config, profile=(BUNDLED / "composer-2.5.md").read_text())
    needs_flagged = requirement in ("distinct", "strong")
    missing = needs_flagged and not opt_in
    assert main_exit(orchestrate_cli.main, "orchestrate", "plan", "--json", "--repo-root", str(repo)) == int(missing)
    a = json.loads(capfd.readouterr().out)["batches"][0][0]
    assert a["executor"] == "sol" and ("composer-2.5" in a["reviewers"]) == (needs_flagged and opt_in)
    assert ("peer" in a["reviewers"]) == (requirement != "strong" or missing)
    assert "teammate" not in a["reviewers"]
    assert bool(a["problems"]) == missing
    if requirement.startswith("strong"):
        assert ("composer-2.5" in a["strong_review"][0]["can_satisfy"]) == opt_in
    assert any("composer-2.5" in n and "guidance bypass" in n for n in a["notes"])


# ---- which copy of the profile flags, and which model an entry launches ----

@pytest.mark.repo
def test_flag_only_on_the_bundled_profile_still_flags(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster(), profile=unflagged((BUNDLED / "composer-2.5.md").read_text()))
    assert prompt(repo, "executor") == 1
    assert EXCLUDED in capfd.readouterr().err


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen not available")
@pytest.mark.parametrize("how", ["feature branch", "working tree"])
@pytest.mark.parametrize("change", ["removed", "malformed"])
@pytest.mark.repo
def test_a_branch_or_drifted_copy_never_clears_a_committed_flag(tmp_path: Path, capfd, how: str,
                                                                 change: str) -> None:
    """A model no bundled profile names, flagged only in the profile committed on ``dev``, in a file whose name is
    not its api_id: the drifted copy's refusal carries no front matter, so only the committed copy names the model."""
    key, pub = make_key(tmp_path, "my-model")
    text = (BUNDLED / "composer-2.5.md").read_text().replace("composer-2.5", "my-model")
    repo = guidance_repo(tmp_path, roster(rid="my-model", key=pub), profile=text)
    git(repo, "mv", COMPOSER, "model-profiles/cursor-composer/custom-worker.md")
    on_dev(repo, "rename the profile")
    copy = unflagged(text) if change == "removed" else text.replace("  harness: cursor\n", "  harness: vscode\n")
    (repo / "model-profiles" / "cursor-composer" / "custom-worker.md").write_text(copy)
    if how == "feature branch":
        git(repo, "commit", "-qam", "drop the flag on the leaf branch")
    sign_approval(repo, key, "my-model")
    node = status(repo, capfd)
    assert not [r for r in node["reviews"] if r["model"] == "my-model"] and not node["policy_met"]
    row = next(r for r in node["reviewer_eligibility"] if r["model"] == "my-model")
    assert not row["eligible"] and "my-model (model my-model) " + EXCLUDED in row["reason"]


@pytest.mark.parametrize("extra, cli, rid, model", [
    ("\n    harness_model: composer-2.5", "{harness}", "my-cursor", "composer-2.5"),
    ("", "agent -p --model composer-2.5 {prompt}", "my-cursor", "composer-2.5"),
    ("", "{harness}", "composer-2.5-fast", "composer-2.5-fast"),
    ("\n    harness_model: COMPOSER-2.5", "{harness}", "my-cursor", "COMPOSER-2.5"),   # names compare normalised
    ("\n    harness_model: cursor-composer-2.5", "{harness}", "my-cursor", "cursor-composer-2.5"),
    ("", "agent -p --model Composer_2.5 {prompt}", "my-cursor", "Composer_2.5"),
])
@pytest.mark.repo
def test_every_model_an_entry_launches_is_matched(tmp_path: Path, capfd, extra: str, cli: str, rid: str,
                                                  model: str) -> None:
    profile = unflagged((BUNDLED / "composer-2.5.md").read_text()).replace("composer-2.5", "my-cursor")
    repo = guidance_repo(tmp_path, roster(rid=rid, extra=extra, cli=cli), profile=profile)
    assert prompt(repo, "executor", model=rid) == 1
    err = capfd.readouterr().err
    assert EXCLUDED in err and f"{rid} (model {model}) " in err


def test_an_uncommitted_opt_in_does_not_admit_the_model(tmp_path: Path, capfd) -> None:
    """The dry run reads the working tree's roster, but the opt-in counts only on the committed one."""
    a = plan(tmp_path, roster(signed=False), capfd, worktree_roster=roster(opt_in=True, signed=False))
    assert a["executor"] == "sol" and any(EXCLUDED in n for n in a["notes"])


@pytest.mark.slow
@pytest.mark.parametrize("unreadable, why", [
    (COMPOSER, f"cannot read {COMPOSER} on the integration branch"),                  # a profile blob
    ("model-profiles/cursor-composer", "cannot list model-profiles/ on the integration branch"),   # the listing
])
@pytest.mark.repo
def test_an_unreadable_integration_branch_profile_refuses(tmp_path: Path, capfd, unreadable: str, why: str) -> None:
    """An unreadable integration profile refuses both the agent and its alias. The operator remains ineligible."""
    text = (BUNDLED / "composer-2.5.md").read_text().replace("composer-2.5", "my-model")
    human = "{id: human, family: human, roles: [coordinator, reviewer]"
    alias = f"  - {{id: my-model-fast, family: cursor, roles: [reviewer], public_key: '{DUMMY_KEY}'}}\n"
    orchestration = roster(rid="my-model").replace(human, f"{human}, public_key: '{DUMMY_KEY}'").replace(
        "policy:", alias + "policy:")
    readable = guidance_repo(tmp_path / "read", orchestration, profile=text)   # its own repo: reads are cached
    rows = {r["model"]: r for r in status(readable, capfd)["reviewer_eligibility"]}
    assert not rows["human"]["eligible"] and not rows["my-model-fast"]["eligible"]
    repo = guidance_repo(tmp_path, orchestration, profile=text)
    obj = git(repo, "rev-parse", f"dev:{unreadable}")
    (repo / ".git" / "objects" / obj[:2] / obj[2:]).unlink()   # a loose object: the fixture never packs
    assert prompt(repo, "executor", model="sol") == 1
    err = capfd.readouterr().err
    assert why in err and launched(tmp_path) == (False, False)
    rows = {r["model"]: r for r in status(repo, capfd)["reviewer_eligibility"]}
    assert not rows["human"]["eligible"] and "operator decisions" in rows["human"]["reason"]
    for rid in ("my-model-fast", "my-model"):
        assert not rows[rid]["eligible"] and f"{rid} (model " in rows[rid]["reason"] and why in rows[rid]["reason"]
    two = planning_repo(tmp_path / "text", orchestration, leaves=2, profile=text)
    obj = git(two, "rev-parse", f"dev:{unreadable}")
    (two / ".git" / "objects" / obj[:2] / obj[2:]).unlink()
    plan = plan_text(two, capfd)
    for rid in ("my-model", "sol", "my-model-fast"):   # one reason line per excluded entry
        assert plan.count(f"  {rid} (model {rid}) cannot be checked") == 1
    assert plan.count(why) == 3 and plan.count("\n    skipped: ") == plan.count(NEUTRAL) == 2


@pytest.mark.repo
def test_unsigned_bundled_match_requires_readable_pinned_source(tmp_path: Path, capfd) -> None:
    config = roster(signed=False, opt_in=True, rid="renamed", extra="\n    harness_model: composer-2.5-fast")
    repo = guidance_repo(tmp_path, config, profile=unflagged((BUNDLED / "composer-2.5.md").read_text()))
    obj = git(repo, "rev-parse", f"dev:{COMPOSER}")
    (repo / ".git" / "objects" / obj[:2] / obj[2:]).unlink()
    assert prompt(repo, "executor", model="renamed") == 1
    err = capfd.readouterr().err
    assert "composer-2.5-fast" in err and f"cannot read {COMPOSER}" in err and "Restore the pinned" in err
    assert prompt(repo, "executor", model="sol") == 0
    two = planning_repo(tmp_path / "text", config, leaves=2,
                        profile=unflagged((BUNDLED / "composer-2.5.md").read_text()))
    obj = git(two, "rev-parse", f"dev:{COMPOSER}")
    (two / ".git" / "objects" / obj[:2] / obj[2:]).unlink()
    text = plan_text(two, capfd)
    assert text.count("Restore the pinned") == 1 and text.count("\n    skipped: ") == 2
    assert text.count("    skipped: renamed" + NEUTRAL) == 2


def test_composer_2_is_not_flagged(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster(rid="composer-2"))
    assert prompt(repo, "executor", model="composer-2") == 0
    assert "guidance bypass" not in capfd.readouterr().err


# ---- chores, resume, local roster ----

@pytest.mark.parametrize("review", [False, True])
def test_chore_executor_and_reviewer_are_refused_before_preflight_and_harness(tmp_path: Path, capfd,
                                                                               review: bool) -> None:
    repo = guidance_repo(tmp_path, roster())
    start = ["chore", "start", "fix-env", "--task", "Repair the env", "--zone", "src", "--model", "composer-2.5",
             "--harness", "generic", *(["--review"] if review else []), "--repo-root", str(repo)]
    assert main_exit(chore_cli.main, *start) == 0
    capfd.readouterr()
    if review:
        code = run_review_cli("review", "delegate", "fix-env", "--model", "composer-2.5", "--repo-root", str(repo))
    else:
        code = run_worker_cli("worker", "delegate", "fix-env", "--repo-root", str(repo))
    assert code == 1 and EXCLUDED in capfd.readouterr().err
    assert launched(tmp_path) == (False, False)


@pytest.mark.slow
def test_worker_and_review_resume_are_refused(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster(signed=False, opt_in=True, harness="claude-code"))   # generic cannot resume
    assert worker_delegate(repo, "--json") == 0
    wid = json.loads(capfd.readouterr().out)["worker_id"]
    wait_for_worker(repo, wid)
    roster_file = repo / "roadmap" / "orchestration.yaml"
    roster_file.write_text(roster_file.read_text().replace("signed_reviews: false", "signed_reviews: true")
                           .replace("allow_guidance_bypass_model: true", "allow_guidance_bypass_model: false"))
    on_dev(repo, "signed reviews on")
    (tmp_path / "PREFLIGHT-RAN").unlink()
    (tmp_path / "HARNESS-RAN").unlink()
    capfd.readouterr()
    assert run_worker_cli("worker", "resume", wid, "--repo-root", str(repo)) == 1
    assert EXCLUDED in capfd.readouterr().err
    assert review_delegate(repo, "--resume") == 1
    assert EXCLUDED in capfd.readouterr().err
    assert launched(tmp_path) == (False, False)


def test_local_roster_add_may_not_opt_in(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster())
    (repo / "roadmap" / "orchestration.local.yaml").write_text(
        "roster_add:\n  - {id: composer-2.5-fast, family: cursor, roles: [executor], "
        "allow_guidance_bypass_model: true}\n")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "composer-2.5-fast",
                          "--repo-root", str(repo)) == 1
    assert "sets allow_guidance_bypass_model, which counts only on the committed roster" in capfd.readouterr().err
    assert launched(tmp_path) == (False, False)


# ---- the gate and handoff status ----

def make_key(tmp_path: Path, name: str) -> tuple[Path, str]:
    key = tmp_path / f"{name}_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    return key, Path(f"{key}.pub").read_text().strip()


def sign_approval(repo: Path, key: Path, model: str = "composer-2.5") -> None:
    """A valid approval at HEAD, signed with the roster entry's key."""
    notes = repo.parent / "notes.md"
    notes.write_text(review_text(git(repo, "rev-parse", "HEAD"), model=model))
    assert run_review_cli("review", "record", "M1.1", "--model", model, "--verdict", "approve",
                          "--file", str(notes), "--sign-key", str(key), "--repo-root", str(repo)) in (0, None)


def status(repo: Path, capfd) -> dict:
    capfd.readouterr()
    run_review_cli("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    return json.loads(capfd.readouterr().out)["nodes"][0]


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen not available")
@pytest.mark.parametrize("opt_in", [False, True])
@pytest.mark.parametrize("signed", [True, False])
def test_gate_counts_signed_approval_under_evidence_policy(tmp_path: Path, capfd, opt_in: bool, signed: bool) -> None:
    key, pub = make_key(tmp_path, "composer")
    repo = guidance_repo(tmp_path, roster(key=pub, opt_in=opt_in, signed=signed))
    sign_approval(repo, key)
    node = status(repo, capfd)
    counted = [r["model"] for r in node["reviews"]]
    eligible = not signed or opt_in
    assert (counted, node["policy_met"]) == ((["composer-2.5"], True) if eligible else ([], False))
    assert (EXCLUDED in json.dumps(node["problems"])) is not eligible


def test_handoff_status_row_and_next_step_never_offer_the_excluded_id(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster().replace("signed_reviews: true", "signed_reviews: true, max_fix_rounds: 1"))
    node = status(repo, capfd)
    row = next(r for r in node["reviewer_eligibility"] if r["model"] == "composer-2.5")
    assert not row["eligible"] and EXCLUDED in row["reason"] and OPT_IN_HINT in row["reason"]
    assert "composer-2.5" not in json.dumps(node.get("fix_round_budget") or {})


# ---- models show and malformed shapes ----

@pytest.mark.repo
def test_models_show_prints_the_record(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster(), profile=(BUNDLED / "composer-2.5.md").read_text())
    capfd.readouterr()
    assert main_exit(models_cli.main, "models", "show", "composer-2.5", "--repo-root", str(repo)) == 0
    out = capfd.readouterr().out
    assert "- guidance bypass observed: 2026-11-06, cursor: specy-road's §9 context-regression replay" in out
    assert main_exit(models_cli.main, "models", "show", "composer-2.5", "--json", "--repo-root", str(repo)) == 0
    record = json.loads(capfd.readouterr().out)["front_matter"]["guidance_bypass_observed"]
    assert record["harness"] == "cursor" and str(record["date"]) == "2026-11-06" and "CR1" in record["evidence"]


@pytest.mark.parametrize("value", [
    "null", "[]", "{date: 2026-11-06, harness: cursor}",
    "{date: 2026-11-06, harness: cursor, evidence: x, extra: y}", "{date: '2026-02-30', harness: cursor, evidence: x}",
    "{date: 2026-11-06, harness: vscode, evidence: x}", "{date: 2026-11-06, harness: cursor, evidence: '  '}",
    "{date: 2026-11-06, harness: cursor, evidence: 3}",
])
@pytest.mark.repo
def test_a_malformed_record_makes_the_profile_invalid(tmp_path: Path, capfd, value: str) -> None:
    text = unflagged((BUNDLED / "composer-2.5.md").read_text()).replace("composer-2.5", "project-model")
    repo = guidance_repo(tmp_path, roster(rid="project-model", signed=False, opt_in=True),
                         profile=text.replace("role_fit:", f"guidance_bypass_observed: {value}\nrole_fit:", 1))
    capfd.readouterr()
    assert prompt(repo, "executor", model="project-model") == 1
    err = capfd.readouterr().err
    assert "profile for 'project-model'" in err and "`guidance_bypass_observed`" in err and "Traceback" not in err



def test_a_non_boolean_opt_in_is_a_schema_error(tmp_path: Path, capfd) -> None:
    repo = guidance_repo(tmp_path, roster().replace("public_key:", "allow_guidance_bypass_model: 'yes'\n    public_key:", 1))
    capfd.readouterr()
    assert prompt(repo, "executor") == 1
    assert "allow_guidance_bypass_model" in capfd.readouterr().err


# ---- M22.24: human entries that launch a model, profile access.cli, quoted paths, unreadable model flags ----

PERSON = "  - id: person\n    family: human\n    roles: [executor]\n    preflight: 'touch ../PREFLIGHT-RAN'\n"


@pytest.mark.parametrize("via", ["worker delegate", "prompt"])
@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("launch", [
    "    harness: cursor\n    harness_model: composer-2.5\n",
    f"    profile: {COMPOSER}\n",
    "    channels: {cli: '{harness} --model composer-2.5'}\n",
])
@pytest.mark.repo
def test_a_human_entry_that_launches_a_model_is_judged_like_one(tmp_path: Path, capfd, via: str, local: bool,
                                                                launch: str) -> None:
    """``family: human`` is exempt only as a person: any launch key makes it a model entry (a local one included)."""
    entry = PERSON + launch
    base = roster()
    repo = guidance_repo(tmp_path, base if local else base.replace("policy:", entry + "policy:"),
                         profile=(BUNDLED / "composer-2.5.md").read_text())
    if local:
        harness = f"{sys.executable} {tmp_path / 'harness.py'} {tmp_path / 'HARNESS-RAN'} {{prompt}}"
        (repo / "roadmap" / "orchestration.local.yaml").write_text(
            "allow_local_cli: true\nroster_add:\n" + entry.replace("{harness}", harness))
    capfd.readouterr()
    code = worker_delegate(repo, "--model", "person") if via == "worker delegate" else \
        prompt(repo, "executor", model="person")
    err = capfd.readouterr().err
    assert code == 1 and "person (model composer-2.5) " + EXCLUDED in err
    assert launched(tmp_path) == (False, False)


SAFE = "model-profiles/custom/safe.md"


def safe_profile(cli: str) -> str:
    """An unflagged profile ``api_id: safe`` whose ``access.cli`` is ``cli``."""
    text = unflagged((BUNDLED / "composer-2.5.md").read_text()).replace("composer-2.5", "safe")
    return text.replace('  cli: agent -p --force "<prompt>"\n', f"  cli: {cli}\n")


@pytest.mark.parametrize("drift", [False, True])
@pytest.mark.parametrize("via", ["worker delegate", "prompt"])
@pytest.mark.repo
def test_a_profile_access_cli_model_is_matched(tmp_path: Path, capfd, via: str, drift: bool) -> None:
    """A generic executor with no ``channels.cli`` runs its profile's ``access.cli``; the committed copy counts even
    when the working tree's copy sets ``access.cli: none``."""
    orchestration = roster(rid="safe-exec", cli=None, extra=f"\n    profile: {SAFE}")
    repo = guidance_repo(tmp_path, orchestration)
    (repo / SAFE).parent.mkdir(parents=True)
    (repo / SAFE).write_text(safe_profile("agent -p --model composer-2.5 {prompt}"))
    on_dev(repo, "safe profile")
    if drift:
        (repo / SAFE).write_text(safe_profile("none"))
    capfd.readouterr()
    code = run_worker_cli("worker", "delegate", "M1.1", "--model", "safe-exec", "--repo-root", str(repo)) \
        if via == "worker delegate" else prompt(repo, "executor", "--run", "--channel", "cli", model="safe-exec")
    err = capfd.readouterr().err
    assert code == 1 and "safe-exec (model composer-2.5) " + EXCLUDED in err
    assert launched(tmp_path) == (False, False)


@pytest.mark.slow
@pytest.mark.repo
def test_a_flag_on_a_profile_at_a_quoted_path_is_found(tmp_path: Path, capfd, monkeypatch) -> None:
    """``core.quotePath`` (git's default, forced here over a developer's own config) quotes ``café.md`` in a plain
    listing; the flag of that explicitly routed, project-only profile must still be read."""
    for k, v in {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.quotePath", "GIT_CONFIG_VALUE_0": "true"}.items():
        monkeypatch.setenv(k, v)
    rel = "model-profiles/custom/café.md"
    alias = f"  - {{id: my-model-fast, family: cursor, roles: [reviewer], public_key: '{DUMMY_KEY}'}}\n"
    repo = guidance_repo(tmp_path, roster(rid="my-model", extra=f"\n    profile: {rel}").replace(
        "policy:", alias + "policy:"))
    (repo / rel).parent.mkdir(parents=True)
    (repo / rel).write_text((BUNDLED / "composer-2.5.md").read_text().replace("composer-2.5", "my-model"))
    on_dev(repo, "a profile at a quoted path")
    capfd.readouterr()
    assert prompt(repo, "executor", model="my-model") == 1
    assert "my-model (model my-model) is excluded" in capfd.readouterr().err
    # The second entry resolves the same profile through its alias.
    row = next(r for r in status(repo, capfd)["reviewer_eligibility"] if r["model"] == "my-model-fast")
    assert not row["eligible"] and "my-model-fast (model my-model" in row["reason"] and EXCLUDED in row["reason"]


UNREADABLE = "passes a model flag specy-road cannot read"


@pytest.mark.parametrize("cli, resume, field", [
    ('{harness} --model "$(printf composer-2.5)"', None, "channels.cli"),
    ("cd . && {harness} --model composer-2.5", None, "channels.cli"),
    ('{harness} --model "$M"', None, "channels.cli"),
    ("{harness} -mcomposer-2.5", None, "channels.cli"),
    ("{harness} --model safe -m composer-2.5", None, "channels.cli"),
    ('{harness} --model "composer-2.5', None, "channels.cli"),   # an unbalanced quote
    ("{harness}", '{harness} {session} --model "$(printf composer-2.5)"', "channels.cli_resume"),
])
def test_an_unreadable_model_flag_is_refused(tmp_path: Path, capfd, cli: str, resume: str | None,
                                            field: str) -> None:
    repo = guidance_repo(tmp_path, roster(rid="my-agent", cli=cli, resume=resume))
    capfd.readouterr()
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "my-agent", "--repo-root", str(repo)) == 1
    err = capfd.readouterr().err
    assert f"my-agent (model unreadable in {field}) is excluded" in err and f"its {field} {UNREADABLE}" in err
    assert launched(tmp_path) == (False, False)
    text = plan_text(planning_repo(tmp_path / "text", roster(rid="my-agent", cli=cli, resume=resume), leaves=2),
                     capfd)
    assert text.count(f"its {field} {UNREADABLE}") == 1 and text.count("\n    skipped: ") == 2
    assert text.count("    skipped: my-agent" + NEUTRAL) == 2


@pytest.mark.slow
def test_an_unreadable_local_command_is_refused_and_a_committed_opt_in_admits_it(tmp_path: Path, capfd,
                                                                                  monkeypatch) -> None:
    """The review's case: a local ``roster_add`` entry with ``allow_local_cli`` and a substituted model."""
    cli = f'{sys.executable} {tmp_path / "harness.py"} {tmp_path / "HARNESS-RAN"} {{prompt}} --model "$(printf x)"'
    repo = guidance_repo(tmp_path, roster())
    (repo / "roadmap" / "orchestration.local.yaml").write_text(
        f"allow_local_cli: true\nroster_add:\n  - id: local-x\n    family: cursor\n    roles: [executor]\n"
        f"    channels: {{cli: '{cli}'}}\n")
    capfd.readouterr()
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "local-x", "--repo-root", str(repo)) == 1
    assert "local-x (model unreadable in channels.cli) is excluded" in capfd.readouterr().err
    assert launched(tmp_path) == (False, False)
    opted = guidance_repo(tmp_path / "opt", roster(rid="my-agent", opt_in=True,
                                                   cli='{harness} --model "$(printf composer-2.5)"'))
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "my-agent", "--json",
                          "--repo-root", str(opted)) == 0
    out, err = capfd.readouterr()
    wait_for_worker(opted, json.loads(out)["worker_id"])
    assert err.count(f"warning: my-agent (model unreadable in channels.cli) opted in at its own risk: "
                     f"its channels.cli {UNREADABLE}") == 1
    assert launched(tmp_path / "opt") == (True, True)
    v, d = checks(opted, capfd, monkeypatch)
    line = "warning: my-agent (model unreadable in channels.cli) opted in at its own risk"
    assert v.count(line) == 1 and d.count(line) == 1


@pytest.mark.slow
@pytest.mark.repo
def test_no_shipped_profile_is_refused_but_the_flagged_one(tmp_path: Path, capfd, monkeypatch) -> None:
    """One generic executor per bundled profile, each running its own ``access.cli``: only composer-2.5 is excluded."""
    root = BUNDLED.parent
    rels = sorted(p.relative_to(root.parent).as_posix() for p in root.rglob("*.md") if p.name != "README.md")
    entries = "".join(f"  - {{id: e{i}, family: f{i}, roles: [executor], profile: {rel}}}\n"
                      for i, rel in enumerate(rels))
    repo = guidance_repo(tmp_path, roster().replace("policy:", entries + "policy:"))
    shutil.copytree(root, repo / "model-profiles")
    on_dev(repo, "every shipped profile")
    v, _d = checks(repo, capfd, monkeypatch)
    excluded = [ln for ln in v.splitlines() if "is excluded" in ln]
    flagged = f"e{rels.index(COMPOSER)} (model composer-2.5)"
    assert len(excluded) == 2 and any(flagged in ln for ln in excluded), excluded   # plus roster()'s own entry
    assert "unreadable" not in v
