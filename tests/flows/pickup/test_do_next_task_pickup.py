"""Tests for do-next-available-task pickup (registry commit, push, CI-skip message)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import yaml
import pytest

from specy_road import cli
from specy_road.bundled_scripts import do_next_task as dnt


from specy_road.registration_pickup_commit import (
    REGISTRATION_COMMIT_CI_SKIP_SUFFIX,
    registration_commit_message,
)
from specy_road.review_files import reviews_dir
from specy_road.review_policy_pin import pinned_message, policy_digest
from specy_road.bundled_scripts.do_next_task_register import register_claim
from specy_road.orchestration.records.decisions import committed_decisions
from tests.support.extracted.baseline_gate_cli import branches, claimed_on
from tests.support.pickup import FEATURE, make_pickup_project, run_pickup, run_specy_road
from tests.support.review import commit_file, git, review_text
from tests.support.same.git_init_39224a6ae177 import git_init


def _git_log(root: Path) -> str:
    return subprocess.run(["git", "log", "--format=%H %s"], cwd=root, check=True, capture_output=True,
                          text=True).stdout


def _pickup_test_node() -> dict:
    return {
        "id": "M9.1",
        "node_key": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "type": "milestone",
        "title": "T",
        "codename": "pickup-git",
        "execution_milestone": "Agentic-led",
        "status": "Not Started",
        "dependencies": [],
        "touch_zones": ["src/"],
    }


def test_pickup_git_order_after_sync(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """brief → register commit on integration → checkout -b feature (push mocked out)."""
    git_init(tmp_path)
    calls: list[list[str]] = []

    def fake_git(_root, *args: str) -> None:
        calls.append(list(args))

    (tmp_path / "roadmap").mkdir(parents=True)
    (tmp_path / "roadmap" / "registry.yaml").write_text(
        "version: 1\nentries: []\n",
        encoding="utf-8",
    )

    node = _pickup_test_node()
    monkeypatch.setattr(dnt, "load_roadmap", lambda _p: {"nodes": [node]})
    monkeypatch.setattr(dnt, "load_branch_enrichment", lambda _r: {})
    monkeypatch.setattr(dnt, "sync_integration_branch", lambda *_a, **_k: None)
    monkeypatch.setattr(dnt, "assert_current_branch_equals", lambda _root, _b: None)
    monkeypatch.setattr(dnt, "push_integration_branch", lambda _root, _r, _b: None)
    monkeypatch.setattr(dnt, "git_run", fake_git)
    monkeypatch.setattr(dnt, "prompt_on_complete", lambda _root, _cli: "pr")
    monkeypatch.setattr(dnt, "merge_request_requires_manual_approval", lambda _r: False)
    monkeypatch.setattr(
        dnt,
        "integration_defaults",
        lambda _root, _args: ("main", "origin"),
    )
    monkeypatch.setattr(dnt, "write_brief", lambda *_a: tmp_path / "work" / "brief-M9.1.md")
    monkeypatch.setattr(
        dnt,
        "write_agent_prompt",
        lambda n, nodes, bp, **kw: tmp_path / "work" / "prompt-M9.1.md",
    )

    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / "brief-M9.1.md").write_text("x", encoding="utf-8")

    dnt.main(
        [
            "--repo-root",
            str(tmp_path),
        ],
    )

    assert calls[0][0] == "add"
    assert calls[0][1].replace("\\", "/").endswith("roadmap/registry.yaml")
    assert calls[1][0] == "commit"
    assert "chore(rm-pickup-git): register as in-progress" in calls[1][2]
    assert REGISTRATION_COMMIT_CI_SKIP_SUFFIX in calls[1][2]
    assert calls[2] == ["checkout", "-b", "feature/rm-pickup-git"]


def test_pickup_git_order_pushes_by_default(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Default: add → commit (with CI skip suffix) → push integration → checkout -b feature."""
    git_init(tmp_path)
    calls: list[list[str]] = []

    def fake_git(_root, *args: str) -> None:
        calls.append(list(args))

    (tmp_path / "roadmap").mkdir(parents=True)
    (tmp_path / "roadmap" / "registry.yaml").write_text(
        "version: 1\nentries: []\n",
        encoding="utf-8",
    )

    node = _pickup_test_node()
    monkeypatch.setattr(dnt, "load_roadmap", lambda _p: {"nodes": [node]})
    monkeypatch.setattr(dnt, "load_branch_enrichment", lambda _r: {})
    monkeypatch.setattr(dnt, "sync_integration_branch", lambda *_a, **_k: None)
    monkeypatch.setattr(dnt, "assert_current_branch_equals", lambda _root, _b: None)
    monkeypatch.setattr(dnt, "git_run", fake_git)
    monkeypatch.setattr(dnt, "prompt_on_complete", lambda _root, _cli: "pr")
    monkeypatch.setattr(dnt, "merge_request_requires_manual_approval", lambda _r: False)
    monkeypatch.setattr(
        dnt,
        "integration_defaults",
        lambda _root, _args: ("main", "origin"),
    )
    monkeypatch.setattr(dnt, "write_brief", lambda *_a: tmp_path / "work" / "brief-M9.1.md")
    monkeypatch.setattr(
        dnt,
        "write_agent_prompt",
        lambda n, nodes, bp, **kw: tmp_path / "work" / "prompt-M9.1.md",
    )

    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / "brief-M9.1.md").write_text("x", encoding="utf-8")

    dnt.main(["--repo-root", str(tmp_path)])

    assert calls[0][0] == "add"
    assert calls[1][0] == "commit"
    assert "[skip ci]" in calls[1][2]
    assert calls[2] == ["push", "origin", "main"]
    assert calls[3] == ["checkout", "-b", "feature/rm-pickup-git"]


def test_pickup_registers_leaf_claim_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    git_init(tmp_path)
    calls: list[list[str]] = []

    def fake_git(_root, *args: str) -> None:
        calls.append(list(args))

    (tmp_path / "roadmap").mkdir(parents=True)
    reg_path = tmp_path / "roadmap" / "registry.yaml"
    reg_path.write_text("version: 1\nentries: []\n", encoding="utf-8")

    parent = {
        "id": "M9",
        "node_key": "11111111-aaaa-4aaa-8aaa-111111111111",
        "type": "phase",
        "title": "Parent",
        "codename": "pickup-parent",
        "execution_milestone": "Agentic-led",
        "status": "Not Started",
        "dependencies": [],
        "touch_zones": ["src/"],
    }
    leaf = _pickup_test_node()
    leaf["parent_id"] = "M9"
    monkeypatch.setattr(dnt, "load_roadmap", lambda _p: {"nodes": [parent, leaf]})
    monkeypatch.setattr(dnt, "load_branch_enrichment", lambda _r: {})
    monkeypatch.setattr(dnt, "sync_integration_branch", lambda *_a, **_k: None)
    monkeypatch.setattr(dnt, "assert_current_branch_equals", lambda _root, _b: None)
    monkeypatch.setattr(dnt, "push_integration_branch", lambda _root, _r, _b: None)
    monkeypatch.setattr(dnt, "git_run", fake_git)
    monkeypatch.setattr(dnt, "prompt_on_complete", lambda _root, _cli: "pr")
    monkeypatch.setattr(dnt, "merge_request_requires_manual_approval", lambda _r: False)
    monkeypatch.setattr(
        dnt,
        "integration_defaults",
        lambda _root, _args: ("main", "origin"),
    )
    monkeypatch.setattr(dnt, "write_brief", lambda *_a: tmp_path / "work" / "brief-M9.1.md")
    monkeypatch.setattr(
        dnt,
        "write_agent_prompt",
        lambda n, nodes, bp, **kw: tmp_path / "work" / "prompt-M9.1.md",
    )
    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / "brief-M9.1.md").write_text("x", encoding="utf-8")

    dnt.main(["--repo-root", str(tmp_path)])

    reg_doc = yaml.safe_load(reg_path.read_text(encoding="utf-8"))
    assert reg_doc["entries"][0]["node_id"] == "M9.1"
    assert reg_doc["entries"][0]["codename"] == "pickup-git"
    assert calls[2] == ["checkout", "-b", "feature/rm-pickup-git"]


def test_pickup_rejects_non_leaf_when_available_returns_parent(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Non-leaf from _available triggers assert_leaf_target before git."""
    git_init(tmp_path)

    def fake_git(*_args: str) -> None:  # pragma: no cover
        pytest.fail(
            "git should not run when pickup rejects non-leaf target",
        )

    (tmp_path / "roadmap").mkdir(parents=True)
    (tmp_path / "roadmap" / "registry.yaml").write_text(
        "version: 1\nentries: []\n",
        encoding="utf-8",
    )

    parent = {
        "id": "M9",
        "node_key": "11111111-aaaa-4aaa-8aaa-111111111111",
        "type": "phase",
        "title": "Parent",
        "codename": "pickup-parent",
        "execution_milestone": "Agentic-led",
        "status": "Not Started",
        "dependencies": [],
        "touch_zones": ["src/"],
    }
    leaf = _pickup_test_node()
    leaf["parent_id"] = "M9"

    def misconfigured_available(_nodes, _reg, _enrich=None, **_kwargs):
        return [parent]

    monkeypatch.setattr(
        dnt,
        "load_roadmap",
        lambda _p: {"nodes": [parent, leaf]},
    )
    monkeypatch.setattr(dnt, "available_nodes", misconfigured_available)
    monkeypatch.setattr(dnt, "load_branch_enrichment", lambda _r: {})
    monkeypatch.setattr(dnt, "sync_integration_branch", lambda *_a, **_k: None)
    monkeypatch.setattr(dnt, "assert_current_branch_equals", lambda _root, _b: None)
    monkeypatch.setattr(dnt, "git_run", fake_git)
    monkeypatch.setattr(dnt, "prompt_on_complete", lambda _root, _cli: "pr")
    monkeypatch.setattr(
        dnt,
        "merge_request_requires_manual_approval",
        lambda _r: False,
    )
    monkeypatch.setattr(
        dnt,
        "integration_defaults",
        lambda _root, _args: ("main", "origin"),
    )

    with pytest.raises(SystemExit) as excinfo:
        dnt.main(
            [
                "--repo-root",
                str(tmp_path),
            ],
        )

    assert excinfo.value.code == 1
    err = capsys.readouterr().err.lower()
    assert "not a leaf" in err
    assert "only claim leaves" in err


def test_registration_commit_message_ci_skip_toggle() -> None:
    assert "[skip ci]" in registration_commit_message("foo", include_ci_skip=True)
    assert "[skip ci]" not in registration_commit_message("foo", include_ci_skip=False)
    assert registration_commit_message("foo", include_ci_skip=False) == (
        "chore(rm-foo): register as in-progress"
    )


@pytest.mark.parametrize("orchestration", [None, "version: 1\nroster: []\n", "roster: [\n"],
                         ids=["no commit to pin", "pinned", "policy does not parse"])
def test_pickup_commit_without_ci_skip_tokens(monkeypatch: pytest.MonkeyPatch, tmp_path, orchestration) -> None:
    """The subject is unchanged; a committed policy adds the pin trailer (M21.30), and one that does not parse
    refuses the claim before any registry write. With a committed policy git runs for real, and the claim is read
    back from git."""
    git_init(tmp_path)
    if orchestration is not None:
        (tmp_path / "roadmap").mkdir(parents=True)
        (tmp_path / "roadmap" / "orchestration.yaml").write_text(orchestration, encoding="utf-8")
        for key, value in (("user.name", "T"), ("user.email", "t@e")):
            subprocess.run(["git", "config", key, value], cwd=tmp_path, check=True)
        subprocess.run(["git", "add", "roadmap"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-qm", "policy"], cwd=tmp_path, check=True)
    calls: list[list[str]] = []

    def fake_git(_root, *args: str) -> None:
        calls.append(list(args))

    (tmp_path / "roadmap").mkdir(parents=True, exist_ok=True)
    (tmp_path / "roadmap" / "registry.yaml").write_text(
        "version: 1\nentries: []\n",
        encoding="utf-8",
    )

    node = _pickup_test_node()
    monkeypatch.setattr(dnt, "load_roadmap", lambda _p: {"nodes": [node]})
    monkeypatch.setattr(dnt, "load_branch_enrichment", lambda _r: {})
    monkeypatch.setattr(dnt, "sync_integration_branch", lambda *_a, **_k: None)
    monkeypatch.setattr(dnt, "assert_current_branch_equals", lambda _root, _b: None)
    monkeypatch.setattr(dnt, "push_integration_branch", lambda _root, _r, _b: None)
    if orchestration is None:   # no commit to read back: the message is checked as handed to git
        monkeypatch.setattr(dnt, "git_run", fake_git)
    monkeypatch.setattr(dnt, "prompt_on_complete", lambda _root, _cli: "pr")
    monkeypatch.setattr(dnt, "merge_request_requires_manual_approval", lambda _r: False)
    monkeypatch.setattr(
        dnt,
        "integration_defaults",
        lambda _root, _args: ("main", "origin"),
    )
    monkeypatch.setattr(dnt, "write_brief", lambda *_a: tmp_path / "work" / "brief-M9.1.md")
    monkeypatch.setattr(
        dnt,
        "write_agent_prompt",
        lambda n, nodes, bp, **kw: tmp_path / "work" / "prompt-M9.1.md",
    )

    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / "brief-M9.1.md").write_text("x", encoding="utf-8")

    argv = ["--no-ci-skip-in-message", "--repo-root", str(tmp_path)]
    claimed_at = _git_log(tmp_path).split(" ")[0] if orchestration is not None else None
    if orchestration == "roster: [\n":
        log_before = _git_log(tmp_path)
        with pytest.raises(SystemExit) as e:
            dnt.main(argv)
        assert e.value.code == 1
        assert (tmp_path / "roadmap" / "registry.yaml").read_text() == "version: 1\nentries: []\n"
        assert _git_log(tmp_path) == log_before and "register as in-progress" not in log_before
        return
    dnt.main(argv)

    subject = "chore(rm-pickup-git): register as in-progress"
    if orchestration is None:
        assert calls[1][0] == "commit"
        assert calls[1][2] == subject
    else:
        claim = subprocess.run(["git", "log", "-1", "--format=%B", f"--grep={subject}", "--fixed-strings"],
                               cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
        trailer = f"Review-policy: sha256:{policy_digest(tmp_path, claimed_at)[0]} at {claimed_at}"
        assert claim == f"{subject}\n\n{trailer}"


POLICY_FILE = "roadmap/orchestration.yaml"
REVIEW_RULES = """version: 1
roster:
  - {id: opus, family: anthropic, roles: [reviewer]}
  - {id: sol, family: openai, roles: [reviewer]}
policy: {reviewers_required: 2, max_workers: 6}
"""
ONE_REVIEW = REVIEW_RULES.replace("reviewers_required: 2", "reviewers_required: 1")


def release_project(tmp_path, rules):
    """Publish independent release and main refs with one shared authored leaf."""
    repo = make_pickup_project(tmp_path, "require_implementation_review_before_finish: true\n")
    git(tmp_path / "origin.git", "symbolic-ref", "HEAD", "refs/heads/main")
    commit_file(repo, POLICY_FILE, REVIEW_RULES, "configure trusted reviews")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-qb", "release")
    if rules != REVIEW_RULES:
        commit_file(repo, POLICY_FILE, rules, "configure release reviews")
    git(repo, "push", "-qu", "origin", "release")
    return repo


def reviewed_candidate(repo, models):
    candidate = commit_file(repo, "src/result.py", "result = 1\n", "implement leaf")
    folder = reviews_dir(repo, "M1")
    folder.mkdir(parents=True, exist_ok=True)
    for model in models:
        (folder / f"REVIEW-{model}.md").write_text(
            review_text(candidate, model=model, node_id="M1", acceptance={}))
    (repo / "work/implementation-summary-M1.md").write_text("## Summary\nImplemented leaf.\n")
    return candidate


@pytest.mark.parametrize("mode", ["environment", "base", "local", "unreadable", "malformed"])
def test_alternate_pickup_refuses_before_work_or_registration(tmp_path, monkeypatch, capsys, mode):
    repo = release_project(tmp_path, ONE_REVIEW)
    options = ["--base", "release"] if mode == "base" else []
    if mode != "base":
        monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "release")
    if mode in {"local", "unreadable"}:
        options.append("--local")
    if mode == "unreadable":
        git(repo, "remote", "set-head", "origin", "--delete")
    if mode == "malformed":
        git(repo, "checkout", "-q", "main")
        commit_file(repo, POLICY_FILE, "roster: [", "publish unreadable orchestration")
        git(repo, "push", "-q", "origin", "main")
        git(repo, "checkout", "-q", "release")
    release = git(repo, "rev-parse", "release")
    worktrees = git(repo, "worktree", "list", "--porcelain")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail(prompt))
    result = cli.run(["do-next-available-task", "--repo-root", str(repo), "--under", "M1",
                      "--worktree", "--baseline-cmd", "touch baseline-ran", *options])
    assert result != 0
    out, err = capsys.readouterr()
    if mode == "unreadable":
        assert "git remote set-head origin main" in err
    elif mode == "malformed":
        assert POLICY_FILE in err and "refs/remotes/origin/main" in err and "release" in err
    else:
        assert "operational refs/heads/release" in err and "trusted refs/remotes/origin/main" in err
        assert "policy.reviewers_required 1 -> 2" in err
        assert "align" in err.lower() and "pick up on main" in err.lower()
    assert "Completion workflow" not in out and not (repo / "baseline-ran").exists()
    assert FEATURE not in branches(repo)
    assert git(repo, "worktree", "list", "--porcelain") == worktrees
    for root, ref in [(repo, "release"), (tmp_path / "origin.git", "release")]:
        assert git(root, "rev-parse", ref) == release and not claimed_on(root, ref)
    assert not yaml.safe_load((repo / "roadmap/registry.yaml").read_text())["entries"]


@pytest.mark.parametrize("rules", [REVIEW_RULES,
                                   REVIEW_RULES.replace("max_workers: 6", "max_workers: 4")])
def test_release_claim_lands_only_after_trusted_reviews(tmp_path, monkeypatch, rules):
    repo = release_project(tmp_path, rules)
    main = git(repo, "rev-parse", "main")
    source = git(repo, "rev-parse", "release")
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "release")
    pickup = run_pickup(repo, "--under", "M1")
    assert pickup.returncode == 0, pickup.stderr
    registration = git(repo, "rev-parse", "release")
    assert git(repo, "log", "-1", "--format=%B", registration).endswith(
        f"Review-policy: sha256:{policy_digest(repo, 'main')[0]} at {source}")
    candidate = reviewed_candidate(repo, ["opus"])
    git(repo, "checkout", "-qb", "weaker", main)
    commit_file(repo, POLICY_FILE, ONE_REVIEW, "one review on weaker branch")
    git(repo, "push", "-qu", "origin", "weaker")
    git(repo, "checkout", "-q", FEATURE)
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "weaker")
    held = json.loads(run_specy_road(repo, "review", "status", "M1", "--json").stdout)["nodes"][0]
    assert "1/2" in held["policy"] and not held["policy_met"]
    assert run_specy_road(repo, "mark-implementation-reviewed", "--yes").returncode != 0
    assert run_specy_road(repo, "finish-this-task").returncode != 0
    assert git(repo, "rev-parse", "HEAD") == candidate
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "release")
    (reviews_dir(repo, "M1") / "REVIEW-sol.md").write_text(
        review_text(candidate, model="sol", node_id="M1", acceptance={}))
    status = json.loads(run_specy_road(repo, "review", "status", "M1", "--json").stdout)["nodes"][0]
    assert status["policy_met"] and status["policy_pin"] is None, status["problems"]
    mark = run_specy_road(repo, "mark-implementation-reviewed", "--yes")
    assert mark.returncode == 0, mark.stderr
    finish = run_specy_road(repo, "finish-this-task")
    assert finish.returncode == 0, finish.stderr
    for root in (repo, tmp_path / "origin.git"):
        assert git(root, "rev-parse", "main") == main and not claimed_on(root, "release")
        nodes = json.loads(git(root, "show", "release:roadmap/phases/M1.json"))["nodes"]
        assert nodes[0]["status"] == "Complete"
        assert git(root, "merge-base", candidate, "release") == candidate


def register_historical_claim(repo):
    """Commit the original pickup row and trailer with the registration writer used at pickup."""
    node, = json.loads((repo / "roadmap/phases/M1.json").read_text())["nodes"]
    registry = yaml.safe_load((repo / "roadmap/registry.yaml").read_text())
    message = pinned_message(repo, registration_commit_message("leaf-one", include_ci_skip=True))
    register_claim(repo, node, FEATURE, registry, message,
                   git_runner=lambda *args: git(repo, *args), impl_review_gate=True, owner="T")
    return git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("other_registration", [False, True])
def test_stranded_release_pin_has_recovery_without_acceptance(
    tmp_path, monkeypatch, capsys, other_registration,
):
    repo = release_project(tmp_path, ONE_REVIEW)
    source = git(repo, "rev-parse", "release")
    registration = register_historical_claim(repo)
    git(repo, "push", "-q", "origin", "release")
    commit_file(repo, POLICY_FILE, REVIEW_RULES, "align release after registration")
    git(repo, "push", "-q", "origin", "release")
    if other_registration:
        git(repo, "checkout", "-q", "main")
        assert register_historical_claim(repo) != registration
        git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-qb", FEATURE, registration)
    candidate = reviewed_candidate(repo, ["opus", "sol"])
    authority = git(repo, "rev-parse", "origin/main")
    monkeypatch.delenv("SPECY_ROAD_INTEGRATION_BRANCH", raising=False)
    for override in (None, "main"):
        if override:
            monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", override)
        document = json.loads(run_specy_road(repo, "review", "status", "M1", "--json").stdout)
        node, = document["nodes"]
        assert not node["policy_met"] and node["commit"] == candidate
        assert {row["model"] for row in node["reviews"]} == {"opus", "sol"}
        rendered = run_specy_road(repo, "review", "status", "M1").stdout
        for message in (rendered, node["policy_pin"]):
            assert source in message and registration in message and "on release" in message
            assert "no matching active registration on refs/remotes/origin/main" in message.lower()
            assert "reviewers_required 1 -> 2" in message
            assert "align" in message.lower() and "re-claim" in message.lower()
            assert "accept-policy" not in message
        if not other_registration:
            offer_error, = [line for line in rendered.splitlines() if "no registered claim on" in line]
            assert offer_error.count("M1:") == 1
            assert "no registered claim on refs/remotes/origin/main" in offer_error
            assert "'Review policy pinned at claim'" in offer_error
        assert "accept-policy" not in json.dumps(document.get("groups", []))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "accept")
    args = ["review", "accept-policy", "--repo-root", str(repo)]
    assert cli.run([*args, "M1"]) != 0
    assert cli.run([*args, "--all-open"]) == 0
    assert "nothing to accept" in capsys.readouterr().out
    if not other_registration:
        assert cli.run(["approve-implementation", "M1", "--repo-root", str(repo)]) != 0
        refusal = capsys.readouterr().err
        assert "no registered claim on refs/remotes/origin/main" in refusal and refusal.count("M1:") == 1
    assert git(tmp_path / "origin.git", "rev-parse", "main") == authority
    assert not committed_decisions(repo, "origin/main")["entries"]


@pytest.mark.parametrize("published_rules", [False, True])
def test_unpushed_main_pin_offers_publication_then_acceptance(
    tmp_path, monkeypatch, capsys, published_rules,
):
    repo = release_project(tmp_path, ONE_REVIEW)
    git(repo, "checkout", "-q", "main")
    commit_file(repo, POLICY_FILE, ONE_REVIEW, "configure local rules")
    if published_rules:
        git(repo, "push", "-q", "origin", "main")
    local = run_pickup(repo, "--local")
    assert local.returncode == 0, local.stderr
    reviewed_candidate(repo, ["opus"])
    held = run_specy_road(repo, "review", "status", "M1", "--json")
    node, = json.loads(held.stdout)["nodes"]
    assert node["policy_met"] == published_rules
    problems = "\n".join(node["problems"]).lower()
    assert "git push origin main" in problems
    assert "re-claim" not in problems and "align" not in problems
    git(repo, "checkout", "-q", "main")
    commit_file(repo, POLICY_FILE, REVIEW_RULES, "publish the two-review requirement")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", FEATURE)
    status = run_specy_road(repo, "review", "status", "M1")
    assert "accept-policy M1" in status.stdout
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "accept")
    args = ["review", "accept-policy", "M1", "--repo-root", str(repo)]
    assert cli.run(args) == 0, capsys.readouterr()
    result = run_specy_road(repo, "review", "status", "M1", "--json")
    accepted, = json.loads(result.stdout)["nodes"]
    assert accepted["policy_pin"] is None
    assert not accepted["policy_met"] and "1/2" in accepted["policy"]
