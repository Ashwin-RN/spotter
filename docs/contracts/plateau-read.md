# Plateau read contract

**Goal: for each lift with one number a session, Spotter states how it has moved: the session that holds its
best, with the sessions and days since, and its best now against 12 weeks ago and a year ago. Facts only: Spotter
never calls a lift stalled. The assistant reads the facts and says what they mean.**

Read against `main` at `01f816b`, 2026-11-28. Line numbers are from `01f816b`: each builder reads each line again
on the tree it starts from.

## For the owner

| What | Today | After |
|---|---|---|
| "Has my squat stalled?" | The assistant reads the estimated max per session and the 6-week trend, and judges | It also gets the session holding the best, its date, the sessions and days since, and the change over 12 weeks and a year |
| Pull-ups at bodyweight | Its most reps ever, in the summary and on the pages; no series | Most reps per session, with the same facts |
| A plank or a dead hang at bodyweight | A record ("longest hold 90 s") | Longest hold per session, with the same facts |
| One lift's page | Tiles, chart, bests, sessions | A new card, "How it has moved", with the facts and the same 12 weeks' body weight change and calorie average |

Text an assistant reads changes (a description, field descriptions, `HOW`, the summaries), so an eval run is owed
at the release, on the owner's word. No migration, no new package, one deploy.

## Decisions

The owner's, 2026-11-28 ("I agree with your picks, D1 to D4"; then "leave cardio for now"), from the scope in his
own notes, outside the repo: two reports and five trials on made-up series. The pages (P2) were in the scope's notes, not in the
message he agreed to: he may cut P2.

| # | Decision | Why |
|---|---|---|
| 1 | **Facts and pace, no verdict word.** No field or sentence says stalled, plateau, rising, holding or slow | Every verdict rule tried got steady climbers wrong once light days and deload weeks were in the logs. The wobble of an estimated max from training sets is in no study found, and there are no real logs yet. The word waits for real logs |
| 2 | **No new questions for level.** No sex, age or years of training is asked or stored | The pace (12 weeks, a year) stands for the level; the assistant says what it means |
| 3 | **Three measures, one number a session each:** the estimated max (sets of 1 to 10 reps above 0 kg, as today), the most reps in one set at 0 kg on a bodyweight lift, the longest hold of one set at 0 kg on a hold | They are the lifts with one number a session. A weighted hold, a carry, a sled, a band and an assisted lift take two figures and get no read |
| 4 | **Cardio is left out** | His words: "leave cardio for now" |
| 5 | **A lift gets one entry per measure it has points for**, in the order estimated max, reps, time. A pull-up done both at 0 kg and with added weight gets two | No rule picks between them, so none can flip |
| 6 | **A variation is its own lift.** Front squat is not back squat; no family link | His words, 2026-11-23: "tracking instances of individual exercises" |
| 7 | **The windows are the existing 28-day best and two reporting horizons, 84 and 364 days back.** No threshold is set | `metrics.RECENT_BEST_DAYS` already defines "now". 12 weeks and a year are where a person reads a change; they decide nothing |
| 8 | **Every new result field is optional and nested** (inside `LiftDetail` and `LiftLine`). Checked 2026-11-28 by printing `GetProgressResult`'s schema: the top level has `additionalProperties: false`; `LiftDetail`, `LiftLine`, `LiftTrend` and `BestSet` have none | A client holding the old function list keeps validating (units.md R21). Told to the owner at the merge: a chat begun before the deploy is still the one to watch |
| 9 | **The read sits in `get_progress` and one lift's page.** The Progress page's Lifts card gains nothing; Today's page is left for the new look | The page decisions (his own notes, outside the repo): each figure in one place, decided 2026-11-16; the list of lifts a short index into each lift page, proposed 2026-11-18 |
| 10 | **The field is `moved`, never `pace`; its first part is `best`, never "new best".** Words name the measure: "Best estimated max 116.7 kg on ...", "Most reps 6 on ...", "Longest hold 90 s on ..." | `metrics.pace` (`app/metrics.py:276`) and `CardioSession.pace` already mean minutes per km in the same result. The Bests card says "No new bests beyond the first session yet", while the session holding the best can be the first; and a later heaviest-weight best is a newer "new best" than an estimated max one |

## What exists

| Where | What |
|---|---|
| `app/metrics.py:72-75` | `EPLEY_MAX_REPS` 10, `RECENT_BEST_DAYS` 28, `PROJECTION_DAYS` 42, `PROJECTION_MIN_POINTS` 4 |
| `app/metrics.py:87-116` | The one order: effective date (`on_or_before`), then id; `in_order` |
| `app/metrics.py:119-156` | `epley`, `session_best`, `recent_best` (28-day best with a fallback to the latest) |
| `app/metrics.py:276` | `pace`: cardio minutes per km. Not to be reused or shadowed |
| `app/services/lifts.py:87-93` | `best_kind`: standard, help, band, hold, carry |
| `app/services/lifts.py:386-471` | `history`: per lift `points` (estimated max a session), `logged`, `last`, `best_set`, `reps_only` (a lift never above 0 kg: its most reps ever), `bests` |
| `app/services/progress.py:46-54` | `HOW` |
| `app/services/progress.py:62-87` | `_one`: the one-lift result |
| `app/services/progress.py:98-142` | `_lift_words`: the summary sentences; a reps-only lift says "most reps N" already |
| `app/services/progress.py:145-218` | `get_progress`: one lift, a plain word's candidates, every lift; `exact` and `for_page` |
| `app/mcp_schemas.py:1247-1281` | `LiftTrend`, `LiftDetail`, `LiftLine` |
| `app/mcp_server.py:1086-1100` | `get_progress`' description |
| `app/exercises.py` | `BY_NAME[name].load_type` (`bodyweight` on 34 standard lifts), `.measures` |
| `app/services/trends.py:111-126`, `:194-195` | `_calories` (kcal per logged day, effective date) and get_trends' `FoodEntry` read, from 28 days back |
| `app/metrics.py:426-448` | `bodyweight_average` (7 days ending a date), `bodyweight_now` |
| `app/services/body.py` | `weigh_ins(s, user_id, today)` |
| `app/web.py:2836-2930` | `progress_page`, `progress_lift_page` |
| `app/templates/progress.html:149-176` | The Lifts card |
| `app/templates/progress_lift.html` | Tiles, chart card, Bests, Sessions |
| `evals/sixteen_weeks.py` | Back Squat to 100 kg 3x5 then flat; Bench, Deadlift, OHP climbing; Barbell Row flat; Pull-Up 3x6 at 0 kg |

## What changes

### The read: `moved`

`LiftDetail.moved` and `LiftLine.moved`: a list, one entry per measure with at least one point, in the order of
decision 5; an empty list with none. Each entry:

| Field | Meaning |
|---|---|
| `measure` | `estimated_max_kg`, `reps` or `time_s` |
| `best` | `{date, value, sessions_since, days_since}`: the latest session, in the one order, whose value is above every earlier session's of this measure. The first session holds it until beaten; a tie does not take it. `sessions_since`: sessions with a point of this measure after it. `days_since`: today minus its effective date |
| `now` | The best of this measure in the 28 days ending today; null with none. Unlike `current_estimated_max_kg`, no fallback to the latest |
| `twelve_weeks_ago` | The best in the 28 days ending 84 days before today; null with none |
| `change_12_weeks`, `change_12_weeks_pct` | `now` minus it, and that as a whole percent of it; null when either end is null |
| `a_year_ago` | The best in the 28 days ending 364 days before today; null with none |
| `change_1_year`, `change_1_year_pct` | The same against it |
| `sessions_last_12_weeks` | Sessions with a point of this measure in the 84 days ending today |
| `sessions_12_weeks_before` | In the 84 days before those; null when the measure's first point is later than the first day of that window, so a short history never reads as 0 |

Series:
- `estimated_max_kg`: `history["points"]`, as today.
- `reps`: new, `history["rep_points"]`: on a standard lift whose list row's `load_type` is `bodyweight`, the most
  reps in one set at 0 kg, one point per session that has such a set.
- `time_s`: new, `history["time_points"]`: on a hold (`best_kind` hold), the longest `time_s` of one set at 0 kg,
  one point per session that has such a set.

A retired lift (not on the list) gets the estimated max series only.

Rounding, once, as the result is built: an estimated max and its change at 1 dp (`formatting.rounded(...,
"estimated_max")`), reps and seconds as whole numbers, a percent whole (`"percent"`). `exact` gives the unrounded
figures, as the rest of `_one` does. Fields stay in kg; the summary is in the person's units.

### `same_weeks`, one lift only

`LiftDetail.same_weeks`, optional: `{days: 84, bodyweight_change_kg, kcal_average, kcal_days_logged}`.
- `bodyweight_change_kg`: the 7-day average body weight ending today minus the one ending 84 days before
  (`metrics.bodyweight_average` at both ends, effective dates, over `body.weigh_ins`); null when either window has
  no weigh-in.
- `kcal_average`: the mean of each logged day's kcal over the 84 days ending today, whole; null with no day logged.
  Its read: a new `FoodEntry` query in `progress.py` from 83 days before today, shaped as get_trends' at
  `app/services/trends.py:194-195`, days summed by effective date as `_calories` does. get_trends' own 28-day read
  is not changed.
- `kcal_days_logged`: the days with food in those 84 days.
In the one-lift result only, never in `LiftLine`. Null on a lift with no session.

### Words an assistant reads

- `get_progress`' description: one clause more, saying a lift also carries how it has moved since the session
  holding its best and over 12 weeks and a year.
- `HOW`: one or two sentences on `moved` and `same_weeks`: the three measures, the 28-day best at each end, that
  Spotter does not judge a plateau and these are the facts to quote.
- Field descriptions for every new field.
- The one-lift summary: per `moved` entry, after today's sentences, one sentence naming its measure, the session
  holding the best and the sessions since, then the change over 12 weeks and, when that end exists, over a year.
  `same_weeks` as one sentence when it has a figure. The shapes, with made-up figures that no test copies: "Best
  estimated max 116.7 kg on Wed 16 Sep, 11 sessions since. Over 12 weeks: +2.5 kg (+2%)." and "In the same 12 weeks:
  body weight -1.1 kg, 1,680 kcal a day on 70 days logged."
- The every-lift summary: each lift's line gains ", best on {day}" from its first `moved` entry.
- No change to `docs/can-and-cant.md` or the server's instructions.

The exact wording is the builder's within these lines and the text rules: no em dashes, numbers as numbers, a
signed change with its unit, never the words stalled, plateau, rising or slow.

## Package P1: the service and the result

Files: `app/metrics.py`, `app/services/lifts.py`, `app/services/progress.py`, `app/mcp_schemas.py`,
`app/mcp_server.py`, `tests/test_plateau.py` (new), and the existing test files that pin what moves.

- `metrics`: a pure function for the best in a window ending a date (no fallback), one for the session holding
  the best and the sessions since, one for a `moved` entry from a series and today; constants for 84 and 364
  named beside `RECENT_BEST_DAYS` with their reason.
- `lifts.history`: `rep_points` and `time_points` in the same ordered pass; the docstring's list gains them.
- `progress`: `moved` in `_one` and in each `lifts` row; `same_weeks` in the one-lift view (the reads above,
  only there); the summary words; `HOW`.
- Schemas and description as above.
- Tests in `tests/test_plateau.py`: each metrics function on small series (a climb, a flat run, a tie, a first
  session alone, a window with no session, a point after today, a history shorter than 24 weeks for
  `sessions_12_weeks_before`); `rep_points` and `time_points` from logged sets (a weighted set left out, a session
  with no 0 kg set left out); a pull-up with both measures gets two entries; `exact` against rounded; lb summary
  words; `same_weeks` with and without weigh-ins and food; the sixteen-week seed: Bench's best on its latest
  session with 0 since; Back Squat's on its first 100 kg session with every later session since; Barbell Row's on
  its first session; Pull-Up `reps` 6 on its first session. No test reads the real date.
- Pins: the published output schema and description hashes in `tests/test_mcp.py` and any other file that holds
  them; print the new hashes from the server, never type them.

Proof (the builder's last run, plain then `-W error`; the main chat runs the wider set after):
`tests/test_plateau.py tests/test_progress.py tests/test_bests.py tests/test_mcp.py tests/test_result_text.py
tests/test_units.py tests/test_sixteen_weeks.py tests/test_consistency.py tests/test_golden_cases.py`.

## Package P2: the pages

Files: `app/web.py` (`progress_lift_page`'s context only), `app/templates/progress_lift.html`, `app/static/` only if
a rule is needed, the page test files.

- The Progress page and its Lifts card are not changed (decision 9).
- One lift's page: a card "How it has moved" after the tiles, one block per `moved` entry: the best (named by its
  measure, value, day, sessions since), now, 12 weeks ago with the change, a year ago with the change, sessions in
  the last 12 weeks against the 12 before; then `same_weeks` when it has a figure. A null figure is not drawn.
  Drawn for every lift with an entry: a reps lift and a hold included, which today draw no chart.
- Words follow the text rules and `formatting.show`; a person in lb sees lb (the page reads `exact`).
- The phone check of the lift page at 320 and 390 px is the main chat's, after the build.

Proof: `tests/test_web.py tests/test_pages_text.py tests/test_units_pages.py`, `tests/test_css.py` if CSS moves,
and the new page tests, plain then `-W error`.

## Package P3: the eval cases

Files: `evals/cases.json`, `docs/evals.md`, `tests/test_evals.py`, `tests/test_golden_cases.py`, and any file that
counts cases.

Two cases on the sixteen-week seed, not core, each no write, each expecting a figure only the new read gives:
- `squat_stalled_since`: "has my squat stalled?": `get_progress` among the calls; quotes the squat's sessions since
  its best.
- `pullups_progress`: "am I getting any better at pull-ups?": `get_progress` among the calls; quotes the pull-up's
  sessions since its best.
The builder reads each figure from the seed by running the service on it, and writes it into the case; a figure
`main`'s results already give (116.7, "most reps 6") is not the expected one. The counts in `docs/evals.md` and the
tests move with them. The consent contract's frozen count (290 cases) moves by 2 when it is built after this.

Proof: `tests/test_evals.py tests/test_golden_cases.py tests/test_eval_need.py tests/test_docs.py`, plain then
`-W error`.

## Exit check

- Every package's proof green, plain and `-W error`, run by the main chat in the worktree too.
- `python -m evals.need main`: yes, expected (model-read text moves). The run is the owner's word, its cost said
  first.
- The whole suite on a clean export of the commit, by the main chat, before any push.
- No push or merge without the owner's word "merge".

## Build notes, 2026-11-28

Each departure from the contract above, one line each. Nothing above is rewritten.

P1, the service and the result:
- Lines of the builder's own text that held a banned word were reworded: no result text, description or comment of
  the read says stalled, plateau, rising, slow or holding, or "new best" for moved's best.
- `HOW`'s sentences on `moved` and `same_weeks` (`progress.MOVED_HOW`) are five, not "one or two".
- The published hash pins that moved are in `tests/test_feedback.py` and `tests/test_inputs.py`, not
  `tests/test_mcp.py`, which holds no hash.
- `tests/test_hardening.py`'s oracle has no `rep_points` or `time_points`: lifts.history's own two are copied onto
  its side, and `tests/test_plateau.py` holds them.
- `measure`'s field description is written without brackets.
- With `exact`, a percent is a float, unrounded, as the other exact figures are.

P2, the pages:
- The reps and the hold blocks are headed "with no added weight", not "0 kg": no set's weight reads 0 kg on a page.
- `app/web.py` gains `MOVED_BLOCKS`, `moved_value`, `moved_change` and `signed_change` beside `progress_lift_page`,
  more than the page's context.
- `tests/test_page_rules.py` is edited: a lift page with no moved entry has no How it has moved card
  (`LIFT_CARDS_UNMOVED`).
- One CSS rule in `app/static/style.css`, for the blocks' headings.
- `best.days_since` is not drawn: the best's day and the sessions since say it.

P3, the eval cases:
- `get_progress` is each case's `must` and `function`, so the two cases are not route-free.
- `docs/evals.md` gained more than the counts: a section and a table for the two cases, and a line where
  `get_progress` is a `must`.

The fix round, after the review of 2026-11-28:
- `same_weeks`' body weight change is worked out at 2 dp, `round(now - then, 2)` as `metrics._weight_change` does,
  so +0.05 kg reads +0.1 kg, never 0 kg, and -0.45 kg reads -0.5 kg.
- `metrics._change` gives each change at 2 dp and divides its percent in Decimal from that change, so +120.25 kg
  reads +120.3 kg and +57.5% reads +58%. A fall that shows as 0 reads "0 kg" and "0%", with no sign, in the summary
  and on the page: that held already, and tests now pin it.
- A new rule: `same_weeks` is null, and the summary has no "In the same 12 weeks" sentence, unless a `moved` entry
  has a `change_12_weeks`. The contract said null only with no session. `LiftDetail.same_weeks`' description says
  the new rule; no template changed.
- The one-lift summary names the reps and the hold by their basis: "Most reps with no added weight: 6 on ..." and
  "Longest hold with no added weight: 90 s on ..." (`progress.SUMMARY_BEST_WORDS`). `progress.MEASURES` and the
  page's words are unchanged.
- The every-lift line's ", best on {day}" is the day of the figure the line gives: an estimated max line takes its
  estimated max's best, a "most reps" line its reps' best. A record line (a hold, a carry, a band, help) and a line
  with no figure get none.
- The two cases' patterns take the figure in bold, after a bracket or a point between digits within the line, and
  three words before its noun, and still refuse one off, ten times, and the figure inside a larger number or a
  decimal. They now also refuse it as a day of the month, a weight or a span of weeks, and a word between it and its
  noun that starts with a digit. `docs/evals.md`'s table row says so. "__11__" passes the pattern, but the case
  still fails it: the judge's quotes_one_of counts no figure with an underscore before it (`evals/judge.py`, not
  changed).
- `kcal_average` keeps Python's round, as get_trends' `_calories` does, so the two agree: not changed.

The main chat, the same day:
- P2 stays, the owner's word: "we can do p2."
- The lift page seen at 320 and 390 px (headless Chrome, a local copy with the sixteen-week seed and a plank): no
  sideways scroll on Back Squat, Pull-Up and Plank. Not of this build: a hold's "Best set" tile ("120 s at 10 kg")
  spills out of its tile at both widths.
- The whole suite with `-W error` on the worktree before the fix round: 8,115 passed. The review: no must fix.

2026-12-28, the weight as it was logged (the owner's word: "It's the actual data that we're conveying"):
- `bodyweight_change_kg` is the latest weigh-in less the one nearest to 84 days before (`body.near`, within 14 days, never the
  latest day itself), and no longer the difference of two 7-day averages. The page and the summary say both weigh-ins: "-1.5 kg
  since Mon 5 Oct", with the weight now. With none near that day the page says the weight now alone.
- It is said at a weigh-in's own step, 0.01 kg, so -0.45 kg reads -0.45 kg, and `exact` changes nothing in it.
