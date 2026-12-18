# ruff: noqa: F811
"""Browser regressions for the 0.1.39 QA findings on the live workout player.

P1  tablet portrait: the fixed bottom nav stretched over the whole viewport and blocked
    every workout control.
P2  rest preview named the wrong "next" after a refresh mid-exercise.
P2  restoring set feedback after a refresh wrote an autosave that raced the previous
    page's hide-save (HTTP 409) and locked the inputs.
P3  scrollIntoView ignored prefers-reduced-motion; the technique link was a small target.

Fixtures are shared with test_workout_set_progression (synthetic DB, real app, Chromium).
"""

from typing import Any

import pytest
from test_workout_set_progression import (  # noqa: F401  (fixtures)
    AUTOSAVE_SETTLE_MS,
    _active,
    _finish_current_set,
    _Live,
    _state,
    live,
    page,
)

TABLETS = [(768, 1024), (820, 1180)]
MIN_TARGET_PX = 44

_HIT_TEST_JS = """(selector) => {
  const results = [];
  for (const el of document.querySelectorAll(selector)) {
    if (el.offsetParent === null) continue;
    el.scrollIntoView({block: 'center', behavior: 'instant'});
    const box = el.getBoundingClientRect();
    const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    results.push({
      id: el.id || el.className,
      reachable: top === el || el.contains(top),
      covered_by: top ? `${top.tagName}.${top.className}` : null,
    });
  }
  return results;
}"""

_NAV_JS = """() => {
  const nav = document.querySelector('.primary-nav').getBoundingClientRect();
  return {height: nav.height, viewport: innerHeight};
}"""

_CONTROLS = (
    "[data-complete-set]:not([disabled]), #stop-workout, #pause-workout, #next-stage, "
    "#skip-stage, #previous-stage, [data-set-feedback], [data-feedback-continue], "
    "[data-end-rest], #complete-workout"
)


@pytest.mark.parametrize(("width", "height"), TABLETS)
def test_tablet_portrait_nav_does_not_block_workout_controls(
    page: Any, width: int, height: int
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    nav = page.evaluate(_NAV_JS)
    assert nav["height"] < nav["viewport"] / 4, f"nav spans {nav['height']}px of the viewport"

    blocked = [r for r in page.evaluate(_HIT_TEST_JS, _CONTROLS) if not r["reachable"]]
    assert blocked == []

    _active(page, ".is-current-set [data-complete-set]").click()
    blocked = [r for r in page.evaluate(_HIT_TEST_JS, _CONTROLS) if not r["reachable"]]
    assert blocked == [], "feedback controls must stay reachable on tablet portrait"


def test_rest_preview_names_the_next_set_before_and_after_refresh(page: Any, live: _Live) -> None:
    _active(page, ".is-current-set [data-complete-set]").click()
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    assert _state(page)["phase"] == "is-resting"
    before = _active(page, "[data-rest-next]").inner_text()
    header_before = page.locator("#next-stage-title").inner_text()
    assert "Set 2 of 2" in before
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)

    page.reload()
    page.wait_for_selector("#workout-player")

    assert _state(page)["phase"] == "is-resting"
    assert _active(page, "[data-rest-next]").inner_text() == before
    assert page.locator("#next-stage-title").inner_text() == header_before


def test_refresh_in_set_feedback_does_not_conflict_or_lock_inputs(page: Any, live: _Live) -> None:
    _active(page, ".is-current-set [data-complete-set]").click()
    _active(page, "[data-set-feedback=about-right]").click()
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)

    page.reload()
    page.wait_for_selector("#workout-player")
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS * 2)

    assert "Changed elsewhere" not in page.locator("#save-status").inner_text()
    assert page.locator(".workout-item input:disabled").count() == 0
    assert _state(page)["phase"] == "is-set-feedback"
    _active(page, "[data-feedback-continue]").click()
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
    assert live.active_snapshot()["phase"] == "REST_TIMER"
    assert "Changed elsewhere" not in page.locator("#save-status").inner_text()


def test_refresh_does_not_conflict_when_previous_page_save_is_still_in_flight(
    page: Any, live: _Live
) -> None:
    """The hide-autosave of the old page may land after the new page rendered."""

    _active(page, ".is-current-set [data-complete-set]").click()
    _active(page, "[data-set-feedback=about-right]").click()
    # Reload immediately: the debounced save has not fired, so the pagehide save is the
    # only thing persisting the feedback choice.
    page.reload()
    page.wait_for_selector("#workout-player")
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS * 2)

    assert "Changed elsewhere" not in page.locator("#save-status").inner_text()
    assert page.locator(".workout-item input:disabled").count() == 0


def test_scroll_to_next_exercise_respects_reduced_motion(page: Any) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.evaluate(
        """() => {
          window.__scrollBehaviours = [];
          const original = Element.prototype.scrollIntoView;
          Element.prototype.scrollIntoView = function (arg) {
            window.__scrollBehaviours.push(arg && arg.behavior ? arg.behavior : 'auto');
            return original.call(this, arg);
          };
        }"""
    )
    _finish_current_set(page)
    _finish_current_set(page)  # final set -> moves to the next exercise and scrolls

    behaviours = page.evaluate("window.__scrollBehaviours")
    assert behaviours, "expected the player to scroll to the next exercise"
    assert "smooth" not in behaviours


def test_technique_link_meets_touch_target_on_phone(page: Any) -> None:
    box = _active(page, ".technique-action").bounding_box()
    assert box is not None
    assert box["height"] >= MIN_TARGET_PX
    assert box["width"] >= MIN_TARGET_PX


@pytest.mark.parametrize(("width", "height"), TABLETS)
def test_full_workout_completes_on_tablet_portrait(
    page: Any, live: _Live, width: int, height: int
) -> None:
    """Every set of every exercise, then Complete Workout, with real clicks on a tablet."""

    from test_workout_set_progression import (
        test_full_strength_journey_reaches_completion_exactly_once as full_journey,
    )

    page.set_viewport_size({"width": width, "height": height})
    full_journey(page, live)


@pytest.mark.parametrize("width", [320, 360, 390])
def test_bottom_nav_labels_fit_on_narrow_phones(page: Any, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 700})
    overflowing = page.evaluate(
        """() => [...document.querySelectorAll('.primary-nav__item')]
          .filter((item) => item.scrollWidth > item.clientWidth + 1
            || item.getBoundingClientRect().right > innerWidth)
          .map((item) => item.textContent.trim())"""
    )
    assert overflowing == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_focus_indicator_is_visible_on_keyboard_focus(page: Any) -> None:
    page.keyboard.press("Tab")
    outline = page.evaluate(
        "(() => { const s = getComputedStyle(document.activeElement);"
        " return [s.outlineStyle, parseFloat(s.outlineWidth)]; })()"
    )
    assert outline[0] != "none"
    assert outline[1] >= 2
