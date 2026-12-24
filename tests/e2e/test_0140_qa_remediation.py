"""Regressions for the independent QA and security review of a503ca0."""

import json
import sqlite3
from typing import Any

import pytest
from test_0140_residual_findings import (  # noqa: F401
    _click_complete,
    _open_workout,
    _wait_for_failed_attempt,
)
from test_completion_independent_qa import _Live, live, page  # noqa: F401


def _status_text(page: Any) -> str:  # noqa: F811
    return page.locator("#completion-status").text_content()


def _wait_for_status(page: Any, text: str) -> None:  # noqa: F811
    page.wait_for_function(
        "(text) => document.getElementById('completion-status').textContent.includes(text)",
        arg=text,
    )


def test_rejected_completion_is_rebuilt_not_replayed(live: _Live, page: Any) -> None:  # noqa: F811
    _open_workout(live, page)
    started_at = page.get_attribute("#workout-player", "data-started-at")
    page.evaluate(
        "() => { document.getElementById('workout-player').dataset.startedAt"
        " = '2999-01-01T00:00:00Z'; }"
    )
    with page.expect_response("**/complete") as rejected:
        _click_complete(page)
    assert rejected.value.status == 422, "an invalid event must be a client error, not a 500"
    assert rejected.value.json()["detail"]["code"] == "INVALID_WORKOUT_EVENT"
    _wait_for_status(page, "not completed")
    assert live.evidence_counts()["revisions"] == 0

    page.evaluate(
        "(value) => { document.getElementById('workout-player').dataset.startedAt = value; }",
        started_at,
    )
    _click_complete(page)
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)
    assert live.evidence_counts()["revisions"] == 1


def test_gateway_error_after_commit_is_reported_as_unconfirmed(
    live: _Live, page: Any  # noqa: F811
) -> None:
    _open_workout(live, page)
    attempts: list[int] = []

    def handler(route: Any) -> None:
        attempts.append(1)
        if len(attempts) == 1:
            route.fetch()
            route.fulfill(status=502, content_type="text/html", body="<h1>Bad gateway</h1>")
            return
        route.continue_()

    page.route("**/complete", handler)
    _click_complete(page)
    _wait_for_failed_attempt(page)
    assert "Your draft remains saved" not in _status_text(page)
    assert live.evidence_counts()["revisions"] == 1

    _click_complete(page)
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)
    assert live.evidence_counts()["revisions"] == 1


def test_stale_tab_cannot_complete_a_draft_changed_elsewhere(
    live: _Live, page: Any  # noqa: F811
) -> None:
    _open_workout(live, page)
    with sqlite3.connect(live.database_path) as connection:
        connection.execute("update workout_drafts set version = version + 1")
    sent: list[str] = []
    page.on(
        "request",
        lambda request: sent.append(request.url) if request.url.endswith("/complete") else None,
    )
    _click_complete(page)
    _wait_for_status(page, "changed elsewhere")

    assert not sent, "stale evidence must not be submitted"
    assert live.evidence_counts()["revisions"] == 0
    assert page.locator("#complete-workout").is_disabled()


@pytest.mark.parametrize(("width", "height"), [(390, 844), (440, 820), (430, 932)])
def test_live_mobile_controls_receive_real_taps(
    live: _Live, page: Any, width: int, height: int  # noqa: F811
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    _open_workout(live, page)
    blocked = page.evaluate(
        """() => ['#previous-stage', '#pause-workout', '#skip-stage', '#stop-workout']
        .filter((id) => {
          const node = document.querySelector(id);
          const box = node.getBoundingClientRect();
          const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
          return !node.disabled && hit?.closest('button, a') !== node;
        })"""
    )
    assert blocked == []
    before = page.evaluate(
        "() => [...document.querySelectorAll('.workout-stage')].findIndex((s) => !s.hidden)"
    )
    page.locator("#skip-stage").click(timeout=3000)
    page.wait_for_function(
        "(before) => [...document.querySelectorAll('.workout-stage')]"
        ".findIndex((s) => !s.hidden) !== before",
        arg=before,
    )


_AUDIT_JS = """([criterion, html, width, key]) => {
  const frame = document.createElement('iframe');
  frame.style.cssText = `width:${width}px;height:900px;position:fixed;left:0;top:0`;
  document.body.appendChild(frame);
  frame.contentDocument.body.innerHTML = html;
  const result = window.GetfitReviewCapture.evaluateCriterion(
    criterion, {key}, frame.contentDocument, 'ready', {key: 'p', width, height: 900});
  frame.remove();
  return result.status;
}"""

_REST = "<div data-main-rest-panel>Rest 01:30</div>"
_PRESS = (
    '<div class="strength-item" data-exercise-id="dumbbell_floor_press">Floor Press'
    "<p{attrs}>10 reps 6 kg 2-0-1</p></div>"
)
_BUTTON = '<button id="{id}" style="width:60px;height:50px">Act</button>'
_CONTROLS = "".join(
    _BUTTON.format(id=name)
    for name in ("previous-stage", "pause-workout", "skip-stage", "stop-workout")
)
_COMPLETE = (
    '<button class="complete-set-button" style="width:200px;height:50px">Complete Set</button>'
)
_COVER = '<div style="position:fixed;inset:0;background:#fff;z-index:99">Overlay</div>'
_EVIDENCE = {
    "STRENGTH-07": _REST,
    "PROGRESS-01": (
        '<svg data-progress-chart data-point-count="4" width="80" height="80"></svg>'
    ),
    "PROGRESS-02": '<div class="history-timeline">History</div>',
    "PROGRESS-03": (
        '<div class="progress-kpi-grid">KPI</div><div class="history-timeline">History</div>'
    ),
    "LIBRARY-02": '<div class="exercise-history-list">History</div>',
    "SETTINGS-02": '<div id="calibration-settings">Calibration</div>',
    "SETTINGS-03": '<div id="integration-settings">Integrations</div>',
    "STRENGTH-10": '<div id="workout-player">Player</div>',
    "CARDIO-06": (
        '<div class="cardio-item" data-equipment="SPIN_BIKE">'
        'Bike<input name="a-rpe"></div>'
    ),
    "STRENGTH-09": _CONTROLS,
    "STRENGTH-04": _COMPLETE,
}


@pytest.fixture()
def audit(live: _Live, page: Any) -> Any:  # noqa: F811
    page.goto(live.base + "/review-capture")
    page.wait_for_function("() => Boolean(window.GetfitReviewCapture)")
    return lambda criterion, html, width: page.evaluate(
        _AUDIT_JS, [criterion, html, width, "strength-active"]
    )


@pytest.mark.parametrize("width", [390, 820, 1440])
def test_every_criterion_distinguishes_visible_from_hidden_evidence(
    audit: Any, width: int
) -> None:
    wrong: dict[str, tuple[str, str]] = {}
    for criterion, html in _EVIDENCE.items():
        visible = audit(criterion, html, width)
        hidden = audit(criterion, f"<div hidden>{html}</div>", width)
        if visible == "FAIL" or hidden != "FAIL":
            wrong[criterion] = (visible, hidden)
    assert wrong == {}


@pytest.mark.parametrize("width", [390, 820, 1440])
def test_covered_controls_and_partially_hidden_targets_fail(audit: Any, width: int) -> None:
    assert audit("STRENGTH-09", _CONTROLS + _COVER, width) == "FAIL"
    assert audit("STRENGTH-04", _COMPLETE + _COVER, width) == "FAIL"
    assert audit("STRENGTH-03", _PRESS.format(attrs=""), width) == "PASS"
    assert audit("STRENGTH-03", _PRESS.format(attrs=" hidden"), width) == "FAIL"


@pytest.mark.parametrize(
    ("wrapper", "reason"),
    [
        ("<details><summary>More</summary>{}</details>", "closed-details"),
        ('<div style="height:0;overflow:hidden">{}</div>', "clipped"),
        ('<div style="position:absolute;left:-9999px">{}</div>', "off-canvas"),
        ('<div style="opacity:0">{}</div>', "transparent"),
        ("<div>{}</div>", None),
    ],
)
def test_visibility_reasons(audit: Any, page: Any, wrapper: str, reason: str) -> None:  # noqa: F811
    snapshot = page.evaluate(
        """(html) => {
          const host = document.createElement('div');
          host.innerHTML = html;
          document.body.prepend(host);
          const result = window.GetfitReviewCapture.visibilitySnapshot(
            host.querySelector('b'), document);
          host.remove();
          return {visible: result.visible, reason: result.reason};
        }""",
        wrapper.format("<b>Evidence</b>"),
    )
    assert snapshot == {"visible": reason is None, "reason": reason}


@pytest.mark.parametrize(
    ("raw", "secret"),
    [
        ("%2Fapi%2Fhassio_ingress%2FabcdefTOKENabcdef%2Fworkout", "abcdefTOKENabcdef"),
        ("api/hassio_ingress/abcdefTOKENabcdef/workout", "abcdefTOKENabcdef"),
        ("/workout?token=abc123secret&x=1", "abc123secret"),
        ("user 0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef"),
        ("draft_2f1c9a3e-1111-2222-3333-444455556666", "2f1c9a3e"),
        ('{"hwa_person_id": "hwa-kris"}', "hwa-kris"),
        ("personId=person_a", "person_a"),
        ("health_profile_id=kris-profile", "kris-profile"),
        ("owner hwa-kirsty", "hwa-kirsty"),
    ],
)
def test_sanitizer_covers_realistic_identifier_formats(
    audit: Any, page: Any, raw: str, secret: str  # noqa: F811
) -> None:
    cleaned = page.evaluate("(v) => window.GetfitReviewCapture.sanitizeReviewText(v)", raw)
    assert secret not in cleaned


def test_export_boundary_sanitises_notes_comments_and_templates(
    audit: Any, page: Any  # noqa: F811
) -> None:
    result = page.evaluate(
        """() => {
          const root = document.createElement('div');
          root.innerHTML = '<!-- /api/hassio_ingress/tokentoken/x -->'
            + '<template>/api/hassio_ingress/tokentoken/x</template><p>Kept</p>';
          window.GetfitReviewCapture.sanitizeClonedAttributes(root);
          return {
            html: root.innerHTML,
            json: window.GetfitReviewCapture.serializeReviewJson(
              {notes: [{text: 'see /api/hassio_ingress/tokentoken/x'
                + ' "hwa_person_id": "hwa-kris"'}]}),
          };
        }"""
    )
    assert "tokentoken" not in result["html"]
    assert "Kept" in result["html"]
    assert "tokentoken" not in result["json"]
    assert "hwa-kris" not in result["json"]
    assert json.loads(result["json"])["notes"][0]["text"].startswith("see ")


@pytest.mark.parametrize("width", [701, 768, 820])
def test_tablet_navigation_does_not_cover_the_workout(
    live: _Live, page: Any, width: int  # noqa: F811
) -> None:
    page.set_viewport_size({"width": width, "height": 1100})
    _open_workout(live, page)
    assert page.locator(".primary-nav").bounding_box()["height"] <= 96
    page.locator("#stop-workout").click(trial=True, timeout=3000)
