"""Guards that apply to the whole test suite.

Kept deliberately small: anything here is invisible at the call site, so it
should only ever prevent a test from damaging the checkout.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.fixture_guard import (
    exit_if_ignored_fixtures_present,
    fail_if_fixtures_status_changed,
    record_session_start,
)
from tests.helpers import REPO
from tests.support import cli_smoke_lane
from tests.support.fixtures import (  # noqa: F401 — registered for every test
    repo,
    api_client,
    dogfood_copy,
    git_remote_repo,
    git_template,
)


def pytest_sessionstart(session: pytest.Session) -> None:
    record_session_start(session, REPO)
    exit_if_ignored_fixtures_present(REPO)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    fail_if_fixtures_status_changed(session, REPO)


@pytest.fixture(autouse=True)
def environment_restored_after_each_test() -> Iterator[None]:
    """What a test leaves in ``os.environ`` never reaches the next test in the same process.

    Code under test writes the environment directly, not through ``monkeypatch`` (worker_runner's
    ``main`` replaces ``PYTHONPATH``, the GUI settings loader sets provider keys, a grind session
    marks itself). Left alone, each change reaches every later test the worker runs and every
    child process those tests start, so what a test sees depends on what ran before it.
    """
    saved = dict(os.environ)
    yield
    if os.environ != saved:
        os.environ.clear()
        os.environ.update(saved)


@pytest.fixture(autouse=True)
def repo_root_env_never_leaks_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's own ``SPECY_ROAD_REPO_ROOT`` must not steer the suite.

    The CLI honours that variable now, and ``tests.helpers.script_subprocess_env``
    copies ``os.environ`` wholesale into every subprocess test — so anyone who
    exports it in their shell would silently point the whole suite at one repo.
    Tests that want it set it themselves with ``monkeypatch.setenv``.
    """
    monkeypatch.delenv("SPECY_ROAD_REPO_ROOT", raising=False)
    # Set by worker_runner for the harness it launches; a suite run inside a worker would
    # otherwise see itself as a live worker in every guard and presence test.
    monkeypatch.delenv("SPECY_ROAD_WORKER_ID", raising=False)
    # Set for every child specy-road launches for a role; a person-only command refuses under it.
    monkeypatch.delenv("SPECY_ROAD_ORCHESTRATION_ROLE", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "real_review_caller: run `review record`'s caller check (M21.31) for real")
    config.addinivalue_line("markers", "slow: this test took over 1 second at M16.6.4")
    config.addinivalue_line("markers", "repo: checks this repository rather than a temporary one")
    cli_smoke_lane.install()
    config.pluginmanager.register(cli_smoke_lane, "cli_smoke_lane")


@pytest.fixture(autouse=True)
def review_record_caller_matches(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every in-process ``review record`` runs as a matching identified caller, whatever harness runs the suite.

    The caller check (:mod:`specy_road.review_caller`) reads the harness's environment markers, which differ
    between a developer's harness and CI, so they are cleared: a subprocess filing sees no harness, as in CI. Tests
    marked ``real_review_caller`` exercise the check.
    """
    from specy_road import review_caller
    for _harness, var, _value in review_caller.HARNESS_MARKERS:
        monkeypatch.delenv(var, raising=False)
    if not request.node.get_closest_marker("real_review_caller"):
        monkeypatch.setattr(review_caller, "refusal", lambda repo_root, ns: None)


@pytest.fixture(autouse=True)
def gui_settings_never_touch_the_real_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Never read or write the developer's own ``~/.specy-road/gui-settings.json``.

    ``SETTINGS_PATH`` is resolved from ``Path.home()`` at import, so any test
    that saves settings without redirecting it first lands in the real file.
    Most already redirect; the ones that did not had appended a project entry
    per run, each carrying a copy of the developer's git token, until the file
    was thousands of dead entries and megabytes long. It is a credential store,
    so the default has to be the safe one.
    """
    import specy_road.roadmap_gui_settings as settings

    home = tmp_path_factory.mktemp("gui-settings-home")
    monkeypatch.setattr(settings, "SETTINGS_DIR", home)
    monkeypatch.setattr(settings, "SETTINGS_PATH", home / "gui-settings.json")


@pytest.fixture(autouse=True)
def history_cache_stays_out_of_the_source_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never write the derived history cache inside this checkout.

    ``render_brief`` builds the history index for whatever repo root it is
    given, and several tests pass the dogfood fixture *in place*. Left alone
    that writes ``tests/fixtures/specy_road_dogfood/.specyrd/cache/``, which
    then gets copied into every ``shutil.copytree`` fixture — seeding tmp repos
    with a foreign cache and making test outcomes depend on what ran before.

    Tests that exercise caching use ``tmp_path`` repos, which are outside the
    checkout and so still hit the real writer.
    """
    import specy_road.history_index as history_index

    real_save = history_index.save_cache

    def guarded(root: Path, doc: dict) -> bool:
        try:
            Path(root).resolve().relative_to(REPO)
        except ValueError:
            return real_save(root, doc)
        return False  # inside the checkout: behave like an unwritable cache

    monkeypatch.setattr(history_index, "save_cache", guarded)


@pytest.fixture(autouse=True)
def codex_homes_stay_in_tmp(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """A default Codex launch creates the profile's ``CODEX_HOME`` (and links the user's ``auth.json``):
    never under the developer's own ``~/.specy-road``."""
    import specy_road.orchestration.workers.worker_adapter_codex as codex

    homes = tmp_path_factory.mktemp("codex-homes")
    monkeypatch.setattr(codex, "codex_homes", lambda: homes)


@pytest.fixture(autouse=True)
def harness_binaries_are_not_looked_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A default launch resolves its harness binary (harness_binary): on a machine without the harness that is a
    refusal, and on one with it an absolute path. Every test gets the bare program name (or the entry's
    ``harness_bin``), which the fake-binary tests put on PATH; test_harness_launch.py calls the real resolver."""
    import specy_road.orchestration.harness.harness_binary as hb

    monkeypatch.setattr(hb, "resolve", lambda harness, harness_bin=None: harness_bin or hb.PROGRAMS[harness])


@pytest.fixture(autouse=True)
def cursor_chats_are_never_created(monkeypatch: pytest.MonkeyPatch) -> None:
    """A default Cursor launch runs ``agent create-chat`` first: on a machine with Cursor's CLI that would create a
    real chat per test. Every test gets a fixed id instead; the fake-binary test calls the real function."""
    import specy_road.orchestration.workers.worker_adapters as cursor

    monkeypatch.setattr(cursor, "create_chat", lambda worktree, program="agent": "chat-under-test")
