"""Browser regression for the strength set state machine.

Exercise -> target -> actual -> effort -> Complete Set -> feedback -> rest -> next
must advance exactly once per successful action, move to the next exercise after the
final set of an exercise, persist the cursor, and survive refresh/resume.

Runs the real app (synthetic SQLite database, localhost-trusting principal) and drives
the real player in Chromium. Skipped only when Chromium is not installed.
"""

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from hwa.auth.principal import StaticPrincipalProvider
from hwa.db.engine import DatabaseSettings, create_engine
from hwa.main import create_app
from hwa.runtime import build_installation_equipment_profile
from hwa.services.production_bootstrap import ProductionBootstrapConfig, bootstrap_production

playwright_sync = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "programme_seed" / "home-workout-12m-v1"
SYNTHETIC_SUBJECT = "synthetic-set-progression-user"
AUTOSAVE_SETTLE_MS = 900


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Live:
    def __init__(self, base: str, engine_url: str) -> None:
        self.base = base
        self.engine_url = engine_url

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(
            self.base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            return json.load(response)

    def start_workout(self) -> dict[str, Any]:
        day = self._first_day_id()
        return self.call(
            "POST",
            "/api/v1/workouts/drafts",
            {
                "programme_day_id": day,
                "snapshot": {
                    "phase": "ACTIVE_SET",
                    "current_item_kind": "STRENGTH",
                    "current_sequence": 1,
                    "current_set_number": 1,
                },
                "started_at": "2026-12-14T10:00:00Z",
            },
        )

    def active_snapshot(self) -> dict[str, Any]:
        snapshot: dict[str, Any] = self.call("GET", "/api/v1/workouts/drafts/active")["snapshot"]
        return snapshot

    def _first_day_id(self) -> str:
        import sqlite3

        path = self.engine_url.removeprefix("sqlite:///")
        with sqlite3.connect(path) as connection:
            row = connection.execute(
                "select id from programme_days order by week_number, day_number limit 1"
            ).fetchone()
        return str(row[0])


@pytest.fixture()
def live(tmp_path: Path) -> Iterator[_Live]:
    database_url = f"sqlite:///{tmp_path / 'set-progression.db'}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    engine = create_engine(DatabaseSettings(database_url=database_url))
    with Session(engine) as session:
        bootstrap_production(
            session,
            ProductionBootstrapConfig.from_raw(SYNTHETIC_SUBJECT, "synthetic-other-user"),
            SEED / "programme.json",
            SEED / "week-01.json",
        )
    app = create_app(
        principal_provider=StaticPrincipalProvider(SYNTHETIC_SUBJECT, "Synthetic"),
        engine=engine,
        equipment_profile=build_installation_equipment_profile(),
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("synthetic app did not start")
        time.sleep(0.05)
    try:
        yield _Live(f"http://127.0.0.1:{port}", database_url)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        engine.dispose()


@pytest.fixture()
def page(live: _Live) -> Iterator[Any]:
    with playwright_sync.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright_sync.Error as error:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium is not installed: {str(error).splitlines()[0]}")
        context = browser.new_context(viewport={"width": 390, "height": 844})
        browser_page = context.new_page()
        live.start_workout()
        browser_page.goto(live.base + "/workout")
        browser_page.wait_for_selector("#workout-player")
        try:
            yield browser_page
        finally:
            browser.close()


_STATE_JS = """() => {
  const player = document.getElementById('workout-player');
  const stages = [...document.querySelectorAll('.workout-stage')];
  const index = stages.findIndex((stage) => !stage.hidden);
  const stage = stages[index];
  const sets = [...stage.querySelectorAll('.set-entry')];
  return {
    index,
    title: stage.dataset.stageTitle,
    kind: stage.dataset.kind,
    phase: ['is-set-feedback', 'is-resting', 'is-pain-stop']
      .find((name) => player.classList.contains(name)) || 'active',
    completed: sets.map((set) => set.querySelector('input[name$="-completed"]').checked),
    current: Number(stage.querySelector('.is-current-set')?.dataset.setNumber || 0),
    liveCompleteButtons: sets.filter((set) => {
      const button = set.querySelector('[data-complete-set]');
      return set.classList.contains('is-current-set') && !button.disabled;
    }).length,
    restButton: stage.querySelector('[data-end-rest] span')?.textContent.trim() || null,
  };
}"""


def _state(page: Any) -> dict[str, Any]:
    state: dict[str, Any] = page.evaluate(_STATE_JS)
    return state


def _active(page: Any, selector: str) -> Any:
    return page.locator(f".workout-stage:not([hidden]) {selector}")


def _finish_current_set(page: Any) -> None:
    """Complete Set -> feedback -> Continue -> rest -> end rest, as the user would."""

    _active(page, ".is-current-set [data-complete-set]").click()
    assert _state(page)["phase"] == "is-set-feedback"
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    assert _state(page)["phase"] == "is-resting"
    _active(page, "[data-end-rest]").click()


def _first_strength_stage(page: Any) -> None:
    state = _state(page)
    assert state["kind"] == "STRENGTH"
    assert state["completed"] == [False, False]
    assert state["current"] == 1


def test_next_set_after_rest_advances_exactly_one_set(page: Any) -> None:
    _first_strength_stage(page)
    first_title = _state(page)["title"]

    _finish_current_set(page)

    state = _state(page)
    assert state["title"] == first_title
    assert state["phase"] == "active"
    assert state["completed"] == [True, False]
    assert state["current"] == 2


def test_final_set_rest_moves_to_next_exercise_instead_of_replaying_the_set(page: Any) -> None:
    _first_strength_stage(page)
    first = _state(page)
    _finish_current_set(page)
    _active(page, ".is-current-set [data-complete-set]").click()
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    assert _state(page)["restButton"] != "Start next set"  # final set has no "next set"
    _active(page, "[data-end-rest]").click()

    state = _state(page)
    assert state["index"] == first["index"] + 1
    assert state["title"] != first["title"]
    assert state["phase"] == "active"
    assert state["completed"] == [False, False]
    assert state["current"] == 1


def test_completed_set_cannot_be_completed_again(page: Any) -> None:
    page.set_viewport_size({"width": 1024, "height": 768})  # Previous is hidden on phones
    _first_strength_stage(page)
    first = _state(page)
    _finish_current_set(page)
    _finish_current_set(page)
    assert _state(page)["index"] == first["index"] + 1

    page.locator("#previous-stage").click()  # revisit the finished exercise

    state = _state(page)
    assert state["title"] == first["title"]
    assert state["completed"] == [True, True]
    assert state["liveCompleteButtons"] == 0
    assert _active(page, ".is-current-set [data-complete-set]").is_disabled()


def test_double_click_complete_set_records_one_set_and_one_feedback_step(page: Any) -> None:
    _first_strength_stage(page)

    _active(page, ".is-current-set [data-complete-set]").dispatch_event("click")
    _active(page, ".is-current-set [data-complete-set]").dispatch_event("click")

    state = _state(page)
    assert state["phase"] == "is-set-feedback"
    assert state["completed"] == [True, False]
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    _active(page, "[data-end-rest]").click()
    assert _state(page)["completed"] == [True, False]
    assert _state(page)["current"] == 2


def test_ending_rest_persists_cursor_and_refresh_resumes_next_set(page: Any, live: _Live) -> None:
    _first_strength_stage(page)
    _finish_current_set(page)
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)

    saved = live.active_snapshot()
    assert saved["phase"] == "ACTIVE_SET"
    assert saved["current_set_number"] == 2

    page.reload()
    page.wait_for_selector("#workout-player")
    state = _state(page)
    assert state["phase"] == "active"
    assert state["completed"] == [True, False]
    assert state["current"] == 2


def test_moving_to_next_exercise_persists_cursor_and_survives_refresh(
    page: Any, live: _Live
) -> None:
    _first_strength_stage(page)
    first = _state(page)
    _finish_current_set(page)
    _finish_current_set(page)
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)

    saved = live.active_snapshot()
    assert saved["phase"] == "ACTIVE_SET"
    assert saved["current_set_number"] == 1
    assert saved["current_sequence"] == first["index"] + 1  # sequence 2 follows sequence 1

    page.reload()
    page.wait_for_selector("#workout-player")
    state = _state(page)
    assert state["index"] == first["index"] + 1
    assert state["phase"] == "active"
    assert state["completed"] == [False, False]


def test_full_strength_journey_reaches_completion_exactly_once(page: Any, live: _Live) -> None:
    strength_titles: list[str] = []
    while _state(page)["kind"] == "STRENGTH":
        before = _state(page)
        strength_titles.append(before["title"])
        for _ in before["completed"]:
            _finish_current_set(page)
        after = _state(page)
        assert after["index"] == before["index"] + 1, f"stuck on {before['title']}"
        assert len(strength_titles) <= 12

    assert len(strength_titles) == len(set(strength_titles))
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
    # Finish the remaining (cardio) stages through their own completion controls.
    while True:
        state = _state(page)
        segment = _active(page, ".cardio-completion-toggle")
        if segment.count():
            segment.click()  # the visible "Complete Segment" label drives the hidden input
            page.wait_for_timeout(300)
        if _state(page)["index"] == state["index"]:
            break
    page.locator("#complete-workout").click()
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)
    with pytest.raises(urllib.error.HTTPError) as gone:
        live.call("GET", "/api/v1/workouts/drafts/active")
    assert gone.value.code == 404  # completed exactly once: no active draft remains
