"""Tests for the grind-session plan analysis engine (``session_plan``)."""

from __future__ import annotations

from specy_road.orchestration.grind.session_plan import compute_session_plan, session_plan_to_dict
from specy_road.orchestration.grind.session_plan_render import render_session_plan_text


def _leaf(nid, key, *, status="Not Started", deps=None, codename=None, ntype="task",
          parent=None, sibling_order=None):
    node = {
        "id": nid,
        "node_key": key,
        "type": ntype,
        "title": nid,
        "status": status,
        "codename": codename if codename is not None else f"cn-{nid.lower().replace('.', '-')}",
        "dependencies": list(deps or []),
        "parent_id": parent,
    }
    if sibling_order is not None:
        node["sibling_order"] = sibling_order
    return node


# node_key helpers (valid-ish UUID4 shapes)
K = {
    "M10.3": "10300000-0000-4000-8000-000000000003",
    "M10.4": "10400000-0000-4000-8000-000000000004",
    "M10.5": "10500000-0000-4000-8000-000000000005",
    "M11.1": "11100000-0000-4000-8000-000000000001",
}


def _chain_nodes():
    """M10.3, M10.4 ready; M10.5 deps {10.3,10.4}; M11.1 deps {10.5}."""
    return [
        _leaf("M10.3", K["M10.3"]),
        _leaf("M10.4", K["M10.4"]),
        _leaf("M10.5", K["M10.5"], deps=[K["M10.3"], K["M10.4"]]),
        _leaf("M11.1", K["M11.1"], deps=[K["M10.5"]]),
    ]


def _empty_reg():
    return {"version": 1, "entries": []}


def test_ready_blocked_and_waves_for_dependency_chain():
    nodes = _chain_nodes()
    plan = compute_session_plan(nodes, _empty_reg())

    assert set(plan.ready) == {"M10.3", "M10.4"}
    blocked_by = {b.node_id: b for b in plan.blocked}
    assert set(blocked_by) == {"M10.5", "M11.1"}
    assert blocked_by["M10.5"].waiting_on == ["M10.3", "M10.4"]
    assert blocked_by["M10.5"].reason == "dependency"
    assert blocked_by["M11.1"].waiting_on == ["M10.5"]

    wave_ids = [w.node_ids for w in plan.waves]
    assert wave_ids == [["M10.3", "M10.4"], ["M10.5"], ["M11.1"]]
    # Only wave 0 is dispatchable now; later waves are gated by predecessors.
    assert plan.parallel_batches[0] == ["M10.3", "M10.4"]


def test_completing_upstream_unlocks_downstream():
    nodes = _chain_nodes()
    for n in nodes:
        if n["id"] in ("M10.3", "M10.4", "M10.5"):
            n["status"] = "Complete"
    plan = compute_session_plan(nodes, _empty_reg())
    assert plan.ready == ["M11.1"]
    assert plan.blocked == []
    assert set(plan.closed) == {"M10.3", "M10.4", "M10.5"}
    assert [w.node_ids for w in plan.waves] == [["M11.1"]]


def test_gate_dependency_marks_leaf_gated():
    gate_key = "9a9a0000-0000-4000-8000-000000000000"
    nodes = [
        {
            "id": "G1",
            "node_key": gate_key,
            "type": "gate",
            "title": "Human gate",
            "status": "Not Started",
            "dependencies": [],
            "parent_id": None,
        },
        _leaf("M5.1", "50100000-0000-4000-8000-000000000001", deps=[gate_key]),
        _leaf("M5.2", "50200000-0000-4000-8000-000000000002"),
    ]
    plan = compute_session_plan(nodes, _empty_reg())
    assert set(plan.ready) == {"M5.2"}
    gated = {b.node_id: b for b in plan.blocked if b.reason == "gate"}
    assert "M5.1" in gated
    assert gated["M5.1"].waiting_on == ["G1"]
    assert plan.gated == ["M5.1"]
    assert plan.gates_open == ["G1"]
    # Gated leaf must NOT appear in any numbered wave.
    all_wave_ids = {nid for w in plan.waves for nid in w.node_ids}
    assert "M5.1" not in all_wave_ids
    assert "M5.2" in all_wave_ids


def test_under_lists_every_open_gate_in_the_subtree():
    """``--under P`` lists each not-Complete gate in P, including one nothing depends on.

    A gate outside P is listed only when a leaf inside P still waits on it. JSON, the
    text and the totals all read that same list.
    """
    import json

    keys = {
        "G1": "a1000000-0000-4000-8000-000000000001",
        "G2": "a2000000-0000-4000-8000-000000000002",
        "G3": "a3000000-0000-4000-8000-000000000003",
        "G4": "a4000000-0000-4000-8000-000000000004",
        "G5": "a5000000-0000-4000-8000-000000000005",
        "M5.1": "51000000-0000-4000-8000-000000000001",
        "M5.2": "52000000-0000-4000-8000-000000000002",
        "M5.3": "53000000-0000-4000-8000-000000000003",
    }
    nodes = [
        {"id": "P", "node_key": "aa", "type": "phase", "title": "P",
         "status": "Not Started", "dependencies": [], "parent_id": None, "codename": "p"},
        _leaf("G1", keys["G1"], ntype="gate", parent="P"),
        _leaf("G2", keys["G2"], ntype="gate", parent="P", status="Complete"),
        _leaf("G3", keys["G3"], ntype="gate", parent="P"),
        _leaf("G4", keys["G4"], ntype="gate"),
        _leaf("G5", keys["G5"], ntype="gate"),
        _leaf("M5.1", keys["M5.1"], parent="P", deps=[keys["G4"]]),
        _leaf("M5.2", keys["M5.2"], parent="P"),
        _leaf("M5.3", keys["M5.3"], parent="P", deps=[keys["G3"]]),
    ]

    plan = compute_session_plan(nodes, _empty_reg(), under="P")

    assert plan.gates_open == ["G1", "G3", "G4"]
    assert plan.totals["gates_open"] == 3
    payload = json.loads(json.dumps(session_plan_to_dict(plan)))
    assert payload["gates_open"] == plan.gates_open
    assert payload["totals"]["gates_open"] == 3
    text = render_session_plan_text(plan)
    assert "gates_open=3" in text
    assert "**Gates needing human action:** G1, G3, G4 " in text


def test_claimed_leaf_is_active_not_ready_but_keeps_downstream_blocked():
    nodes = _chain_nodes()
    reg = {
        "version": 1,
        "entries": [
            {"codename": "cn-m10-3", "node_id": "M10.3", "branch": "feature/rm-cn-m10-3"},
        ],
    }
    plan = compute_session_plan(nodes, reg)
    assert "M10.3" not in plan.ready
    assert "M10.3" in plan.active
    assert "M10.4" in plan.ready
    # M10.5 still blocked (M10.3 in flight, not Complete); waves still include it later.
    blocked_ids = {b.node_id for b in plan.blocked}
    assert "M10.5" in blocked_ids
    wave_ids = [w.node_ids for w in plan.waves]
    # M10.3 (active) + M10.4 (ready) share wave 0; M10.5 wave 1; M11.1 wave 2.
    assert wave_ids == [["M10.3", "M10.4"], ["M10.5"], ["M11.1"]]
    # parallel_batches excludes the claimed leaf from the dispatch-now set.
    assert plan.parallel_batches[0] == ["M10.4"]


def test_under_filter_restricts_scope():
    nodes = [
        {"id": "M10", "node_key": "aa", "type": "phase", "title": "M10",
         "status": "Not Started", "dependencies": [], "parent_id": None, "codename": "m10"},
        _leaf("M10.3", K["M10.3"], parent="M10"),
        {"id": "M11", "node_key": "bb", "type": "phase", "title": "M11",
         "status": "Not Started", "dependencies": [], "parent_id": None, "codename": "m11"},
        _leaf("M11.1", K["M11.1"], parent="M11"),
    ]
    plan = compute_session_plan(nodes, _empty_reg(), under="M10")
    assert plan.ready == ["M10.3"]
    assert "M11.1" not in plan.ready
    assert all("M11" not in nid for w in plan.waves for nid in w.node_ids)


def test_missing_codename_leaf_reported_separately():
    nodes = [_leaf("M1.1", "c1c10000-0000-4000-8000-000000000001", codename="")]
    plan = compute_session_plan(nodes, _empty_reg())
    assert plan.ready == []
    assert plan.needs_codename == ["M1.1"]


def test_to_dict_is_json_serializable():
    import json

    plan = compute_session_plan(_chain_nodes(), _empty_reg())
    d = session_plan_to_dict(plan)
    s = json.dumps(d)  # must not raise
    assert json.loads(s)["totals"]["ready"] == 2
    assert d["blocked"][0]["waiting_on"]


def test_parallel_batch_follows_pickup_order_not_id_order():
    """`--plan` said M10.3 first; the loop took M10.4. They must agree."""
    nodes = [
        _leaf("M10", "10000000-0000-4000-8000-000000000010", ntype="phase"),
        _leaf("M10.3", K["M10.3"], parent="M10", sibling_order=2),
        _leaf("M10.4", K["M10.4"], parent="M10", sibling_order=1),
    ]

    plan = compute_session_plan(nodes, _empty_reg())

    assert plan.ready == ["M10.4", "M10.3"]
    # Waves stay id-sorted: they are the human-readable dependency layering.
    assert plan.waves[0].node_ids == ["M10.3", "M10.4"]
    assert plan.parallel_batches[0] == ["M10.4", "M10.3"]


def test_every_batch_is_an_ordered_subsequence_of_ready():
    nodes = _chain_nodes()

    plan = compute_session_plan(nodes, _empty_reg())

    for batch in plan.parallel_batches:
        remaining = iter(plan.ready)
        assert all(nid in remaining for nid in batch)


def test_render_names_the_next_auto_pick():
    """The plan answers "what does the loop take next" without a second command."""
    nodes = [
        _leaf("M10.3", K["M10.3"], parent="M10", sibling_order=2),
        _leaf("M10.4", K["M10.4"], parent="M10", sibling_order=1),
    ]

    text = render_session_plan_text(compute_session_plan(nodes, _empty_reg()))

    assert "**Next auto-pick:** `M10.4`" in text
    assert "do-next-available-task" in text
    assert "reads feature-branch tips locally" in text


def test_render_scopes_the_next_pick_command_to_under():
    nodes = [
        {"id": "M10", "node_key": "aa", "type": "phase", "title": "M10",
         "status": "Not Started", "dependencies": [], "parent_id": None, "codename": "m10"},
        _leaf("M10.3", K["M10.3"], parent="M10"),
    ]

    text = render_session_plan_text(compute_session_plan(nodes, _empty_reg(), under="M10"))

    assert "do-next-available-task --under M10" in text


def test_render_omits_next_pick_when_nothing_is_ready():
    nodes = [_leaf("M10.3", K["M10.3"], status="Complete")]

    text = render_session_plan_text(compute_session_plan(nodes, _empty_reg()))

    assert "Next auto-pick" not in text


# --- --plan --json --fields (A3) ----------------------------------------------


def test_to_dict_fields_keeps_only_those_keys_and_plan_fields_names_them_all():
    from specy_road.orchestration.grind.session_plan_render import PLAN_FIELDS

    plan = compute_session_plan(_chain_nodes(), _empty_reg())
    assert tuple(session_plan_to_dict(plan)) == PLAN_FIELDS
    assert list(session_plan_to_dict(plan, ["totals", "ready"])) == ["totals", "ready"]


def test_fields_flag_parses_and_rejects_unknown_keys(capsys):
    import pytest

    from specy_road.bundled_scripts.grind_session_args import parse_grind_session_args

    ns = parse_grind_session_args(["--plan", "--json", "--fields", "ready, totals"])
    assert ns.fields == ["ready", "totals"]
    with pytest.raises(SystemExit) as e:
        parse_grind_session_args(["--plan", "--json", "--fields", "ready,nope"])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "--fields: unknown key(s) nope; valid keys: under, ready, blocked" in err and "prefer_agentic" in err
    with pytest.raises(SystemExit):
        parse_grind_session_args(["--plan", "--fields", "ready"])
    assert "--fields requires --plan --json" in capsys.readouterr().err


def test_plan_json_fields_prints_only_those_keys(monkeypatch, capsys):
    import json

    from specy_road.orchestration.grind import grind_session as gs

    plan = compute_session_plan(_chain_nodes(), _empty_reg())
    monkeypatch.setattr(gs, "gather_plan", lambda *a, **k: ([], _empty_reg(), plan))
    args = gs.parse_grind_session_args(["--plan", "--json", "--fields", "ready", "--repo-root", "/tmp/x"])
    assert gs.run_session(args) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert set(payload) == {"ready"} and payload["ready"] == ["M10.3", "M10.4"]


def test_apply_help_examples_pass_dry_run(tmp_path):
    """The add-node and edit-node examples in ``apply --help`` rehearse under ``--dry-run``."""
    from specy_road.bundled_scripts.roadmap_crud_argparse import (
        APPLY_ADD_NODE_EXAMPLE,
        APPLY_EDIT_NODE_EXAMPLE,
    )
    from tests.support.cli import run_cli
    from tests.support.crud import crud_fixture_repo

    crud_fixture_repo(tmp_path)
    help_out = run_cli(["apply", "--help"], cwd=tmp_path)
    assert help_out.returncode == 0, help_out.stderr
    flat = " ".join(help_out.stdout.split())
    assert "top-level list (or a changes: list)" in flat
    assert (
        "add-node's long option names (parent_id, sibling_order, and singular "
        "touch_zone and dependency, repeatable) while edit-node set: takes node "
        "field names (touch_zones)"
    ) in flat
    assert f"Add-node example: {APPLY_ADD_NODE_EXAMPLE}." in flat
    assert f"Edit-node example: {APPLY_EDIT_NODE_EXAMPLE}." in flat
    for args in (
        ["add-node", "--repo-root", str(tmp_path), "--id", "M2", "--type", "phase",
         "--title", "Export phase", "--parent-id", "null"],
        ["add-node", "--repo-root", str(tmp_path), "--id", "M2.3", "--type", "task",
         "--title", "Prior work", "--parent-id", "M2"],
    ):
        made = run_cli(args, cwd=tmp_path)
        assert made.returncode == 0, made.stderr
    for example in (APPLY_ADD_NODE_EXAMPLE, APPLY_EDIT_NODE_EXAMPLE):
        changes = tmp_path / "changes.yaml"
        changes.write_text(example + "\n", encoding="utf-8")
        dry = run_cli(
            ["apply", "--repo-root", str(tmp_path), str(changes), "--dry-run"],
            cwd=tmp_path,
        )
        assert dry.returncode == 0, dry.stderr
        assert "nothing was written" in dry.stdout
