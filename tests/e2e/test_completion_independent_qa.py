"""Independent completion-programme QA for PR #102 and GF-0140 workstreams.

This file is written against the merged player (main after PR #102) and does not
reuse the author's assertions. It drives a complete synthetic workout, verifies
canonical evidence exactly once, checks mobile secondary-control visibility on
strength and cardio review states, and exercises the review-capture sanitizer.
"""

import json
import socket
import sqlite3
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
SUBJECT = "synthetic-independent-qa-user"
SETTLE_MS = 900


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Live:
    def __init__(self, base: str, database_path: Path, engine_url: str) -> None:
        self.base = base
        self.database_path = database_path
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

    def first_day_id(self) -> str:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "select id from programme_days order by week_number, day_number limit 1"
            ).fetchone()
        return str(row[0])

    def start_workout(self) -> dict[str, Any]:
        return self.call(
            "POST",
            "/api/v1/workouts/drafts",
            {
                "programme_day_id": self.first_day_id(),
                "snapshot": {
                    "phase": "ACTIVE_SET",
                    "current_item_kind": "STRENGTH",
                    "current_sequence": 1,
                    "current_set_number": 1,
                },
                "started_at": "2026-12-15T10:00:00Z",
            },
        )

    def evidence_counts(self) -> dict[str, int]:
        with sqlite3.connect(self.database_path) as connection:
            events = connection.execute("select count(*) from workout_events").fetchone()[0]
            revisions = connection.execute(
                "select count(*) from workout_revisions"
            ).fetchone()[0]
            effective = connection.execute(
                "select coalesce(max(effective_revision_number), 0) from workout_events"
            ).fetchone()[0]
            active_drafts = connection.execute(
                "select count(*) from workout_drafts where status = 'ACTIVE'"
            ).fetchone()[0]
            idempotency = connection.execute(
                "select count(*) from workout_idempotency_keys"
            ).fetchone()[0]
        return {
            "events": int(events),
            "revisions": int(revisions),
            "effective_revision": int(effective),
            "active_drafts": int(active_drafts),
            "idempotency_keys": int(idempotency),
        }


@pytest.fixture()
def live(tmp_path: Path) -> Iterator[_Live]:
    database_path = tmp_path / "independent-qa.db"
    database_url = f"sqlite:///{database_path}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    engine = create_engine(DatabaseSettings(database_url=database_url))
    with Session(engine) as session:
        bootstrap_production(
            session,
            ProductionBootstrapConfig.from_raw(SUBJECT, "synthetic-other-independent-user"),
            SEED / "programme.json",
            SEED / "week-01.json",
        )
    app = create_app(
        principal_provider=StaticPrincipalProvider(SUBJECT, "Independent QA"),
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
        yield _Live(f"http://127.0.0.1:{port}", database_path, database_url)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        engine.dispose()


@pytest.fixture()
def page() -> Iterator[Any]:
    with playwright_sync.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright_sync.Error as error:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium is not installed: {str(error).splitlines()[0]}")
        context = browser.new_context(viewport={"width": 390, "height": 844})
        browser_page = context.new_page()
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
  };
}"""


def _state(page: Any) -> dict[str, Any]:
    return page.evaluate(_STATE_JS)


def _active(page: Any, selector: str) -> Any:
    return page.locator(f".workout-stage:not([hidden]) {selector}")


def _finish_current_set(page: Any) -> None:
    _active(page, ".is-current-set [data-complete-set]").click()
    assert _state(page)["phase"] == "is-set-feedback"
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    assert _state(page)["phase"] == "is-resting"
    _active(page, "[data-end-rest]").click()


def _visible_box(page: Any, selector: str) -> dict[str, float]:
    return page.evaluate(
        """(selector) => {
          const node = document.querySelector(selector);
          if (!node) return null;
          const style = getComputedStyle(node);
          const rect = node.getBoundingClientRect();
          return {
            display: style.display,
            visibility: style.visibility,
            opacity: Number(style.opacity),
            width: rect.width,
            height: rect.height,
            top: rect.top,
            bottom: rect.bottom,
            left: rect.left,
            right: rect.right,
            viewport_width: document.documentElement.clientWidth,
            viewport_height: document.documentElement.clientHeight,
          };
        }""",
        selector,
    )


def test_full_workout_completion_records_exactly_one_immutable_revision(
    live: _Live, page: Any
) -> None:
    live.start_workout()
    page.goto(live.base + "/workout")
    page.wait_for_selector("#workout-player")

    strength_titles: list[str] = []
    while _state(page)["kind"] == "STRENGTH":
        before = _state(page)
        strength_titles.append(before["title"])
        for _ in before["completed"]:
            _finish_current_set(page)
        after = _state(page)
        assert after["index"] == before["index"] + 1, (
            f"PR #102 regression: player stuck on {before['title']}"
        )
        assert len(strength_titles) <= 12

    assert strength_titles
    assert len(strength_titles) == len(set(strength_titles))

    page.wait_for_timeout(SETTLE_MS)
    while True:
        state = _state(page)
        segment = _active(page, ".cardio-completion-toggle")
        if segment.count():
            segment.click()
            page.wait_for_timeout(300)
        if _state(page)["index"] == state["index"]:
            break

    page.locator("#complete-workout").click()
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)

    counts = live.evidence_counts()
    assert counts["events"] == 1
    assert counts["revisions"] == 1
    assert counts["effective_revision"] == 1
    assert counts["active_drafts"] == 0
    assert counts["idempotency_keys"] == 1

    with pytest.raises(urllib.error.HTTPError) as gone:
        live.call("GET", "/api/v1/workouts/drafts/active")
    assert gone.value.code == 404


_PHONE_VIEWPORTS = (
    {"width": 390, "height": 844},
    {"width": 440, "height": 820},
    {"width": 430, "height": 932},
)


@pytest.mark.parametrize(
    "state",
    [
        "strength-active",
        "bike-finisher",
        "treadmill",
        "interval-hard",
        "interval-recovery",
    ],
)
def test_mobile_secondary_workout_controls_are_visible_and_touch_safe(
    live: _Live, page: Any, state: str
) -> None:
    for viewport in _PHONE_VIEWPORTS:
        page.set_viewport_size(viewport)
        page.goto(f"{live.base}/review-sandbox/{state}")
        page.wait_for_selector("#workout-player")
        label = f"{state}@{viewport['width']}x{viewport['height']}"

        for control in ("#previous-stage", "#pause-workout", "#skip-stage", "#stop-workout"):
            box = _visible_box(page, control)
            assert box is not None, f"{label}: {control} missing"
            assert box["display"] != "none", f"{label}: {control} display none"
            assert box["visibility"] != "hidden", f"{label}: {control} visibility hidden"
            assert box["opacity"] > 0, f"{label}: {control} transparent"
            assert box["width"] >= 44 and box["height"] >= 44, (
                f"{label}: {control} below 44px touch floor: {box}"
            )
            assert box["top"] >= 0 and box["left"] >= 0, f"{label}: {control} clipped at start"
            assert box["bottom"] <= box["viewport_height"] + 1, (
                f"{label}: {control} clipped below viewport"
            )
            assert box["right"] <= box["viewport_width"] + 1, (
                f"{label}: {control} clipped horizontally"
            )

        if state == "strength-active":
            complete = _visible_box(
                page, ".workout-stage:not([hidden]) .is-current-set .complete-set-button"
            )
            assert complete is not None
            assert complete["display"] != "none"
            assert complete["bottom"] <= complete["viewport_height"] + 1
            assert complete["height"] > 48, "Complete Set must remain the dominant CTA"

        overflow = page.evaluate(
            "() => document.documentElement.scrollHeight - document.documentElement.clientHeight"
        )
        assert overflow <= 4, f"{label}: fit-critical state vertically overflows by {overflow}px"


@pytest.mark.parametrize(
    "state",
    ["strength-feedback", "strength-rest", "strength-pain"],
)
def test_secondary_controls_stay_hidden_during_feedback_rest_and_pain(
    live: _Live, page: Any, state: str
) -> None:
    page.set_viewport_size({"width": 440, "height": 820})
    page.goto(f"{live.base}/review-sandbox/{state}")
    page.wait_for_selector("#workout-player")

    bar = page.evaluate(
        """() => {
          const bar = document.querySelector('.workout-command-bar');
          const rect = bar.getBoundingClientRect();
          return {
            display: getComputedStyle(bar).display,
            width: rect.width,
            height: rect.height,
          };
        }"""
    )
    assert bar["display"] == "none" or bar["width"] == 0 or bar["height"] == 0

    for control in ("#previous-stage", "#pause-workout", "#skip-stage"):
        box = _visible_box(page, control)
        assert box is None or box["display"] == "none" or box["height"] == 0, (
            f"{state}: {control} must stay out of the feedback/rest/pain surface"
        )


def test_review_capture_sanitizer_and_visibility_are_executable(live: _Live, page: Any) -> None:
    page.goto(live.base + "/review-capture")
    page.wait_for_function("() => Boolean(window.GetfitReviewCapture)")

    sanitized = page.evaluate(
        """() => ({
          ingress: window.GetfitReviewCapture.sanitizeReviewPath(
            '/api/hassio_ingress/AbCdEf0123456789abcdef/workout?review_state=strength-active'
          ),
          nested: window.GetfitReviewCapture.sanitizeReviewPath(
            '/api/hassio_ingress/AbCdEf0123456789abcdef/'
          ),
          readable: window.GetfitReviewCapture.sanitizeReviewPath(
            '/library/overhead_triceps_extension'
          ),
          text: window.GetfitReviewCapture.sanitizeReviewText(
            'hwa_person_id=2f1c9a3e-1111-2222-3333-444455556666 '
            + '/api/hassio_ingress/tok1234567890abcdef/workout'
          ),
        })"""
    )
    assert sanitized["ingress"] == "/workout"
    assert sanitized["nested"] == "/"
    assert sanitized["readable"] == "/library/overhead_triceps_extension"
    assert "tok1234567890abcdef" not in sanitized["text"]
    assert "2f1c9a3e-1111-2222-3333-444455556666" not in sanitized["text"]

    visibility = page.evaluate(
        """() => {
          const host = document.createElement('div');
          const hidden = document.createElement('button');
          hidden.style.display = 'none';
          hidden.textContent = 'Hidden complete set';
          const hiddenAncestor = document.createElement('div');
          hiddenAncestor.setAttribute('aria-hidden', 'true');
          const child = document.createElement('button');
          child.textContent = 'Aria hidden control';
          hiddenAncestor.appendChild(child);
          document.body.appendChild(host);
          document.body.appendChild(hidden);
          document.body.appendChild(hiddenAncestor);
          const result = {
            hidden: window.GetfitReviewCapture.visibilitySnapshot(hidden, document),
            ariaHidden: window.GetfitReviewCapture.visibilitySnapshot(child, document),
          };
          hidden.remove();
          hiddenAncestor.remove();
          host.remove();
          return result;
        }"""
    )
    assert visibility["hidden"]["visible"] is False
    assert visibility["ariaHidden"]["visible"] is False

    clone = page.evaluate(
        """() => {
          const root = document.createElement('div');
          root.innerHTML = `
            <div data-draft-id="2f1c9a3e-1111-2222-3333-444455556666"
                 data-autosave-url="/api/hassio_ingress/tok1234567890abcdef/api/v1/workouts/drafts/2f1c9a3e-1111-2222-3333-444455556666">
              <a href="/api/hassio_ingress/tok1234567890abcdef/workout">Workout</a>
              <input name="exercise-2f1c9a3e-1111-2222-3333-444455556666-set-1-load">
              <span title="hwa_person_id=2f1c9a3e-1111-2222-3333-444455556666">x</span>
              <p>draft 2f1c9a3e-1111-2222-3333-444455556666
                at /api/hassio_ingress/tok1234567890abcdef/workout</p>
            </div>`;
          window.GetfitReviewCapture.sanitizeClonedAttributes(root);
          const anchor = root.querySelector('a');
          const input = root.querySelector('input');
          const wrapper = root.firstElementChild;
          return {
            draftId: wrapper.hasAttribute('data-draft-id'),
            autosave: wrapper.hasAttribute('data-autosave-url'),
            href: anchor.getAttribute('href'),
            name: input.hasAttribute('name'),
            title: root.querySelector('span').getAttribute('title'),
            html: root.innerHTML,
          };
        }"""
    )
    assert clone["draftId"] is False
    assert clone["autosave"] is False
    assert clone["name"] is False
    assert "tok1234567890abcdef" not in clone["html"]
    assert "2f1c9a3e-1111-2222-3333-444455556666" not in clone["html"]
    assert "person_id" not in clone["title"]
