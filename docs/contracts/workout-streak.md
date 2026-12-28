# Workout streak contract

**Goal: Spotter counts the weeks in a row with a workout, forgiving a single empty week, and beside it the weeks
trained of the last 12. The assistant hears it in get_trends and, when a log is the week's first workout, in that
log's reply. Nothing reaches a person who has not come back: Spotter sends nothing.**

Read against `main` at `01f816b`, 2026-11-28, and built after the plateau read (`docs/contracts/plateau-read.md`),
on the head of its branch: both touch `app/metrics.py`, `app/services/lifts.py`, `app/mcp_schemas.py`,
`app/mcp_server.py`, `evals/cases.json` and the description hash pins. Line numbers are from `01f816b`: the builder reads each
line again on the tree it starts from.

## For the owner

| What | Today | After |
|---|---|---|
| "How consistent have I been?" | get_trends: lift sessions and cardio minutes in the last 7 days and per week over 28 days | Its summary also says the Monday-to-Sunday weeks with a workout: 6 in a row since Mon 3 Aug, 10 of the last 12 (made-up figures) |
| Logging the first workout since Monday | The sets or the cardio entry, and any new best | The same, then "First workout since Monday: 6 weeks in a row with a workout." |
| Two weeks with no workout | Nothing | The run starts again from the next workout; no word says broke, lost or behind |
| Pages | Today's "Last 28 days" card | Unchanged: the pages take it with the new look |

Text an assistant reads changes (a description, `TRENDS_HOW`, two summaries), so an eval run is owed at the
release, on the owner's word. No result field is added, so no published output schema moves. No migration, no new
package, one deploy.

## Decisions

The owner's, 2026-11-28, his words: "I agree with your picks, S1 to S8", then "yes, write the streak contract and
build after plateau", then on S4's grace "keep it". The scope, two reports and three trials on made-up years, is in
his own notes, outside the repo.

| # | Decision | Why |
|---|---|---|
| S1 | **A workout is a live lift session or a live cardio entry.** Food, weigh-ins and measurements never count | His words of 2026-11-23: consistency counts any workout. A watch import of steps would keep a wider streak alive with no action, and a daily food streak presses calorie logging |
| S2 | **The week is Monday to Sunday, by the person's local date**, the data reports' week (`app/services/data.py:606-607`). Never the program's week. get_trends' "this week" stays the last 7 days; every new sentence names Monday to Sunday or "since Monday" | A day streak broke 42 to 125 times a year in the trial. Strava, Hevy and Fitbod count weeks |
| S3 | **A week is trained with one workout.** The weekly targets are not read | The target broke plainly consistent people 8 to 12 times a year |
| S4 | **A single empty week inside a run neither counts nor ends it; two empty weeks in a row end it.** The current week never ends a run while it is open: an empty current week is skipped. This is a cap, named as one (`STREAK_GRACE_WEEKS = 1`), to be revisited from real logs. Put to the owner the same day: forgive an empty week only after 2 trained weeks in a row, so that training every other week does not read as 26 weeks in a row beside 6 of the last 12. His word: "keep it". So training every other week is one unbroken run, and the S5 share beside it says how often | Once-a-week people reset 8 times a year without a grace, 2 with this rule (the third trial) |
| S5 | **Beside the run: the weeks trained of the last 12.** The window is the 12 weeks ending with the current week once it holds a workout, else the 12 closed weeks before it. With less history, the weeks from the first workout's week to the window's end | It answers "how consistent am I" with no cliff |
| S6 | **Said in get_trends' summary and in the summary of a lift or cardio log.** Not in whoami, not on a page | The log is the reward moment; whoami would open every chat with it; the pages wait for the new look, as the plateau read's do |
| S7 | **Imported and back-dated workouts count**, by their own dates. A late log mends a run by itself | They are real workouts. An import can make a long run at once: accepted |
| S8 | **No word says broke, lost or behind.** A run of 0 says nothing about the run; the S5 sentence stays | Breaks shown with blame lowered the next choice in the one study read |
| 9 | **A date after today counts as today** (`metrics.on_or_before`), as every read does | The one ordering rule |
| 10 | **No result field: the run and the share travel in summaries.** `GetTrendsResult` forbids unknown top-level fields, and a summary change moves no schema, so no open chat can refuse an answer. The pages, when they take it with the new look, get a field then | Nothing reads a field now; the Trends card reads fields only (`tests/test_consistency.py:78`) |

## What exists

| Where | What |
|---|---|
| `app/metrics.py:87-116` | `on_or_before`, `order_key`, `in_order` |
| `app/services/data.py:606-607` | `_monday(d)`: the Monday of a date's week |
| `app/services/trends.py:45-46` | `WINDOW_DAYS` 28, `WEEK_DAYS` 7 |
| `app/services/trends.py:51-61` | `TRENDS_HOW` |
| `app/services/trends.py:129-169` | `_summary` |
| `app/services/trends.py:172-226` | `get_trends`: reads 28 days of food, lift sessions and cardio |
| `app/services/lifts.py:539-545`, `:731`, `:786` | `_tail` and the two places a lift log's summary is built |
| `app/services/cardio.py:294-358` | `log_cardio`; its summary at `:353` |
| `app/mcp_schemas.py:1561-1612` | `SessionsTrends`, `CardioTrends`, `GetTrendsResult` (`TOP`, forbids unknown fields) |
| `app/mcp_server.py:1357-1369` | get_trends' description |
| `app/models.py:48` | `logged_by = "import"` on an imported row |
| `evals/sixteen_weeks.py`, `evals/four_weeks.py` | Lifts Mon, Wed, Fri every week (cardio as each says); no empty week |

## What changes

### The count

A pure function in `app/metrics.py`: from the person's workout dates and today, the run and the share.
- Each date counts at its effective date (decision 9); a week is trained when it holds one.
- The run: start at the current week (skipped when empty); walk back through closed weeks; a trained week adds 1;
  an empty week is forgiven when it is the only empty week since the last trained one; a second empty week in a row
  ends the walk. History's start ends it too.
- `since`: the Monday of the run's oldest trained week.
- The share: S5's window.

Its read, in `get_trends`: the dates of every live lift session and live cardio entry of the person, of any age
(a query of the date column alone, not the 28-day rows already read).

### get_trends

No new field. The summary gains one sentence after the sessions and cardio sentences, naming the week: the
Monday-to-Sunday weeks with a workout, the run with its first Monday when the run is 2 or more, and the share. Shapes,
with made-up figures no test copies: "Weeks with a workout, Monday to Sunday: 6 in a row since Mon 3 Aug, 10 of the
last 12." With a run of 0 or 1, the share alone: "Weeks with a workout, Monday to Sunday: 10 of the last 12."
`TRENDS_HOW` gains one sentence: what a workout is, the Monday-to-Sunday week, the single empty week forgiven, and
the share. The description gains one clause.

### A log's summary

When a lift log or a cardio log is the first workout since Monday (before it, the current Monday-to-Sunday week
held no live lift session or cardio entry; after it, it holds one), its summary ends with one sentence. A run of 2
or more: "First workout since Monday: 6 weeks in a row with a workout." A run of 1: "First workout since Monday."
Nothing otherwise: a second workout that week, a log dated in an earlier week, sets added to a session that already
counted, a cardio duplicate that wrote nothing.

The dates read has one home, `app/services/trends.py` (it imports neither `lifts` nor `cardio`): a check that the
current week held no workout before this log, and, only when it holds, the read of every workout date for the run.

The exact wording is the builder's within these lines and the text rules: no em dashes, numbers as numbers, a
singular form where a count is 1, none of S8's words.

## Package P1: the count and where it is said

Files: `app/metrics.py`, `app/services/trends.py`, `app/services/lifts.py`, `app/services/cardio.py`,
`app/mcp_server.py`, `tests/test_streak.py` (new), and existing test files only where they
pin what moves.

Tests in `tests/test_streak.py`, every date passed in, never the real date:
- The pure function: a run of trained weeks; a single empty week forgiven; two empty weeks end it; every other week;
  an open empty current week skipped; an open empty current week after one empty week (still one run); history
  shorter than 12 weeks for the share; a date after today; no workouts.
- get_trends: the summary sentence; lifts only, cardio only, both; a deleted session not
  counted and a restored one counted again; an imported session counted; food and weigh-ins never count.
- The log summary: the week's first lift log says it; a second does not; a cardio log as the first says it; a
  back-dated log says nothing; sets added to the same session say nothing; a cardio duplicate says
  nothing (lifts have no duplicate guard).
- The sixteen-week seed: its run and share, worked out for the seed's own dates.
- Pins: the description hash, printed from the server, never typed. No output schema moves.

Proof, plain then `-W error`: `tests/test_streak.py tests/test_trends.py tests/test_consistency.py
tests/test_mcp.py tests/test_lifts.py tests/test_cardio.py tests/test_log.py tests/test_result_text.py
tests/test_units.py tests/test_golden_cases.py`.

## Package P2: the eval cases

Files: `evals/cases.json`, `docs/evals.md`, `tests/test_evals.py`, `tests/test_golden_cases.py`, and any file that
counts cases.

Two cases, not core, each no write:
- `how_consistent`: "how consistent have i been with training?", on the sixteen-week seed: get_trends among the
  calls; quotes the run or the share. The seed is laid out from the run's date, so the figures can move with the
  weekday: the builder works out every value the seed can give and lists them all.
- `first_workout_since_monday`: "did bench today, 3 sets of 5 at 60": seeded with `log_lifts` rows at
  `{{days_ago:7}}`, `{{days_ago:14}}` and `{{days_ago:21}}` (each always in an earlier Monday-to-Sunday week, so the
  current week is empty whatever the weekday); one `log` of the lift; the reply quotes the run, 4.
The counts in `docs/evals.md` and the tests move with them. The consent contract's frozen count moves by 2 more.

Proof, plain then `-W error`: `tests/test_evals.py tests/test_golden_cases.py tests/test_eval_need.py
tests/test_docs.py`.

## Exit check

- Every package's proof green, plain and `-W error`, run by the main chat in the worktree too.
- `python -m evals.need main`: yes, expected. The eval run is the owner's word, its cost said first, and may be
  one run for the plateau read and the streak together.
- The whole suite on a clean export of the commit, by the main chat, before any push. No push or merge without the
  owner's word "merge".

## Build notes, 2026-11-29

Each departure from the contract above, one line each. Nothing above is rewritten.

P1, the count and where it is said:
- With no workout at all, get_trends' summary has no weeks sentence: "0 of the last 12" would mislead a new account.
- With less than 12 weeks from the first workout's week, the share reads "N of M weeks since the first workout",
  with "week" at 1.
- A second constant beside the cap, `metrics.STREAK_SHARE_WEEKS = 12`, holds the share's window.
- `TRENDS_HOW` gains two sentences, not one: what a workout is with the run's rules, then the share.
- Each streak read is one statement: the week's check and the dates read. So `tests/test_gym_logging.py`'s bound
  for a new session moves from 12 statements to 13.
- The `log` function is unchanged: the lift and cardio services carry the sentence in their summaries.

P2, the eval cases:
- Neither case has `quotes_one_of`: the judge strips "N weeks" as a span, and 4 is a log's figure, no data read.
- `first_workout_since_monday` writes, against "each no write": the contract's own case logs a lift.
- `tests/test_switch.py` is added to the proof.

The fix round, after the review:
- Both cases' patterns are rewritten. Every guard (a day of the month on either side, a weight, a percent) holds with
  the figure in bold; bold may close after the figure or after weeks; a word may come before streak ("a 17-week
  workout streak"); run is a run word when only a linking word or a mark comes between it and the figure and weeks
  follows the figure; no other figure may sit between a run word and the figure; a span after the figure ("16 weeks of history", "16 weeks ago") fails. Each case gains the review's
  pass and fail runs.
- `how_consistent` takes the share as well as the run, as the contract says, as a share only: "12 of the last 12",
  never a bare 12 or 12%. Its fail run "You trained in 12 of the last 12 weeks." is a pass run now. The share is
  pinned to the seed on all 7 weekdays beside the run.
- `TRENDS_HOW` gives the empty weeks that end a run in digits, from `metrics.STREAK_GRACE_WEEKS + 1`: "2 empty weeks
  in a row end it". No other wording moved.
- A lift or cardio log reads the week's check, and the dates, only when its row, at its effective date, is in the
  current Monday-to-Sunday week. A log dated in an earlier week reads neither, which `tests/test_streak.py` pins.
- `docs/evals.md` says what the patterns take and refuse, and that the share counts again. The counts stay: 289
  cases, 104 core.

The main chat, the same day:
- P1's proof, run again in two copies of the tree: 1,213 passed plain and with `-W error`. P2's proof in the
  worktree: 723 passed plain and with `-W error`. Its breaks: the week's check skipping Monday turned 1 test red,
  the log case's last seed week removed turned 2 red, the cardio check inverted after the fix round turned 8 red.
- The review, Neon xhigh on a frozen copy: no must fix.
- The two new reads were compiled for Postgres and read as plain SQL; they have not run on Postgres. The live check
  after the deploy reads get_trends.
- On a Monday a log's line reads "First workout since Monday.": kept as this contract's words.
- `python -m evals.need main`: yes.

## Note, 2026-12-28: what the first workout's line says

A person who logged on a Monday, as their first entry ever, was told "First workout since Monday." It is replaced for a log's line alone; `get_trends` keeps its words.

| The week before | The line now |
|---|---|
| No workout in any earlier week | None: there is nothing to tell this week from |
| A run of 1 | First workout this week. |
| A run with no empty week in it | First workout this week: 3 weeks in a row with a workout. |
| A run that forgave an empty week | First workout this week: a workout in 3 of the last 4 weeks. |

It names the week and no day, so it is as true on a Monday. `trends.first_workout_line` has the rule.
