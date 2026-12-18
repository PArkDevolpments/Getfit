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

import time
from datetime import UTC, datetime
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


def _reload(page: Any) -> None:
    page.reload()
    page.wait_for_selector("#workout-player")


def test_refresh_mid_exercise_does_not_start_later_exercises_on_set_two(
    page: Any, live: _Live
) -> None:
    """QA B1: a saved set number belongs to its own exercise and must not leak onward."""

    first = _state(page)
    _finish_current_set(page)  # set 1 done; cursor saved on set 2
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
    assert live.active_snapshot()["current_set_number"] == 2
    _reload(page)
    assert _state(page)["current"] == 2
    _finish_current_set(page)  # final set -> next exercise

    for expected_index in (first["index"] + 1, first["index"] + 2):
        state = _state(page)
        assert state["index"] == expected_index
        assert state["completed"] == [False, False]
        assert state["current"] == 1, f"{state['title']} must open on set 1"
        page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
        _reload(page)  # persists across another reload
        state = _state(page)
        assert (state["index"], state["current"]) == (expected_index, 1)
        _finish_current_set(page)
        assert _state(page)["current"] == 2
        _finish_current_set(page)

    # Evidence kept in order: every set of the three exercises is recorded exactly once.
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
    state_data = live.active_snapshot()["state_data"]
    completed = sorted(k for k, v in state_data.items() if k.endswith("-completed") and v is True)
    assert len(completed) == 6 and len(set(completed)) == 6


def test_late_landing_save_from_previous_page_rebases_instead_of_conflicting(
    page: Any, live: _Live
) -> None:
    """QA M1: the old page's save lands after the new page rendered (simulated latency).

    The server draft gains evidence the freshly rendered page does not show. The next
    action must rebase onto it: no HTTP 409 lock, no lost set, no duplicated set.
    """

    draft = live.call("GET", "/api/v1/workouts/drafts/active")
    names = [
        n for n in page.evaluate(
            "() => [...document.querySelectorAll('.workout-item input')].map(i => i.name)"
        ) if n.endswith("-set-1-completed")
    ]
    first_set_one = names[0]
    late = {
        "expected_version": draft["version"],
        "snapshot": {**draft["snapshot"], "state_data": {first_set_one: True}},
        "saved_at": "2026-12-14T10:05:00Z",
    }
    live.call("PUT", f"/api/v1/workouts/drafts/{draft['draft_id']}", late)  # lands late

    # The page still shows its stale render; the user's next action is a different set.
    assert _state(page)["completed"] == [False, False]
    page.evaluate(
        "(name) => { const i = document.querySelector('[name=\"' + name + '\"]');"
        " i.checked = true; i.dispatchEvent(new Event('change', {bubbles: true})); }",
        first_set_one.replace("set-1", "set-2"),
    )
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS * 2)

    status = page.locator("#save-status").inner_text()
    assert "Changed elsewhere" not in status
    assert page.locator(".workout-item input:disabled").count() == 0
    saved = live.active_snapshot()["state_data"]
    assert saved[first_set_one] is True
    assert saved[first_set_one.replace("set-1", "set-2")] is True
    assert _state(page)["completed"] == [True, True]


def test_genuine_divergence_still_locks_inputs_on_version_conflict(
    page: Any, live: _Live
) -> None:
    """Concurrency is not weakened: contradicting non-empty values are never overwritten."""

    draft = live.call("GET", "/api/v1/workouts/drafts/active")
    reps = next(
        n for n in page.evaluate(
            "() => [...document.querySelectorAll('.workout-item input')].map(i => i.name)"
        ) if n.endswith("-set-1-reps")
    )
    live.call(
        "PUT",
        f"/api/v1/workouts/drafts/{draft['draft_id']}",
        {
            "expected_version": draft["version"],
            "snapshot": {**draft["snapshot"], "state_data": {reps: "11"}},
            "saved_at": "2026-12-14T10:05:00Z",
        },
    )
    page.evaluate(
        "(name) => { const i = document.querySelector('[name=\"' + name + '\"]');"
        " i.value = '8'; i.dispatchEvent(new Event('input', {bubbles: true})); }",
        reps,
    )
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS * 2)

    assert "Changed elsewhere" in page.locator("#save-status").inner_text()
    assert live.active_snapshot()["state_data"][reps] == "11"


def test_back_navigation_to_workout_refetches_fresh_state(page: Any, live: _Live) -> None:
    """QA M2: the HTML is served no-store so history navigation cannot show a stale draft."""

    _finish_current_set(page)
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)
    page.goto(live.base + "/progress")
    page.go_back()
    page.wait_for_selector("#workout-player")
    assert _state(page)["completed"] == [True, False]
    version = int(page.locator("#workout-player").get_attribute("data-draft-version"))
    assert version == live.call("GET", "/api/v1/workouts/drafts/active")["version"]


def test_rest_timer_after_refresh_accounts_for_time_elapsed_since_last_checkpoint(
    page: Any, live: _Live
) -> None:
    """Remaining rest is only checkpointed every 15 s; a refresh must not add that lag."""

    _active(page, ".is-current-set [data-complete-set]").click()
    _active(page, "[data-set-feedback=about-right]").click()
    _active(page, "[data-feedback-continue]").click()
    assert _state(page)["phase"] == "is-resting"
    page.wait_for_timeout(AUTOSAVE_SETTLE_MS)

    draft = live.call("GET", "/api/v1/workouts/drafts/active")
    state_data = dict(draft["snapshot"]["state_data"])
    state_data.update(
        __rest_remaining=60,
        __rest_total=90,
        __rest_running=True,
        __rest_saved_at=int(time.time() * 1000) - 40_000,  # checkpoint was 40 s ago
    )
    live.call(
        "PUT",
        f"/api/v1/workouts/drafts/{draft['draft_id']}",
        {
            "expected_version": draft["version"],
            "snapshot": {**draft["snapshot"], "state_data": state_data},
            "saved_at": datetime.now(UTC).isoformat(),
        },
    )
    _reload(page)

    assert _state(page)["phase"] == "is-resting"
    minutes, seconds = page.locator("[data-rest-display]:visible").first.inner_text().split(":")
    remaining = int(minutes) * 60 + int(seconds)
    assert 15 <= remaining <= 21, f"expected ~20 s left, got {remaining}s"


def _luminance(rgb: list[int]) -> float:
    channels = [c / 255 for c in rgb]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


@pytest.mark.parametrize(("width", "height"), [(390, 844), (820, 1180), (1280, 800)])
def test_cardio_countdown_meets_wcag_aa_contrast(page: Any, width: int, height: int) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(300)
    # Reach the cardio stage regardless of viewport chrome.
    page.evaluate(
        "() => document.querySelector('.workout-stage[data-kind=CARDIO]')"
        "?.closest('#workout-player') && [...document.querySelectorAll('.workout-stage')]"
        ".forEach(s => { s.hidden = s.dataset.kind !== 'CARDIO' || s.dataset.sequence !== "
        "String(Math.min(...[...document.querySelectorAll('.workout-stage[data-kind=CARDIO]')]"
        ".map(c => Number(c.dataset.sequence)))); })"
    )
    colour = page.evaluate(
        "() => { const e = [...document.querySelectorAll('.cardio-timer__display')]"
        ".find(x => x.offsetParent); return getComputedStyle(e).color.match(/\\d+/g)"
        ".slice(0, 3).map(Number); }"
    )
    background = [255, 253, 248]  # light card surface behind the hero timer
    lighter, darker = sorted((_luminance(colour), _luminance(background)), reverse=True)
    assert (lighter + 0.05) / (darker + 0.05) >= 4.5, f"countdown colour {colour} on card"
