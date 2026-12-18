# Getfit family alignment and workout QA repair (2026-12-18)

Out-of-programme repair package. It is not one of the ledgered 0.1.40 / 0.2.0 workstreams and
pulls no roadmap work forward. Based on PR #102 (`a3842cf`).

## What "slop" means here

"Slop" is not a tool. The Menu-Nutrition candidate (PR #637, `docs/design/MENU-DESIGN-CONTRACT.md`)
names the method it used: the **unslop** skill by Damir Sokolovsky (@heydamir, CC BY 4.0). It
removes AI-looking UI tells: uppercase tracked labels, emoji, glows and gradients, uneven
spacing, pale low-contrast text. slop.dev was not used or confirmed. The unslop skill was not
run automatically on Getfit; its rules were applied by hand, bounded as below.

## Evidence read (read-only, nothing in other working trees touched)

| Source | Finding |
|---|---|
| Menu-Nutrition PR #637 (draft, unmerged) `ui-menu-design.css`, design contract | The only written family contract. Neutral light surfaces, one accent, Inter, 4px grid, type 12/13/15/18/22/28/32, weights 400-600, sentence case, radii 6/10/14/18, 150/200ms single ease, focus = 2px gap + 2px accent ring, 44px targets at <=768 and on coarse pointers, nav: sidebar >=1024 / rail 900-1023 / bottom tab bar <900. |
| Pep-Site `main` `site_shell.css`, `dashboard_neon_layout.css` | Still the dark navy "neon" theme with gradients and uppercase labels. Shell: 236px sidebar, 62px topbar, 820px breakpoint to a bottom nav, 44px coarse-pointer controls, skip link, reduced-motion block. |
| Pep-Site in-flight unslop | **Not visible on GitHub.** There is no open PR or branch for it (job a5968830 is local). It could not be inspected, and its tree was not touched. Pep alignment is therefore taken from Menu's contract, which cites the shared `proposed-family-tokens.css` audit workpack (not available here). |

## Decisions

1. Adopt Menu's shared primitives: Inter, type floor 12px, weights <= 600, sentence case with no
   tracking, the 4px spacing and radii tokens, the focus ring, 44px targets, one reduced-motion
   rule, and the bottom-bar-under-900 nav pattern.
2. Keep Getfit identity per AGENTS.md section 8.4: warm light surfaces and restrained Getfit green
   (`#176d42` text accent) rather than Menu's teal. A family resemblance, not a clone.
3. Do not invent a design system or rewrite the 6 stacked legacy sheets. Normalise them in
   place (as Menu did) and add one tokens layer, `family.css`, loaded last.
4. Keep workout ergonomics: the live sequence, 44px+ controls and the Complete Set CTA are unchanged.

## Divergences from the family (deliberate or deferred)

- Accent is Getfit green, not Menu teal or Pep cyan/violet.
- No desktop sidebar yet (Getfit has a top header plus nav). Deferred, because it is a layout
  change that needs its own review (0.2.1 Plan/Library/More territory).
- Pep's own shell is still dark neon; whether the family converges on light is Pep's decision.
- Residual gradients and shadows remain in the legacy sheets (hero card, primary button).
- Inter is named, not vendored (same as Menu); the system fallback renders.

## Mechanical normalisation applied to the legacy sheets

158 sub-12px font sizes raised to the 12px floor; 79 font weights (700+/bold) capped at 600;
14 `text-transform: uppercase` removed; 21 positive letter-spacings zeroed; 4 Georgia serif stacks
replaced by the Inter stack. This is an intentional change to the 0.1.27 "locked design
authority": `tests/e2e/test_visual_ui_contract.py` no longer asserts Georgia (it asserts its
absence) and the pain-branch source pin now allows the new `{persist}` argument.

## Defects repaired (each has a regression test that failed before the fix)

| Finding | Root cause | Fix |
|---|---|---|
| P1 tablet portrait nav blocks controls | The desktop rule pins `top: .65rem` for a sticky bar. At <=820px the fixed bottom bar set `bottom:0` but never reset `top`, so it stretched over the whole viewport (nav was 1013px of a 1024px viewport at 768, 1169px of 1180 at 820). | `top: auto` in the fixed-bar rule (`pro-ui.css`). |
| P2 rest preview shows the wrong exercise after refresh | The "next" line was derived from the transient current-set marker. After a refresh the marker is already on the next set, so it skipped to the next exercise. | Derive it from completion state (`nextPreviewFor(..., {afterCompletedSet})`). |
| P2 feedback refresh -> HTTP 409 / locked inputs | The pagehide/visibility autosave wrote even when nothing was unsaved, bumping the server version after the reloaded page had rendered (page v2, server v3). Restoring feedback also wrote. | Hide-save only when dirty; restore paths are reads (`persist:false`). Autosave clears its pending timer. |
| P3 reduced-motion scroll | `scrollIntoView({behavior:'smooth'})` ignored the preference. | `scrollBehavior()` helper using `matchMedia`. |
| P3 small technique touch target | `min-height: 38px !important` in `workout-pro.css`. | 44px (and a readable filled style). |

## Not done / limits

- Not release-ready: no version bump, publish, image build, or Home Assistant install. Release gate
  items still open are listed in the PR.
- Visual QA is limited to Chromium screenshots at 390x844, 820x1180 and 1280x800 on synthetic data.
  No screen-reader pass; no real iPad/phone device pass.
- The contrast probe is a heuristic (it does not model background images or gradients), so
  white-on-gradient controls are reported as false positives.
- `tests/unit/test_clock.py` DST tests fail on this Windows machine because `tzdata` is missing.
  They are unrelated to this change; Linux CI has the tz database.
