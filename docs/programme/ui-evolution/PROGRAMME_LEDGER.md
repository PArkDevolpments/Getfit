# Getfit UI/UX Evolution Programme Ledger

**Ledger authority:** committed repository state  
**Initial baseline:** Getfit 0.1.39  
**Baseline main SHA at programme creation:** `b7cb572cfcfe3a9068b4bb70269395a26e20687e`

Status values:

- PLANNED
- READY
- ACTIVE
- REVIEW
- MERGED
- RELEASED
- BLOCKED

GitHub issue numbers below are the governed backlog created for this programme.

## 0.1.40 — Quality foundation

| Workstream | Status | GitHub issue | Dependencies | Primary owner lane | Release gate |
|---|---|---:|---|---|---|
| GF-0140-01 Review-pack visibility correctness | REVIEW | #74 | none | Visual QA + Frontend | PR #104: security approved; QA re-review + CI pending |
| GF-0140-02 Review-pack privacy sanitisation | REVIEW | #75 | none | Security/Privacy + Frontend | PR #104: security approved; QA re-review + CI pending |
| GF-0140-03 Mobile workout secondary controls | REVIEW | #76 | none | Frontend + Product/UX | PR #104: security approved; QA re-review + CI pending |
| GF-0140-04 Today responsive contract alignment | REVIEW | #77 | none | Product/UX + Frontend | PR #105: independent review + CI pending |
| GF-0140-05 Accessibility contrast closure | REVIEW | #78 | none | Accessibility + Frontend | PR #105: independent review + CI pending |
| GF-0140-06 Tablet review-capture reliability | REVIEW | #79 | GF-0140-01 related | Visual QA + Frontend | PR #105: independent review + CI pending |

## 0.2.0 — Core premium journey

| Workstream | Status | GitHub issue | Dependencies | Primary owner lane | Release gate |
|---|---|---:|---|---|---|
| GF-0200-01 Shared design system | PLANNED | #80 | 0.1.40 complete | Design System + Frontend | pending |
| GF-0200-02 Today coaching dashboard | PLANNED | #81 | GF-0200-01 | Product/UX + Frontend | pending |
| GF-0200-03 Live workout coaching context | PLANNED | #82 | GF-0200-01; governed recommendation evidence | Frontend + Domain | pending |
| GF-0200-04 Workout Complete | PLANNED | #83 | GF-0200-01; completion evidence | Frontend + Domain | pending |
| GF-0200-05 Progress information architecture | PLANNED | #84 | GF-0200-01 | Product/UX + Frontend | pending |
| GF-0200-06 Strength analytics presentation | PLANNED | #85 | GF-0200-05 | Data/Analytics + Frontend | pending |
| GF-0200-07 Muscle activity visualisation | PLANNED | #86 | GF-0200-05 | Data/Analytics + Frontend | pending |
| GF-0200-08 Training and consistency presentation | PLANNED | #87 | GF-0200-05 | Data/Analytics + Frontend | pending |
| GF-0200-09 Responsive premium pass | PLANNED | #88 | GF-0200-02..08 | Product/UX + Visual QA | pending |
| GF-0200-10 0.2.0 release validation | PLANNED | #89 | GF-0200-01..09 | Release + QA | pending |

## 0.2.1 — Programme and discovery

| Workstream | Status | GitHub issue | Dependencies | Primary owner lane | Release gate |
|---|---|---:|---|---|---|
| GF-0210-01 Plan journey | PLANNED | #90 | 0.2.0 released | Product/UX + Frontend | pending |
| GF-0210-02 Library density and discovery | PLANNED | #91 | 0.2.0 released | Product/UX + Frontend | pending |
| GF-0210-03 Exercise Detail | PLANNED | #92 | GF-0210-02 | Frontend + Data/Analytics | pending |
| GF-0210-04 More information architecture | PLANNED | #93 | 0.2.0 released | Product/UX + Frontend | pending |
| GF-0210-05 0.2.1 release validation | PLANNED | #94 | GF-0210-01..04 | Release + QA | pending |

## 0.2.2 — Polish and ambient experience

| Workstream | Status | GitHub issue | Dependencies | Primary owner lane | Release gate |
|---|---|---:|---|---|---|
| GF-0220-01 Workout dark mode | PLANNED | #95 | 0.2.1 released | Design System + Frontend | pending |
| GF-0220-02 Motion system | PLANNED | #96 | 0.2.1 released | Product/UX + Frontend + Accessibility | pending |
| GF-0220-03 Home Assistant ambient surfaces | PLANNED | #97 | 0.2.1 released | HA Integration + Frontend | pending |
| GF-0220-04 0.2.2 release validation | PLANNED | #98 | GF-0220-01..03 | Release + QA | pending |

## Future 0.3.x

Governed coaching/progression/adaptation remains future scope and has no implementation authority from this ledger yet.

## 2026-12-23 workstream note

Branch: `fix/0140-review-evidence-mobile-controls` (baseline `c4d4443`).

- GF-0140-01: visibility snapshot, rendered-only review content, separated accessibility
  metadata, criteria that cannot pass on hidden DOM. Evidence in
  `tests/e2e/test_review_capture_pack.py` and `tests/e2e/test_completion_independent_qa.py`.
- GF-0140-02: Ingress/opaque-path/UUID sanitisation; raw form names removed from shareable
  labels. Evidence in static contract tests and executable browser sanitizer test.
- GF-0140-03: 44px Previous/Pause/Skip on phone strength and cardio; Stop labelled and
  distinct; no fit-critical vertical overflow. Evidence in
  `test_mobile_secondary_workout_controls_are_visible_and_touch_safe` across four sandbox states.
- Independent PR #102 completion QA: exactly one event and one immutable revision after a
  full workout, no active draft, one idempotency receipt.
- Local deterministic review pack: 72 captures, zero automated FAIL statuses; STRENGTH-09 and
  REGRESSION-05 pass on every phone/tablet/desktop sample; no SVG/JSON/HTML/text file has
  ingress, UUID or person-id leakage. TODAY-06/07 remain REVIEW_REQUIRED at <=820px because
  the approved 0.1.27 focus rule hides weekly evidence there (#77 owns the contract).
- Independent Claude Sonnet review of `7ae9581` found two blocking defects (state-leaking
  phone controls; screenshot attribute/text leakage). Both were fixed. Claude then returned
  APPROVE on `749c6bc` and final APPROVE on `73fda62`. Merge still requires green CI and must
  not be treated as a production release.
- Durable audit: `0.1.40-audit-and-completion-log.md`.
- Release gate F: BLOCKED pending independent review, PR CI and release-target verification.

## Ledger update rule

Every workstream transition must update:

- status;
- issue/PR reference;
- acceptance evidence;
- review evidence;
- release result or blocker.

Do not use chat as a substitute for this ledger.
