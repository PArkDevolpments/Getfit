"""GF-0140-04/05/06: rendered Today context, text contrast and tablet navigation.

These assertions measure a real browser. Contrast samples the painted background
behind each text run, so gradients, overlays and pseudo-elements are included.
"""

import base64
import importlib.util
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_completion_independent_qa import _Live, live, page  # noqa: F401

PRODUCT_PATHS = (
    "/",
    "/plan",
    "/progress",
    "/library",
    "/library/dumbbell_floor_press",
    "/more",
)
SANDBOX_STATES = (
    "strength-active",
    "strength-feedback",
    "strength-pain",
    "strength-rest",
    "bike-finisher",
    "treadmill",
    "interval-hard",
    "interval-recovery",
    "progress",
)
VIEWPORTS = ((440, 820), (820, 1180), (1440, 1000))

_COLLECT_TEXT = """() => {
  const items = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const text = node.textContent.trim();
    const el = node.parentElement;
    if (!text || el.closest('script, style, .sr-only, [aria-hidden="true"]')) continue;
    if (el.closest(':disabled, [aria-disabled="true"]')) continue;
    if (!el.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rect = range.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) continue;
    const style = getComputedStyle(el);
    const paint = el.closest('svg') ? style.fill : style.color;
    const color = paint.match(/[\\d.]+/g).map(Number);
    let alpha = color.length > 3 ? color[3] : 1;
    for (let a = el; a; a = a.parentElement) alpha *= Number(getComputedStyle(a).opacity);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    items.push({
      text: text.slice(0, 40),
      where: `${el.parentElement?.getAttribute('class') || ''} > ${el.tagName.toLowerCase()}`
        + `${el.id ? `#${el.id}` : ''}.${el.getAttribute('class') || ''}`,
      color: color.slice(0, 3), alpha, floor: large ? 3 : 4.5,
      x: rect.x, y: rect.y, w: rect.width, h: rect.height,
    });
  }
  return items;
}"""

_HIDE_TEXT = """* { -webkit-text-fill-color: transparent !important;
  text-shadow: none !important; animation: none !important; transition: none !important; }
  ::placeholder { color: transparent !important; }"""

_MEASURE = """async ([items, png]) => {
  const image = new Image();
  image.src = `data:image/png;base64,${png}`;
  await image.decode();
  const canvas = document.createElement('canvas');
  canvas.width = image.width;
  canvas.height = image.height;
  const context = canvas.getContext('2d', {willReadFrequently: true});
  context.drawImage(image, 0, 0);
  const luminance = (rgb) => {
    const [r, g, b] = rgb.map((v) => {
      const c = v / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const failures = [];
  for (const item of items) {
    const x = Math.max(0, Math.floor(item.x));
    const y = Math.max(0, Math.floor(item.y));
    const w = Math.min(canvas.width - x, Math.ceil(item.w));
    const h = Math.min(canvas.height - y, Math.ceil(item.h));
    if (w <= 0 || h <= 0) continue;
    const data = context.getImageData(x, y, w, h).data;
    const ratios = [];
    for (let i = 0; i < data.length; i += 4 * 7) {
      const bg = [data[i], data[i + 1], data[i + 2]];
      const fg = item.color.map((v, k) => v * item.alpha + bg[k] * (1 - item.alpha));
      const [a, b] = [luminance(fg), luminance(bg)];
      ratios.push((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05));
    }
    ratios.sort((a, b) => a - b);
    const ratio = ratios[Math.floor(ratios.length * 0.1)];
    if (ratio < item.floor) {
      failures.push(`${ratio.toFixed(2)} "${item.text}" [${item.where}] rgb(${item.color})`);
    }
  }
  return failures;
}"""


def contrast_failures(target: Any) -> list[str]:
    height = target.evaluate("() => document.documentElement.scrollHeight")
    width = target.viewport_size["width"]
    target.set_viewport_size({"width": width, "height": max(height, 820)})
    target.wait_for_timeout(120)
    items = target.evaluate(_COLLECT_TEXT)
    target.add_style_tag(content=_HIDE_TEXT)
    # Inline, because product chart rules set an important fill with higher specificity.
    target.evaluate(
        "() => document.querySelectorAll('svg text').forEach("
        "(node) => node.style.setProperty('fill', 'transparent', 'important'))"
    )
    png = base64.b64encode(target.screenshot(animations="disabled")).decode("ascii")
    return target.evaluate(_MEASURE, [items, png])


@pytest.fixture()
def themed_page(page: Any, request: pytest.FixtureRequest) -> Iterator[Any]:  # noqa: F811
    scheme, (width, height) = request.param
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": width, "height": height})
    yield page


@pytest.mark.parametrize(
    "themed_page",
    [(scheme, viewport) for scheme in ("light", "dark") for viewport in VIEWPORTS],
    indirect=True,
    ids=lambda value: f"{value[0]}-{value[1][0]}",
)
def test_all_visible_text_meets_wcag_aa_contrast(
    live: _Live, themed_page: Any  # noqa: F811
) -> None:
    viewport = themed_page.viewport_size
    paths = (*PRODUCT_PATHS, *(f"/review-sandbox/{state}" for state in SANDBOX_STATES))
    failures: list[str] = []
    for path in paths:
        themed_page.set_viewport_size(viewport)
        response = themed_page.goto(live.base + path)
        assert response.status == 200, path
        failures.extend(f"{path}: {item}" for item in contrast_failures(themed_page))

    assert not failures, f"{len(failures)} contrast failures\n" + "\n".join(failures)


@pytest.mark.parametrize("width", [440, 700, 701, 744, 768, 820])
def test_bottom_navigation_never_covers_the_product(
    live: _Live, page: Any, width: int  # noqa: F811
) -> None:
    page.set_viewport_size({"width": width, "height": 1100})
    page.goto(live.base + "/")
    result = page.evaluate(
        """() => {
          const nav = document.querySelector('.primary-nav').getBoundingClientRect();
          const action = document.querySelector('#primary-action').getBoundingClientRect();
          const hit = document.elementFromPoint(
            action.x + action.width / 2, action.y + action.height / 2);
          return {
            height: nav.height, bottom: nav.bottom, viewport: innerHeight,
            reachable: Boolean(hit?.closest('#primary-action')),
          };
        }"""
    )
    assert result["height"] <= 96, f"navigation stretched to {result['height']}px at {width}px"
    assert abs(result["bottom"] - result["viewport"]) <= 1
    assert result["reachable"], f"Start Workout is covered at {width}px"


@pytest.mark.parametrize(("width", "height"), [(390, 844), (440, 820), (430, 932), (820, 1180)])
def test_today_exposes_weekly_and_recent_context_without_displacing_the_action(
    live: _Live, page: Any, width: int, height: int  # noqa: F811
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto(live.base + "/")
    for selector in (
        ".next-workout-card",
        ".week-status-dots",
        ".coach-status-grid",
        ".weekly-cardio",
        ".recent-workouts-card",
    ):
        assert page.locator(selector).is_visible(), f"{selector} hidden at {width}px"

    # No cardio has been performed, so the measured value must be an honest zero.
    assert "0 / 150 min" in page.locator(".weekly-cardio").inner_text()

    action = page.locator("#primary-action").bounding_box()
    weekly = page.locator(".weekly-cardio").bounding_box()
    assert action["y"] + action["height"] < weekly["y"], "Start/Resume must stay first"
    assert action["y"] + action["height"] < height * 0.75
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 0


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_empty_progress_track_does_not_look_complete(
    live: _Live, page: Any, scheme: str  # noqa: F811
) -> None:
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": 440, "height": 820})
    page.goto(live.base + "/")
    alpha = page.evaluate(
        """() => {
          const track = document.querySelector('.weekly-cardio__track');
          const parts = getComputedStyle(track).backgroundColor.match(/[\\d.]+/g).map(Number);
          return parts.length > 3 ? parts[3] : 1;
        }"""
    )
    assert alpha <= 0.2, "an opaque empty track reads as completed progress"


_ALL_PROFILES = ("ha-phone", "phone", "tablet", "desktop")


def _review_pack_module() -> Any:
    path = Path(__file__).resolve().parents[2] / "scripts" / "generate_review_pack.py"
    spec = importlib.util.spec_from_file_location("generate_review_pack", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_review_pack_requires_every_page_at_every_viewport() -> None:
    require = _review_pack_module()._require_complete_captures
    complete = [{"page": "today", "profile": profile} for profile in _ALL_PROFILES]

    require(complete)
    with pytest.raises(RuntimeError, match="tablet"):
        require([item for item in complete if item["profile"] != "tablet"])
    with pytest.raises(RuntimeError, match="no captures"):
        require([])


def test_audit_fails_when_navigation_covers_the_tablet_surface(
    live: _Live, page: Any  # noqa: F811
) -> None:
    page.goto(live.base + "/review-capture")
    page.wait_for_function("() => Boolean(window.GetfitReviewCapture)")
    statuses = page.evaluate(
        """() => [1090, 63].map((height) => {
          const frame = document.createElement('iframe');
          frame.style.cssText = 'width:820px;height:1180px';
          document.body.appendChild(frame);
          frame.contentDocument.body.innerHTML =
            `<nav class="primary-nav" style="height:${height}px"></nav>`;
          const result = window.GetfitReviewCapture.evaluateCriterion(
            'REGRESSION-05', {key: 'today'}, frame.contentDocument, 'ready',
            {key: 'tablet', width: 820, height: 1180});
          frame.remove();
          return result.status;
        })"""
    )
    assert statuses[0] == "FAIL"
    assert statuses[1] != "FAIL"
