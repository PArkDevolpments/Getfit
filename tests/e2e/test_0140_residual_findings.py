"""Permanent regressions for the residual 0.1.40 independent-review findings.

Covers duplicate/lost-response completion, criteria that must fail or defer when
their evidence is missing or hidden, and selector-scoped mobile control rules.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from test_completion_independent_qa import _Live, live, page  # noqa: F401

CONTROLS_CSS = (
    Path(__file__).resolve().parents[2] / "src" / "hwa" / "web" / "static" / "controls.css"
)
ACTIVE_ONLY = ":not(.is-set-feedback):not(.is-resting):not(.is-pain-stop)"


def _open_workout(live: _Live, page: Any) -> None:  # noqa: F811
    live.start_workout()
    page.goto(live.base + "/workout")
    page.wait_for_selector("#workout-player")


def _click_complete(page: Any) -> None:  # noqa: F811
    # The control sits on the final stage; dispatching avoids replaying the whole workout.
    page.evaluate("() => document.getElementById('complete-workout').click()")


def _lose_first_completion_response(page: Any, bodies: list[str]) -> None:  # noqa: F811
    """Let the server commit the first completion, then drop its response."""

    def handler(route: Any) -> None:
        bodies.append(route.request.post_data)
        if len(bodies) == 1:
            route.fetch()
            route.abort()
            return
        route.continue_()

    page.route("**/complete", handler)


def _wait_for_failed_attempt(page: Any) -> None:  # noqa: F811
    page.wait_for_function(
        "() => !document.getElementById('complete-workout').disabled"
        " && document.getElementById('completion-status').textContent.includes('not confirmed')"
    )


def test_retry_after_lost_completion_response_is_idempotent(
    live: _Live, page: Any  # noqa: F811
) -> None:
    _open_workout(live, page)
    bodies: list[str] = []
    _lose_first_completion_response(page, bodies)

    _click_complete(page)
    _wait_for_failed_attempt(page)
    assert live.evidence_counts()["revisions"] == 1, "first attempt must have committed"
    page.wait_for_timeout(1100)  # cross a second boundary so regenerated times would differ
    _click_complete(page)
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)

    assert len(bodies) == 2
    assert bodies[0] == bodies[1], "a retry must replay the identical completion command"
    counts = live.evidence_counts()
    assert counts == {
        "events": 1,
        "revisions": 1,
        "effective_revision": 1,
        "active_drafts": 0,
        "idempotency_keys": 1,
    }


def test_edited_retry_after_commit_fails_closed_with_a_truthful_message(
    live: _Live, page: Any  # noqa: F811
) -> None:
    _open_workout(live, page)
    bodies: list[str] = []
    _lose_first_completion_response(page, bodies)

    _click_complete(page)
    _wait_for_failed_attempt(page)
    page.evaluate("() => { document.querySelector('#session-rpe').value = '9'; }")
    _click_complete(page)
    page.wait_for_function(
        "() => document.getElementById('completion-status')"
        ".textContent.includes('already completed')"
    )

    assert json.loads(bodies[1])["event"]["effort"]["session_rpe"] == 9
    status = page.locator("#completion-status").text_content()
    assert "not completed" not in status
    assert live.evidence_counts()["revisions"] == 1


def test_rapid_double_activation_submits_one_completion(
    live: _Live, page: Any  # noqa: F811
) -> None:
    _open_workout(live, page)
    bodies: list[str] = []
    page.on(
        "request",
        lambda request: bodies.append(request.url) if request.url.endswith("/complete") else None,
    )
    page.evaluate(
        "() => { const b = document.getElementById('complete-workout'); b.click(); b.click(); }"
    )
    page.wait_for_url(lambda url: not url.endswith("/workout"), timeout=10000)

    assert len(bodies) == 1
    assert live.evidence_counts()["revisions"] == 1


_EVALUATE_JS = """([criterion, html, width]) => {
  const frame = document.createElement('iframe');
  frame.style.cssText = `width:${width}px;height:800px`;
  document.body.appendChild(frame);
  frame.contentDocument.body.innerHTML = html;
  const result = window.GetfitReviewCapture.evaluateCriterion(
    criterion, {key: 'x'}, frame.contentDocument, 'ready', {key: 'p', width, height: 800},
  );
  frame.remove();
  return result.status;
}"""

_CUE = '<ul class="cue-list"{attrs}><li>Brace</li></ul>'
_TAB = '<button data-media-tab="technique"{attrs}>Technique</button>'
_TODAY = (
    '<div class="coach-dashboard-card">Coach</div>'
    '<aside class="workout-selection"{attrs}>Week 1</aside>'
)


@pytest.mark.parametrize(
    ("criterion", "html", "width", "expected"),
    [
        ("TECH-03", _TAB.format(attrs=""), 390, "FAIL"),
        ("TECH-03", _CUE.format(attrs=" hidden") + _TAB.format(attrs=" hidden"), 390, "FAIL"),
        ("TECH-03", _CUE.format(attrs=" hidden") + _TAB.format(attrs=""), 390, "REVIEW_REQUIRED"),
        ("TODAY-01", _TODAY.format(attrs=""), 1440, "PASS"),
        ("TODAY-01", _TODAY.format(attrs=" hidden"), 1440, "FAIL"),
        ("TODAY-01", _TODAY.format(attrs=" hidden"), 390, "REVIEW_REQUIRED"),
        ("TODAY-01", '<div class="coach-dashboard-card">Coach</div>', 390, "FAIL"),
    ],
)
def test_criteria_never_pass_on_missing_or_hidden_evidence(
    live: _Live, page: Any, criterion: str, html: str, width: int, expected: str  # noqa: F811
) -> None:
    page.goto(live.base + "/review-capture")
    page.wait_for_function("() => Boolean(window.GetfitReviewCapture)")

    assert page.evaluate(_EVALUATE_JS, [criterion, html, width]) == expected


def _phone_rules() -> dict[str, str]:
    """Map each individual selector in the GF-0140-03 phone block to its declarations."""
    css = CONTROLS_CSS.read_text(encoding="utf-8")
    block = css.split("/* GF-0140-03:", 1)[1].split("@media (max-width: 700px) {", 1)[1]
    block = re.sub(r"/\*.*?\*/", "", block.split("\n}\n", 1)[0], flags=re.S)
    return {
        selector.strip(): body
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block)
        for selector in selectors.split(",")
    }


@pytest.mark.parametrize("kind", ["strength", "cardio"])
def test_mobile_control_rules_are_scoped_to_their_selectors(kind: str) -> None:
    rules = _phone_rules()
    stage = f".workout-player.is-{kind}-stage"

    bar = rules[f"{stage}{ACTIVE_ONLY} .workout-command-bar"]
    assert "display: grid !important" in bar
    assert "repeat(3, minmax(0, 1fr))" in bar
    assert f"{stage} .workout-command-bar" not in rules, "bar must not show in feedback/rest/pain"
    assert "min-height: 44px !important" in rules[f"{stage} .workout-command-bar button"]
    for control in ("#previous-stage", "#pause-workout", "#skip-stage"):
        declarations = rules[f"{stage} .workout-command-bar {control}"]
        assert "display: inline-flex !important" in declarations
    assert "display: none !important" in rules[f"{stage} .workout-command-bar #next-stage"]
