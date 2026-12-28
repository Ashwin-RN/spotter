# Time frames contract

**Goal: the body weight chart on Progress and the chart on a lift's page each take a time frame: 1W, 1M, 3M, 1Y or
All. The person picks one with a plain link. The page with no frame picked is today's page, unchanged.**

Read against `main` at `ef98a21`, 2026-12-03. Line numbers are from `ef98a21`: the builder reads each line again
on the tree it starts from.

## For the owner

| What | Today | After |
|---|---|---|
| Body weight on Progress | The last 28 days, always | Five links in the card's head: 1W, 1M, 3M, 1Y, All. 1M is the last 28 days and is the page as it opens |
| High, Latest and Low on that card | Of the last 28 days | Of the frame picked |
| A lift's chart on its page | Every session, always | The same five links under the chart. All is the page as it opens |
| Anything an assistant reads | | Nothing changes |

Pages only. No migration, no new package, no script, one deploy. No function, description, result, resource or
doc an assistant reads changes, so no eval case is added and no eval run is owed: `python -m evals.need main` is
run at the build and must print no.

## Decisions

The owner's, 2026-12-03: the frames and the two test edits ("okay on both fronts 1 and 2"). The frames were first
decided on 2026-11-16. The rest are the lead's picks, put to him the same day.

| # | Decision | Why |
|---|---|---|
| 1 | **The frames are 1W, 1M, 3M, 1Y and All**, in that order, with those labels | His decision |
| 2 | **Their days: 7, 28, 91, 365, and every entry.** Each frame ends on the page's today and starts its days less 1 before it, by effective date (`metrics.on_or_before`) | 28 keeps the opening page as it is. Rolling windows, as everywhere else in Spotter |
| 3 | **Body weight opens on 1M. A lift's chart opens on All** | Each is today's chart |
| 4 | **The address:** `/progress?weight=<f>#body-weight` and `/progress/<lift>?range=<f>#max-title`, `<f>` one of `1w`, `1m`, `3m`, `1y`, `all`. The default frame's link is the bare address with its fragment, no parameter | A name a card keeps later charts apart. The fragment brings the card back into view |
| 5 | **A value the page does not know is the default**: missing, empty, upper case, or any other word. With the parameter sent twice, Starlette's last value is read. The value is never written into the page | As `goal_kind` does for Goals |
| 6 | **The control is `nav.segments`**, the pill links Goals already has: five links, the current one `aria-current="true"`. No script. On Body weight it stands in the card's head in place of the "4 weeks" aside, with `aria-label="Time frame"`; the head may wrap. On a lift's page it is the chart card's last child | Its sizes and its day and night colours are already held by tests. This placement costs two test edits; its own row cost six (measured on an export) |
| 7 | **The control is drawn whenever the card has something to frame**: on Body weight when the account has a weigh-in in get_trends' reach (the card's `bw`), on a lift's page when the lift has a chart point at any time. A card with nothing at all draws none | An empty 28 days must not be a dead end when older weigh-ins exist |
| 8 | **High, Latest and Low follow the frame.** Trend stays the smoothed weight, as today | A year's chart beside a 28-day low reads wrong |
| 9 | **The smoothed line is worked out over every weigh-in on every frame**; the frame only picks which points draw | As `bodyweight_chart`'s `since` already does (tests/test_charts.py:207) |
| 10 | **No cap on dots.** Measured on an export: 365 daily weigh-ins draw a 43 KB chart, 1,095 draw 130 KB | A cap now would be a guess. Looked at again from the pages' sizes on live |
| 11 | **A lift's projection is not drawn on a frame shorter than the days from today to the goal's date.** The goal line stays on every frame. On All it is drawn as today | On 1W an 8-week projection squeezes the week's sessions into the chart's left edge |
| 12 | **The opening page draws exactly what it draws today**, apart from the control: the same reads, called the same way, the same words | It is what keeps the test edits at two |

> **Note, 2026-12-04.** Decision 6's look and place for the control are replaced by `drawn-chart-card.md`. The
> control keeps its markup, `nav.segments` with plain links and `aria-current="true"` on the frame drawn, and takes
> the drawn sticker chip. On both cards it now stands between the big figure and the chart. That contract's test
> edits replace the two of this one where they touch the same lines. "The page with no frame picked is today's page,
> unchanged" (the opening line) no longer holds for the look: both opening cards are redrawn by that
> contract. The reads and the numbers behind them are unchanged.

## What exists

| Where | What |
|---|---|
| `app/web.py:2844` | `_trend(user_id, today=None)`: `progress.bodyweight_view`'s `{bodyweight: chart or None}`. Spied by tests with exactly that call |
| `app/web.py:2862`, `:2932` | `progress_page`, `progress_lift_page` |
| `app/web.py:3162` | `goal_kind`: an unknown `kind` falls back to the first |
| `app/services/progress.py:414` | `lift_chart(lift_history, numbers, lift=None)`: every session |
| `app/services/progress.py:443` | `bodyweight_chart(weigh_ins, goals, today, since=None, exact=False)`: `since` picks the points drawn |
| `app/services/progress.py:468` | `bodyweight_view(user_id, today=None)`: 28 days, returns exactly `{"bodyweight": ...}` |
| `app/services/trends.py` | `_weight`: high, latest and low of a list of weigh-ins; `WINDOW_DAYS` 28 |
| `app/templates/progress.html:39-60` | The Body weight card: the head with "4 weeks", the chart or one of two lines by `bw.weigh_ins_28d`, the callouts |
| `app/templates/_parts.html:190` | `chart_card`, the lift page's chart card |
| `app/templates/goals.html:105`, `app/static/style.css` `.segments` | The pill links |
| `evals/need.py:45-46` | A string of 20 or more characters added, changed or removed under `app/**/*.py` says yes, except in `app/web.py`, `app/charts.py`, `app/templates/` and `app/static/`. Docstrings are exempt |

## What changes

- **The frame table** in `app/web.py`: each frame's key, label, days (none for All) and its words ("the last 7
  days", "the last 28 days", "the last 13 weeks", "the last year"). Numbers in those words go through
  `app.formatting`.
- **Body weight.** With the default frame the page calls `_trend(user.id, today)` exactly as today and words its
  card by `bw.weigh_ins_28d` as today. With another frame it calls a new read in `app/services/progress.py`
  that gives the chart for the frame (`bodyweight_chart` with `since`, or with none for All), the count of
  weigh-ins in the frame, and their high, latest and low by `trends._weight`'s rule. The page works out no figure.
  `bodyweight_view(user_id, today)` keeps its signature and its exact answer; for 28 days the new read's chart
  equals it.
- **Body weight's words in an empty frame.** None in the frame: "No weigh-ins in the last 7 days." (the frame's
  words; All cannot be empty when the control is drawn). One: "One weigh-in in the last 7 days. The chart starts
  from the second one." The count is the service's.
- **A lift.** `lift_chart` gains a `since`, with `bodyweight_chart`'s rule. The page reads the lift's history once,
  as today (tests/test_hardening.py:793), and filters its points. No point in the frame: "No sessions in the last
  7 days." in the card, with the control still drawn. The figure above the chart is unchanged.
- **The control**, as decision 6, in `progress.html`, `progress_lift.html` and `_parts.html` (`chart_card` takes
  one more optional argument). In `style.css`, at most the rule that lets the Body weight card's head wrap.
- **Words** go in `app/web.py` or the templates only. `app/services/progress.py` gains no string of 20 or more
  characters outside docstrings. `app/charts.py`, `app/links.py`, every `mcp_*` module, `docs/can-and-cant.md`
  and `evals/` are not touched.

## Test edits

The owner's yes, 2026-12-03, to these two and no other. Measured on an export of `ef98a21` with the control drawn
in the templates: 19 page test files, 2,850 passed, these two red (a third was red only because the trial drew
the control on an empty card, which decision 7 rules out).

| Test | Now | Becomes |
|---|---|---|
| `tests/test_web.py:6388-6389`, `test_the_body_weight_card_on_the_fixed_day` | `(("h2",), "body-weight-title", "Body weight"), (("span", "aside"), None, "4 weeks")]` | The h2 as now, then the `nav.segments`, with a check, as tight, of its five labels in order, each link's address and the one `aria-current` on 1M |
| `tests/test_web.py:7119-7120`, `test_the_lift_page_on_the_fixed_day` | `[("h2", "card-label", "tile-max"), ("p", "card-sub"), ("p", "figure"), ("svg", "chart")]` | The same four, then `("nav", "segments")` |

Any other existing test that goes red is a fault in the build, or is brought to the owner with its output. It is
not edited.

## New tests

In a new `tests/test_time_frames.py`, on the pinned clock, never the real date:

- The opening page: for an account with weigh-ins and lifts, `/progress` and `/progress/<lift>` with no parameter
  draw the same chart as before this item (the same points and words), and `_trend` is called once as
  `(user_id, today)`.
- Each frame on Progress: the five links, their addresses, the one current; the drawn weigh-ins are those whose
  effective date is in the frame; the smoothed values equal All's.
- Unknown, empty, upper-case and repeated values: the default page, 200, the value nowhere in the page.
- An empty frame with older weigh-ins, and one weigh-in in the frame: the words, from the service's count; the
  control still drawn. An account with no weigh-in: no control.
- High, Latest and Low equal the service's for the frame.
- A weigh-in dated after today counts as today's in every frame.
- An lb account: every frame in lb.
- The new read's chart for 28 days equals `bodyweight_view`'s.
- A lift: each frame's points, the empty words, one session, the projection rule (decision 11), the history read
  once.
- A 365-day chart and an All chart of 3 years parse and stay inside the canvas.
- HEAD on `/progress?weight=1y` answers as GET and writes nothing.

## Package and exit

One package, one builder: `app/web.py`, `app/services/progress.py`, `app/templates/progress.html`,
`app/templates/progress_lift.html`, `app/templates/_parts.html`, `app/static/style.css`, `tests/test_web.py`
(the two edits), `tests/test_time_frames.py`.

Exit:

- Every test file that reads these pages or reads, plain and with `-W error`, green.
- `python -m evals.need main` prints no.
- A look at both cards at 320 and 390 px, day and night, shown to the owner.
- The review on a frozen copy, one fix round.
- The whole suite once on a clean export of the exact commit.
- The four live checks after the deploy.

## Later items

Each its own, none decided here: frames on calories a day (a year of days needs a bar a week, a new figure); the
rate a week for each frame; dragging across a chart (the first page script); a fade under reduced motion;
measurements, cardio pace and a target's own page.

**28 December 2026.** Decisions 8 and 9 no longer hold: nothing on the page is smoothed. The large figure is the latest weigh-in on every frame. 1W, 1M and 3M draw the weigh-ins themselves, and 1Y and All one point a week, the plain average of its weigh-ins (`body.line`; `signed-in-look.md`, decision 14).
