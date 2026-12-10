"""Stale-save refusal, ``--read-only`` and the JSON ``/api`` 404 (M11.51)."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from tests.helpers import DOGFOOD
from tests.support.line_breaks import BREAKS
from tests.support.same.dogfood_copy_46daf68d3795 import dogfood_copy

PLANNING = "vision.md"
SHARED = "shared/README.md"
ROUTES = [("/api/planning/file", PLANNING), ("/api/workspace/file", SHARED)]




def _client(read_only: bool = False) -> TestClient:
    from specy_road.gui_app import create_app

    return TestClient(create_app(read_only=read_only))


def _headers(client: TestClient, base_hash: str | None = None) -> dict[str, str]:
    r = client.get("/api/roadmap")
    assert r.status_code == 200
    h = {"X-PM-Gui-Fingerprint": str(r.json()["fingerprint"])}
    if base_hash is not None:
        h["X-Base-Content-Hash"] = base_hash
    return h


@pytest.mark.parametrize(("route", "rel"), ROUTES)
def test_stale_save_refused_with_current_content(
    dogfood_copy: Path, route: str, rel: str,
) -> None:
    client = _client()
    got = client.get(route, params={"path": rel}).json()
    assert len(got["content_hash"]) == 64
    (dogfood_copy / rel).write_text("edited on disk\n", encoding="utf-8")
    r = client.put(
        route,
        params={"path": rel},
        json={"content": "stale dashboard save\n"},
        headers=_headers(client, got["content_hash"]),
    )
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["current_content"] == "edited on disk\n"
    assert detail["content_hash"] != got["content_hash"]
    assert (dogfood_copy / rel).read_text(encoding="utf-8") == "edited on disk\n"


@pytest.mark.parametrize(("route", "rel"), ROUTES)
def test_fresh_save_accepted_and_returns_new_hash(
    dogfood_copy: Path, route: str, rel: str,
) -> None:
    client = _client()
    got = client.get(route, params={"path": rel}).json()
    new = got["content"] + "\nappended by the dashboard\n"
    r = client.put(
        route,
        params={"path": rel},
        json={"content": new},
        headers=_headers(client, got["content_hash"]),
    )
    assert r.status_code == 200, r.text
    assert (dogfood_copy / rel).read_text(encoding="utf-8") == new
    again = client.get(route, params={"path": rel}).json()
    assert r.json()["content_hash"] == again["content_hash"] != got["content_hash"]


@pytest.mark.parametrize(("route", "rel"), ROUTES)
def test_get_content_and_hash_come_from_one_snapshot(
    dogfood_copy: Path, route: str, rel: str,
) -> None:
    """An editor writing between the GET's reads must not pair old content with the new hash."""
    target = (dogfood_copy / rel).resolve()
    original = target.read_bytes()
    real_read_text, real_read_bytes = Path.read_text, Path.read_bytes
    fired: list[bool] = []

    def edit_after_first_read(self: Path, result: object) -> object:
        if self.resolve() == target and not fired:
            fired.append(True)
            target.write_bytes(b"edited on disk mid-request\n")
        return result

    client = _client()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            Path, "read_text",
            lambda self, *a, **k: edit_after_first_read(self, real_read_text(self, *a, **k)),
        )
        mp.setattr(
            Path, "read_bytes",
            lambda self: edit_after_first_read(self, real_read_bytes(self)),
        )
        got = client.get(route, params={"path": rel}).json()
    assert fired
    assert got["content_hash"] == hashlib.sha256(original).hexdigest()
    assert got["content"] == original.decode("utf-8")
    r = client.put(
        route,
        params={"path": rel},
        json={"content": got["content"] + "dashboard edit\n"},
        headers=_headers(client, got["content_hash"]),
    )
    assert r.status_code == 409, r.text
    assert target.read_bytes() == b"edited on disk mid-request\n"


@pytest.mark.parametrize(("route", "rel"), ROUTES)
def test_put_hash_is_of_its_own_write_not_a_later_edit(
    dogfood_copy: Path, route: str, rel: str,
) -> None:
    """An edit landing between the save's write and its response must not become the base."""
    target = (dogfood_copy / rel).resolve()
    external = b"external edit right after the dashboard save\n"
    real_write_text, real_write_bytes = Path.write_text, Path.write_bytes
    fired: list[bool] = []

    def external_edit_after(self: Path, result: object) -> object:
        if self.resolve() == target and not fired:
            fired.append(True)
            real_write_bytes(target, external)
        return result

    client = _client()
    got = client.get(route, params={"path": rel}).json()
    saved = got["content"] + "dashboard save\n"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            Path, "write_text",
            lambda self, *a, **k: external_edit_after(self, real_write_text(self, *a, **k)),
        )
        mp.setattr(
            Path, "write_bytes",
            lambda self, data: external_edit_after(self, real_write_bytes(self, data)),
        )
        first = client.put(
            route,
            params={"path": rel},
            json={"content": saved},
            headers=_headers(client, got["content_hash"]),
        )
    assert fired
    assert first.status_code == 200, first.text
    written = saved.replace("\n", os.linesep).encode("utf-8")
    assert first.json()["content_hash"] == hashlib.sha256(written).hexdigest()
    autosave = client.put(
        route,
        params={"path": rel},
        json={"content": saved + "next keystroke\n"},
        headers=_headers(client, first.json()["content_hash"]),
    )
    assert autosave.status_code == 409, autosave.text
    assert target.read_bytes() == external


def _fail_after_write(monkeypatch: pytest.MonkeyPatch, route: str) -> None:
    """Make the next save fail once its bytes are on disk, so the route rolls back."""
    if route == "/api/planning/file":
        def refuse(_root: Path) -> None:
            raise ValueError("forced validation failure for test")

        monkeypatch.setattr("specy_road.gui_app_routes_planning.run_validate_raise", refuse)
        return
    from specy_road import gui_app_routes_workspace as workspace

    real = workspace.write_snapshot

    def write_then_fail(p: Path, content: str) -> str:
        real(p, content)
        raise OSError(5, "forced write failure for test")

    monkeypatch.setattr(workspace, "write_snapshot", write_then_fail)


@pytest.mark.parametrize(("route", "rel"), ROUTES)
def test_line_breaks_round_trip_through_get_save_and_rollback(
    dogfood_copy: Path, monkeypatch: pytest.MonkeyPatch, route: str, rel: str,
) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 reach the editor, are saved and are restored as they were."""
    target = dogfood_copy / rel
    original = f"{BREAKS}\n".encode("utf-8")
    target.write_bytes(original)
    client = _client()
    got = client.get(route, params={"path": rel}).json()
    assert got["content"] == original.decode("utf-8")
    _fail_after_write(monkeypatch, route)
    failed = client.put(route, params={"path": rel}, json={"content": got["content"] + "x\r\n"},
                        headers=_headers(client, got["content_hash"]))
    assert failed.status_code == 400, failed.text
    assert target.read_bytes() == original
    monkeypatch.undo()
    monkeypatch.setenv("SPECY_ROAD_REPO_ROOT", str(dogfood_copy))
    saved = client.put(route, params={"path": rel}, json={"content": got["content"] + BREAKS},
                       headers=_headers(client, got["content_hash"]))
    assert saved.status_code == 200, saved.text
    assert target.read_bytes() == (got["content"] + BREAKS).encode("utf-8")


def test_read_only_serves_reads_and_refuses_writes(dogfood_copy: Path) -> None:
    client = _client(read_only=True)
    assert client.get("/api/roadmap").status_code == 200
    before = (dogfood_copy / SHARED).read_text(encoding="utf-8")
    r = client.put(
        "/api/workspace/file",
        params={"path": SHARED},
        json={"content": "nope\n"},
        headers=_headers(client),
    )
    assert r.status_code == 403
    assert "read-only" in r.json()["detail"]
    assert (dogfood_copy / SHARED).read_text(encoding="utf-8") == before


def test_read_only_from_env(
    dogfood_copy: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SPECY_ROAD_GUI_READ_ONLY", "1")
    from specy_road.gui_app import create_app

    client = TestClient(create_app())
    assert client.post("/api/constitution/scaffold", json={}).status_code == 403


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_unknown_api_path_is_json_404(dogfood_copy: Path, method: str) -> None:
    r = _client().request(method, "/api/no-such-route/here")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")
    assert "no-such-route" in r.json()["detail"]
