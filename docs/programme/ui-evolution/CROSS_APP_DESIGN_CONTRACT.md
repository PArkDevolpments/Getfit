# Shared design contract: Getfit, Pep-Site and Menu-Nutrition

Status: **proposal**, 2026-12-24. It binds Getfit only once approved. Pep-Site and Menu-Nutrition
adopt it, or not, through their own repositories, reviews and QA.

## Decision

Share behaviour, not appearance. A person moving between the products should find the same
rules for touch, focus, contrast and truthful states. Each product keeps its own look.

One shared theme or component package is not proposed. The three palettes differ on purpose, the
products have separate release and visual-approval processes, and a shared package would couple
their releases.

## Measured baseline

Inspected read-only: Pep-Site `8398c51`, Menu-Nutrition `c021f51`, Getfit `051400c`.

| Area | Getfit | Pep-Site | Menu-Nutrition |
|---|---|---|---|
| Theme | Warm light; dark follows the system | Neutral light only | Navy dark only |
| Accent | Restrained green | Teal | Violet and cyan |
| Muted text on its panel | 6.6:1 | 7.8:1 | 6.9:1 |
| Weakest accent text on its panel | 6.3:1 | 5.0:1 (warning) | 4.6:1 (violet) |

Text ratios are calculated from the declared tokens. Only Getfit was also measured from
rendered pixels. Pep and Menu need Home Assistant to show most controls, so their rendered
touch targets, focus and overflow are **not verified** here.

## Shared rules

1. Primary and in-workout controls have at least a 44 by 44 CSS pixel target on phones.
2. Every focusable control has a visible focus indicator. Removing an outline requires a
   replacement in the same rule.
3. Text meets WCAG AA contrast in every supported colour scheme. State is never shown by colour
   alone.
4. Motion respects `prefers-reduced-motion`.
5. Loading, empty, unavailable and zero are different states. Data that is unavailable is never
   shown as zero, and a failed request is never shown as an empty history.
6. An unconfirmed save says so. It is not reported as either success or failure.
7. Data from another product names that product, and is read-only.
8. One primary action per screen. Decoration does not compete with it.

## Authority

| Subject | Owner | Other products may |
|---|---|---|
| Workouts, revisions, progression | Getfit | Read the effective revision |
| Health interpretation, readiness, outcomes | Pep-Site | Show Pep's verdict, not recalculate it |
| Calories, macros, nutrition planning | Menu-Nutrition | Show targets, not change them |

## Next steps, each in its own repository

- **Getfit:** #77 to #79 in PR #105.
- **Pep-Site:** measure rules 1 and 2 on phones in its existing browser audit.
- **Menu-Nutrition:** measure rules 1 and 2 on phones. Any visual change needs its approved boards
  and its own QA.
