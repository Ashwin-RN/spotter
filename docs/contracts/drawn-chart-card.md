# Drawn chart card contract

**Goal: the body weight card on Progress and the chart card on a lift's page take the drawn look: the sticker
chip for the time frame, the chart on graph paper with a blue line and red points, and the slider at rest on the
latest point. Body weight shows its latest weigh-in big, and High, Low and Trend as three plain figures under
the chart.**

Read against `time-frames` at `58fd978`, 2026-12-04, before that branch is merged. Line numbers are from
`58fd978`: the builder reads each line again on the tree it starts from. Measured on an export of `58fd978` with
this design built in full as a mutation: 44 test files that read these pages, the charts or the stylesheet, run
whole.

**28 December 2026:** the body weight card on Progress is drawn by [signed-in-look](signed-in-look.md) now. A lift's page keeps this card.

## For the owner

| What | Today (`58fd978`) | After |
|---|---|---|
| The time frame control on both cards | `nav.segments` pills: Body weight in the card's head, a lift's under its chart | The drawn sticker chip, between the big figure and the chart on both cards |
| Body weight's top | The title, the control | The title, then the latest weigh-in big with its date small beside it |
| Body weight's figures | Four boxes beside the chart on a laptop: High, Latest, Trend (boxed), Low | Three plain figures under the chart at every width: High, Low, Trend ("Smoothed") |
| Both charts | Grey lines and dots, black line | Graph paper under the plot, lined up with the keys, pencil keys, a blue line, red points, the latest larger, a dashed blue goal with its words |
| The slider | None | At rest only: a thin line at the latest point and its read-out, "80.2 kg, Thu 3 Dec" |
| Body weight's legend | Grey and black keys | The chart's red point, blue line, dashed blue goal |
| Today's charts, the sheets, Goals | | Unchanged: step two, a later item |
| Anything an assistant reads | | Nothing changes |

Pages only. No migration, no new package, no script, one deploy. `python -m evals.need main` was run on the
mutation and printed `evals needed: no`.

## Decisions

The owner's decisions of 2026-12-04, and how each is built where the tests decide the way.

| # | Decision | Why, or what the tests force |
|---|---|---|
| 1 | **Scope: the two framed cards.** Body weight on Progress (`#bodyweight-chart`) and a lift's chart (`#progress-chart`). Every chart rule is keyed on those two ids; the shared `svg.chart` rules keep their values for every other chart | His decision. Today's cards, the sheets and Goals are step two |
| 2 | **The control is the drawn sticker chip, markup unchanged.** `nav.segments aria-label="Time frame"`, plain links, the current one `aria-current="true"`. The look is CSS scoped to `.bw-card .segments a` and `.chart-card .segments a`: 1.5 px outline in `--line-strong`, corners `6px 10px 7px 9px`, 44 px tall and at least 44 px wide, `--surface` fill and `--text` words. The picked one: `--tab-on` fill, `--on-primary` words, a tick drawn by `::before` (two 2 px borders, 9 by 5 px, turned 45 degrees) with a 4 px gap, and `box-shadow: 2px 2px 0 var(--chip-shadow)`: a new token, `#14120f` by day and clear (`#00000000`) at night, so the chip has no shadow on the night card | The markup is pinned attribute for attribute (tests/test_time_frames.py:96-99). `.chip` and `.chips` are Today's hero pills (style.css:405-442), so the mock's class names are not carried |
| 3 | **Its padding: 0 8px with a 4 px gap below a 370 px screen; 0 14px with an 8 px gap from 370 px**, by `@media (min-width: 370px)` | His word: tighter chips on narrow phones so five fit one row. The 370 px is worked out, then seen in a browser on the reference build at 320, 360, 390 and 430 px: one row at each. A card on a phone holds the screen less 72 px. The widest 14 px row, 1W picked, works out at 297 px from the measured word widths (tests/test_time_frames.py:596-598) plus 1 px for the 1.5 px border and 13 px for the tick: it needs a 298 px card, a 370 px screen. At 320 px the widest 8 px row is 246 of 248 px: one row, 2 px to spare |
| 4 | **Graph paper drawn by the chart, under the plot only.** `app/charts.py` writes one `<path class="paper">` before the keys on both framed charts: a row line on every key and evenly between keys (a square is at most 40 units tall: the gap between keys, halved until it fits), and columns of the nearest width that fills the plot from its left edge to its right exactly, so no square is cut. Stroke `--paper` at 1 px, not scaled with the chart (`vector-effect: non-scaling-stroke`), no fill. `--paper` is `#c5d3e6` by day (set by eye) and `#77747038` at night. The svg has no outline, no background and no padding of its own (a lift's keeps the chart card's shared 10 px above it, decision 12): the keys' words, the dates and the read-out stand beside the paper on the card | His word 2026-12-04: the background squares "are a mess" (a fixed pattern behind the whole chart, cut at its edges, out of line with the keys); on the redrawn paper: "much better". One path, not lines: the ink baseline is `line.grid:first-of-type` |
| 5 | **Three new colour tokens**: `--point` (`#d92b26` by day, `#ff8d83` at night), `--paper` (decision 4), `--chip-shadow` (`#14120f` by day, `#00000000` at night) | The red is his; day `#d92b26` has no token today. Each token is in the two token tables (two test edits, whatever the count) |
| 6 | **Colours from tokens that exist**: the line and the goal line `--fill` (`#315de2`, `#4169e1`), the goal's words `--today` (`#315de2`, `#91b3ff`), the keys `--text-3` at .28 opacity with the lowest key in `--text` at 1.2 px, the axis words `--text-3` as today | Pencil grey is `--text-3`: `#5c574e` by day, against the mock's `#5a5f6e`. A fourth token would cost no further test edit; left out as not decided |
| 7 | **The latest point larger.** A lift's latest is already `dot is-latest` at r 4 against r 3. Body weight's latest weigh-in becomes `dot weigh-in is-latest` at r 4; the others stay r 3. Every circle keeps its title | A circle with no title breaks 25 cases (measured): the tests read every circle's title |
| 8 | **The slider at rest**, drawn by `app/charts.py` on both charts at the latest point, wherever it stands (with a dated lift goal the plot runs on past it): a `<line class="scrub">` from just under the read-out down to the lowest key, then the read-out, `<text class="readout">`, "80.2 kg, Thu 3 Dec": the latest point's value through `formatting.show` and its date through `formatting.day`. Its words are centred over the line where they fit, held between the plot's left edge (so they never meet the tick labels) and a line 8 units inside the canvas's right edge, in the band above the plot (baseline 8 units above the plot's top; both plots' tops are at 30 units, so the words clear the outline). The words are anchored where they were held: `readout mid` at the line's x when centred, `readout end` at the box's right edge when held at the right, plain `readout` at its left edge when held at the left, so the smaller text of a laptop stays by the line | A `line`, no new circle (decision 7). Text in an SVG is held inside the canvas and apart from every other label (`texts_inside_and_apart`, tests/test_charts.py:292) |
| 8a | **In lb the read-out has two places where the weigh-in's own format has them** ("177.05 lb", probed): the value goes through `formatting.show(..., "weigh_in")`, as the callouts do today | The same figure the page already shows for that weigh-in. Against "no needless decimals": put to the owner, not changed here |
| 9 | **The read-out is ink text with a paper halo** (`fill: var(--text)`, `stroke: var(--surface)`, `stroke-width: .3em`, `paint-order: stroke`), 600 weight, at the axis size | The mock's ink pill is an HTML box placed with `style=`, which the page policy refuses. An SVG box would be sized in chart units and stay phone-sized where the laptop shrinks the text (the lift chart's text is 7.25 units there). A departure from the drawing, for his eye |
| 10 | **The goal's words end 8 units short of the slider's line**, above the goal line. Where they would pass the plot's left edge they start 8 units past the line instead; with no room there either, they end at the plot's right edge. Where they would meet the read-out or its paper edge (a goal on the top key) they go under the goal line | His "ending 8 px short". The fallbacks keep every label inside and apart (probed: a dated goal with the latest session at the left edge, a goal on the top key, lb) |
| 11 | **Body weight, layout 1.** The head holds the h2 alone (the "4 weeks" aside stays for an account with no weigh-in). Then `p.figure`: the latest weigh-in, `span.tile-value` in Plex Mono 600 at 44 px with its unit, and `span.when` with its date at 13 px in `--text-3`. The unit is Plex Sans at 15 px, and the no-break space before it is drawn narrow (`word-spacing: -.42em` on the figure, 0 on the unit). In the three figures under the chart the unit and the small line are Plex Sans. Then the control, then `div.bw-wrap` with the chart (or the words in its place) and `dl.callouts`: High, Low, Trend in that order, three plain figures in a row (Plex Mono 600 at 16 px, no box, no fill). Trend's small line stays "Smoothed". With no weigh-in in the frame there is no big figure, and Trend stands alone, as today | His layout 1. The big figure is `w.latest`, the read the Latest callout showed, so it follows the frame as before. Trend keeps its `is-key` class with no box: dropping the class costs more test sites (not counted) |
| 12 | **A lift's card keeps its title "Estimated max" and its line "Worked out from your sets, not a tested max"**. The figure stays the estimated max now, Plex Mono 600 at 52 px, with "kg" after it; the control moves between the figure and the chart, 12 px under the figure and 24 px over the chart (14 px of its own margin and the 10 px the chart card's shared chart rule already keeps above a chart); the unit as on body weight; no figures row | The title already says "estimated max": the drawing's "kg estimated max" would say it twice, and the unit words cost one more test site. The figure (the recent best) and the read-out (the latest session) are different figures and may differ: the read-out names its date |
| 13 | **On a laptop the body weight chart widens**: the callouts column goes, the figures sit under the chart, the chart's cap is 600 px with its text at 8.4 units, its line 1.8 | Text on a chart shows at 11 to 14 px at every width (tests/test_css.py:893): the body weight card holds 476 to 607 px from 960 px, so 8.4 units capped at 600 px gives 11.1 to 14 px. On a phone the 336 px cap stays: from about 409 to 959 px the outlined chart is narrower than its card, and both framed charts sit at the card's left edge (`margin-left: 0`), not centred. Tablet sizing is a later item |
| 14 | **The legend keys in the chart's colours, on the body weight card only**: the weigh-in key a red dot (`--point` fill), the trend a 3 px blue bar, the goal a dashed blue bar (`repeating-linear-gradient`, 6 on, 5 off). Goals' keys stay | Drawn as fills, not borders: a blue border is not an allowed edge on the page's surfaces (tests/test_css.py:1386) |
| 15 | **No rate line. "Goal" capitalised. Real dates at both ends** | His decisions |
| 16 | **No script.** Dragging is the next item, its own contract | His decision |
| 17 | **No cap on points.** Measured on the mutation: 365 daily weigh-ins draw 42 KB, 1,095 draw 128 KB | As the time-frames contract, decision 10 |

## What exists

| Where | What |
|---|---|
| `app/charts.py:239`, `:319` | `chart_svg`, `bodyweight_svg`: grid, end dates, goal line and its words ending at the plot's right edge, dots with titles, the series |
| `app/charts.py:190`, `:197` | `_grid`, `_box`: the label rules the new helpers follow |
| `app/templates/progress.html:33-77` | The Body weight card: head with the control, `bw-wrap` with the chart and four callouts, legend, small line |
| `app/templates/_parts.html:187-207` | `frame_links`, `chart_card` (the control drawn last) |
| `app/static/style.css:15-39`, `:62-88` | The day and night tokens |
| `app/static/style.css:351-354` | The two cards' tight control rules (time-frames) |
| `app/static/style.css:637-671` | The legend and its keys, shared with Goals |
| `app/static/style.css:690-729` | The chart rules |
| `app/static/style.css:1064-1071`, `:1354-1355` | The callouts, and the laptop column beside the chart |
| `app/static/style.css:1334-1338` | The laptop caps and text sizes of the two charts |

## What changes

- **`app/charts.py`.** Five helpers after `_points` (line 224): `_box_of` (a label's box at the axis size), `_apart`,
  `_readout` (the read-out's box, decision 8), `_rest` (the line and the read-out), `_goal_words` (decision 10),
  and `READOUT_GAP = 8`. `chart_svg` and `bodyweight_svg` draw the goal's words through `_goal_words` and the
  slider through `_rest`; body weight's last dot takes `is-latest` at r 4. The module docstring names the slider.
  No other chart changes.
- **`app/templates/progress.html`**: the card as decision 11, and its comment.
- **`app/templates/_parts.html`**: `chart_card` draws `frame_links` after the figure, before the chart or the
  empty frame's words; with no chart and no empty frame, last as today. Its comment.
- **`app/static/style.css`**: the three tokens; the chip (decisions 2 and 3); the slider's two rules; the paper,
  colours and keys of the two charts (decisions 4, 6, 7); the legend keys (decision 14); the big figures and the
  three figures; the laptop rules (decision 13). The callouts' box rules and the laptop column are removed.
- **Words**: none new beyond the read-out, which is figures and a date. `app/services/`, `app/web.py`, every
  `mcp_*` module, `docs/can-and-cant.md` and `evals/` are not touched.

The reference mutation, app files and test files marked apart, is kept with the build's brief. It is a reference,
not the build.

## Packages

| Package | Files | Runs |
|---|---|---|
| A, the chart | `app/charts.py`, `tests/test_charts.py` (site 9), a new `tests/test_drawn_chart.py` | test_charts, test_units_pages, test_time_frames, test_drawn_chart |
| B, the card and the look | `app/templates/progress.html`, `app/templates/_parts.html`, `app/static/style.css`, `tests/test_css.py`, `tests/test_web.py`, `tests/test_time_frames.py`, `tests/test_consistency.py`, a new `tests/test_drawn_card.py` | test_css, test_web, test_time_frames, test_consistency, test_page_rules, test_drawn_card |

The files are disjoint. The class names A draws (`scrub`, `readout`, `is-latest` on a weigh-in) are fixed here,
so B styles them without waiting. B's page runs read A's charts: A is built first, B on top of it. Measured: A alone on `58fd978` (`app/charts.py` and its one test edit, every other file as at `58fd978`) keeps
test_charts, test_units_pages, test_time_frames, test_css, test_web and test_consistency green, 1,186 passed: A
leaves no red for B to clear.

## Test edits

Measured: with the design built and no test edited, 45 cases red in 5 of the 44 files (test_web 14,
test_time_frames 16, test_css 13, test_consistency 2); 5,690 passed. After the edits below, all 44 files are
green plain and with `-W error`. 29 sites: 27 forced by a red test, 2 added to pin the new look as tightly as the
old (rows 9 and 21). No edit loosens a pin. The exact text of each is the appendix.

| # | File:line at 58fd978 | Test or helper | Why it changes | Strength |
|---|---|---|---|---|
| 1 | tests/test_css.py:192 | `TOKENS` | Three new day tokens: `--point`, `--paper`, `--chip-shadow` | Same (exact table) |
| 2 | tests/test_css.py:200 | `NIGHT_TOKENS` | The same three at night | Same (exact table) |
| 3 | tests/test_css.py:610 | `test_one_breakpoint_at_960_and_tables_stack_below_720` | The chip's width switch, `@media (min-width: 370px)` | Same (exact set) |
| 4 | tests/test_css.py:795-796, 842 | `Layout` | No callouts column beside the body weight chart on a laptop. Asserts the old column rule is gone | Stronger |
| 5 | tests/test_css.py:901 | `NAMED_CAPS` | The body weight chart's laptop cap, 386 to 600 px | Same |
| 6 | tests/test_css.py:1007 | `PLACED` | The same cap, by the cascade | Same |
| 7 | (none) | `test_the_card_is_a_sticker_with_a_rough_cut` | Not edited: the chip's shadow has its own token, `--chip-shadow`, so the list of rules that carry `--shadow` stays the cards alone | Unchanged |
| 8 | tests/test_css.py:1397 | `test_a_shadow_that_is_not_a_ring_is_only_the_cards` | The picked chip's offset shadow, by its own token `--chip-shadow` | Same (exact list) |
| 9 | tests/test_charts.py:271 | `BOLD` | The read-out is drawn at 600: the overlap check measures it bold | Stronger |
| 10 | tests/test_consistency.py:126 | `test_the_body_weight_card_and_chart_hold_the_same_figures` | Latest's value and date now stand in the big figure | Same |
| 11 | tests/test_time_frames.py:27-28 | import | `figure_of` | Same |
| 12 | tests/test_time_frames.py:156-157 | `test_the_opening_progress_page_draws_the_chart_it_drew_before` | Three figures; Latest moved to the big figure | Same |
| 13 | tests/test_time_frames.py:237-238, 245-248 | `test_high_latest_and_low_follow_the_frame` | Same | Same |
| 14 | tests/test_time_frames.py:293 | `test_an_empty_frame_with_older_weigh_ins_says_so_and_keeps_the_control` | The figure and the control now stand before the wrap | Same: the wrap by its class, and the card's full order pinned in the test |
| 15 | tests/test_time_frames.py:307 | `test_one_weigh_in_in_the_frame_says_the_chart_starts_from_the_second` | Same | Same: the wrap by its class, and the card's full order pinned in the test |
| 16 | tests/test_time_frames.py:316 | `test_all_with_one_weigh_in_names_no_frame` | Same | Same: the wrap by its class, and the card's full order pinned in the test |
| 17 | tests/test_time_frames.py:333 | `test_all_with_every_weigh_in_gone_before_its_read_says_none_yet` | Same | Same: the wrap by its class, and the card's full order pinned in the test |
| 18 | tests/test_time_frames.py:377 | `test_a_weigh_in_dated_after_today_counts_as_todays_in_every_frame` | Latest moved to the big figure | Same |
| 19 | tests/test_time_frames.py:415 | `test_each_lift_frame_draws_the_sessions_of_its_days` | The control between the figure and the chart | Same (three in order, was two) |
| 20 | tests/test_time_frames.py:433-434 | `test_a_lift_frame_with_no_session_says_so_and_keeps_the_figure_and_the_control` | Same | Same |
| 21 | tests/test_time_frames.py:598, 607 | `test_the_two_frame_controls_fit_one_row_at_320_px_and_goals_keep_theirs` | The drawn chip's widths: the 1.5 px border, the tick, both padding steps, every one picked | Stronger |
| 22 | tests/test_web.py:1708-1709 | `test_progress_shows_each_lift_and_the_body_weight_trend` | Latest moved to the big figure | Same |
| 23 | tests/test_web.py:1755-1758, 1767 | `figure_of`, `expected_figure` (new helpers), `expected_callouts` | Three figures; the latest from the read, as before | Same |
| 24 | tests/test_web.py:1789-1795 | `test_body_weight_with_one_weigh_in_in_the_28_days_waits_for_the_second` | Three figures and the big figure | Same |
| 25 | tests/test_web.py:6380-6409 | `test_the_body_weight_card_on_the_fixed_day` | The card's new order, the head with its h2 alone, the figure, the control, three figures | Same |
| 26 | tests/test_web.py:6437-6464 | `test_the_body_weight_card_in_each_state` | Each state's order, three figures, the big figure from the read | Same, and the big figure added |
| 27 | tests/test_web.py:6516-6530 | `test_a_weigh_in_dated_after_today_is_the_cards_one_weigh_in_under_its_own_date` | Latest moved to the big figure | Same |
| 28 | tests/test_web.py:6548-6549 | `test_the_card_reads_the_persons_own_date_not_the_utc_date` | Same | Same |
| 29 | tests/test_web.py:7058, 7127, 7130 | `test_with_weigh_ins_in_the_28_days_and_no_chart_nothing_stands_in_the_charts_place`, `test_the_lift_page_on_the_fixed_day` | The wrap by its class, with the card's full order pinned; the lift card's order | Same |
| 30 | tests/test_web.py:7598-7608 | `test_high_latest_and_low_each_show_their_own_weigh_in` | Latest moved to the big figure | Same |

Any other existing test that goes red is a fault in the build, or is brought to the owner with its output. It is
not edited.

## New tests

On the pinned clock, never the real date. In `tests/test_drawn_chart.py` (package A):

- `test_the_read_out_names_the_latest_point`: on both charts, the read-out's words are the latest point's
  `formatting.show` and `formatting.day`; its line's x is the latest dot's cx; one read-out, one line.
- `test_the_read_out_stays_at_the_latest_session_with_a_dated_goal`: a lift with a goal 300 days out and its
  latest session near the left edge: the read-out at the latest session, inside the canvas, from the plot's left
  edge on; the goal's words start 8 units past the line.
- `test_a_goal_on_the_top_key_goes_under_its_line`: body weight and a lift with the goal on the top key: the goal's
  words below the goal line, apart from the read-out.
- `test_the_goal_words_end_eight_short_of_the_line`: with room, the words end-anchored at the line's x less 8.
- `test_the_latest_weigh_in_is_the_larger_dot`: body weight's last circle is `dot weigh-in is-latest` at r 4, the
  others r 3, every circle titled.
- `test_365_and_1095_points_stay_inside_and_keep_one_read_out`: 365 and 1,095 daily weigh-ins parse, stay inside
  the canvas, one read-out. No size bound: decision 17.
- `test_in_lb_the_read_out_is_in_lb`: an lb account's read-out in lb, no kg anywhere in the chart.

In `tests/test_drawn_card.py` (package B):

- `test_the_big_figure_the_read_out_and_the_desc_agree`: on every frame, the big figure's value and date equal the
  read-out's and the desc's Latest.
- `test_five_chips_fit_one_row_at_320`: the widths model of site 21 at 320 px, both cards, each frame picked.
- `test_the_chip_switches_at_370`: the 370 px rule holds 0 14px and 8 px; nothing else in that block.
- `test_the_paper_is_drawn_by_the_chart`: each framed chart holds one `path.paper` before its keys; every key's y
  is a row of it; its first and last columns are the plot's left and right edges and its columns are evenly
  spaced; a square is at most 40 units tall; no other chart has one. The stylesheet strokes it in `--paper`, and
  the two framed charts carry no border and no background image.
- `test_only_the_two_framed_charts_take_the_drawn_look`: every new chart rule names `#bodyweight-chart` or
  `#progress-chart`, or the slider's own classes; the shared `svg.chart` values are as at `58fd978`.
- `test_the_body_weight_legend_takes_the_charts_colours_and_goals_keep_theirs`.
- `test_the_lift_card_keeps_its_title_and_line`.
- `test_the_three_figures_are_plain`: no fill, border or radius on the callouts.

## Eval note

No function, description, result, resource or doc an assistant reads changes. `python -m evals.need main`, run on
the mutation (a git base commit of `58fd978`, the design on a branch), printed `evals needed: no`. It is run again
at the build and must print no. No eval case is added.

## Package and exit

Exit:

- Every test file each package touches, plain and with `-W error`, green.
- `python -m evals.need main` prints no.
- A look at both cards at 320, 390, 768 and 1280 px, day and night, beside the drawing, shown to the owner before
  the review. The 768 px look shows the phone cap's outline narrower than the card (decision 13).
- The review on a frozen copy, one fix round.
- The whole suite once on a clean export of the exact commit.
- The four live checks after the deploy.

## Later items

Each its own, none decided here:

- **Dragging**, the next item: the first page script (`script_findings`, tests/test_page_rules.py:140-148, allows
  only time-zone.js: one edit site, 9 cases measured), a versioned script address, a keyboard path, reduced
  motion, the read-out moving with the pointer.
- **Step two**: Today's two chart cards, the Weight and Calories sheets and Goals take the drawn look.
- **A rate a week for each frame**: a new figure in the services, its rule and its words his.
- Pencil grey as its own token, if he wants the mock's `#5a5f6e`.

## Appendix: the exact text of each test edit

The diff of `tests/` against `58fd978`, whole. A minus line is the text today, a plus line the new text.

```diff
diff --git a/tests/test_charts.py b/tests/test_charts.py
index 33b5149..09687d1 100644
--- a/tests/test_charts.py
+++ b/tests/test_charts.py
@@ -268,7 +268,7 @@ def em(ch: str) -> float:
     kind = ("digit" if ch.isdigit() else "narrow" if ch in " ,.:;'-" else
             "upper" if ch.isupper() else "lower")
     return EMS[kind]
-BOLD = {"value", "goal-label", "today-label", "is-today"}
+BOLD = {"value", "goal-label", "today-label", "is-today", "readout"}
 
 
 def test_the_width_estimate_is_on_the_wide_side_for_m_and_w():
diff --git a/tests/test_consistency.py b/tests/test_consistency.py
index a50d7b2..8bb6fef 100644
--- a/tests/test_consistency.py
+++ b/tests/test_consistency.py
@@ -123,7 +123,7 @@ def test_the_body_weight_card_and_chart_hold_the_same_figures(client, account):
     page = client.get("/progress").text
     card = body_weight_card(page)
     latest = trends["bodyweight"]["series"][-1]
-    callout = text_of(re.search(r"<div><dt>Latest</dt><dd>(.*?)</dd></div>", card, re.S).group(1))
+    callout = text_of(re.search(r'<p class="figure">(.*?)</p>', card, re.S).group(1))  # the big figure
     figure(callout, latest["kg"], "weigh_in")  # a weigh-in, as entered: the Trends row is the derived figure
     assert holds(callout, day(latest["date"], trends["today"]))
     trend = text_of(re.search(r'<div class="is-key"><dt>Trend</dt><dd>(.*?)</dd></div>', card, re.S).group(1))
diff --git a/tests/test_css.py b/tests/test_css.py
index b380659..fbdbb68 100644
--- a/tests/test_css.py
+++ b/tests/test_css.py
@@ -190,6 +190,7 @@ TOKENS = {
     "--on-primary": "#14120f", "--up": "#1f3fa8", "--today": "#315de2", "--warn": "#b4201c", "--err": "#b4201c",
     "--primary": "#ffc400", "--primary-hover": "#ffd23f", "--tab-on": "#ffc400", "--on-err": "#ffffff",
     "--link": "#1f3fa8", "--fill": "#315de2", "--dot": "#e8dbc1", "--shadow": "#14120f",
+    "--point": "#d92b26", "--paper": "#c5d3e6", "--chip-shadow": "#14120f",
 }
 NIGHT_TOKENS = {
     "--bg": "#101010", "--surface": "#1b1a19", "--surface-hover": "#222120", "--raised": "#292726",
@@ -198,6 +199,7 @@ NIGHT_TOKENS = {
     "--on-primary": "#000000", "--up": "#91b3ff", "--today": "#91b3ff", "--warn": "#ff8d83", "--err": "#ff8d83",
     "--primary": "#c4c2bf", "--primary-hover": "#d4d2cf", "--tab-on": "#a7a5a2", "--on-err": "#000000",
     "--link": "#91b3ff", "--fill": "#4169e1", "--dot": "#252322", "--shadow": "#101010",
+    "--point": "#ff8d83", "--paper": "#77747038", "--chip-shadow": "#00000000",
 }
 DARK = "@media (prefers-color-scheme: dark)"
 HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
@@ -607,7 +609,7 @@ def test_each_icon_answers_from_static(client, name):
 
 def test_one_breakpoint_at_960_and_tables_stack_below_720(css):
     widths = set(re.findall(r"@media[^{]*?\((?:min|max)-width:[^)]*\)", css.text))
-    assert widths == {"@media (min-width: 960px)", "@media (max-width: 719.98px)"}
+    assert widths == {"@media (min-width: 960px)", "@media (max-width: 719.98px)", "@media (min-width: 370px)"}
 
 
 def test_row_tables_stack_below_720(css):
@@ -792,8 +794,8 @@ class Layout:
         self.card_pad = self._var(css.value(".chart-card", "padding"))
         self.pair_gap = self._var(css.value(".pair", "gap"))
         self.pair_gap_l = self._var(css.value(".pair", "gap"), laptop=True)
-        self.callouts = _px(css.value(".bw-wrap", "grid-template-columns", (LAPTOP,)).split()[-1])
-        self.bw_gap = _px(css.value(".bw-wrap", "gap"))
+        # The figures sit under the body weight chart at every width (drawn-chart-card.md): no column beside it.
+        assert not [r for r in css.find(".bw-wrap", (LAPTOP,)) if r.get("grid-template-columns")]
         self.goal_pad = _px(css.value("li.goal", "padding", (LAPTOP,)))
         self.goal_col_gap = _px(css.value("li.goal", "column-gap", (LAPTOP,)))
         frs = [float(f) for f in re.findall(r"([\d.]+)fr", css.value("li.goal", "grid-template-columns", (LAPTOP,)))]
@@ -839,7 +841,7 @@ class Layout:
                 return (v - 2 * self.gutter - self.pair_gap) / 2 - 2 * self.card_pad
             return v - 2 * self.gutter - 2 * self.pad
         if chart == "body weight":
-            return self.span(self.spans[".progress .bw-card"], v) - 2 * self.pad - self.callouts - self.bw_gap
+            return self.span(self.spans[".progress .bw-card"], v) - 2 * self.pad
         if chart == "lift":
             return self.span(self.spans[".lift-page .chart-card"], v) - 2 * self.card_pad
         if chart == "goal":
@@ -898,7 +900,7 @@ def test_chart_text_shows_at_11_to_14_px_at_every_width(css, chart):
 
 PHONE_CAPS = {"svg": "100%", "svg.chart": "336px", "svg.chart.small": "149px"}  # with the reset img, svg
 # The six named contexts: each sets its own cap from 960 px up (the sheet's is none: 560 px at most).
-NAMED_CAPS = {"#bodyweight-chart": "386px", "#progress-chart": "690px", "li.goal svg.chart": "373px",
+NAMED_CAPS = {"#bodyweight-chart": "600px", "#progress-chart": "690px", "li.goal svg.chart": "373px",
               "#chart-pace": "403px", ".glance svg.chart.small": "261px", ".sheet svg.chart": "none"}
 
 
@@ -1004,7 +1006,7 @@ PLACED = {
     "a goal chart": ([_el("li", "goal"), _el("svg", "chart")], ("336px", "373px")),
     "the body weight chart": ([_el("main", "page", "progress"), _el("section", "card", "bw-card", id_="body-weight"),
                                _el("div", "bw-wrap"), _el("svg", "chart", id_="bodyweight-chart")],
-                              ("336px", "386px")),
+                              ("336px", "600px")),
     "a Progress sheet's chart": ([_el("main", "page", "progress"), _el("div", "glance"), _el("div", "sheet"),
                                   _el("div", "panel"), _el("svg", "chart")], ("336px", "none")),
     "the lift chart": ([_el("div", "chart-card"), _el("svg", "chart", id_="progress-chart")], ("336px", "690px")),
@@ -1394,7 +1396,8 @@ def test_every_edge_sits_on_its_fill_as_an_allowed_pair(css):
 def test_a_shadow_that_is_not_a_ring_is_only_the_cards(css):
     offsets = [(r.selector, t) for r in css.rules for p, v, _ in r.decls if p == "box-shadow"
                for ring, t in _layers(v) if not ring]
-    assert offsets == [(".card, li.goal", "--shadow")]
+    assert offsets == [(".card, li.goal", "--shadow"), ('.bw-card .segments a[aria-current="true"], '
+                                                        '.chart-card .segments a[aria-current="true"]', "--chip-shadow")]
 
 
 EDGE_PROBES = {
diff --git a/tests/test_time_frames.py b/tests/test_time_frames.py
index 14e047a..1bc9893 100644
--- a/tests/test_time_frames.py
+++ b/tests/test_time_frames.py
@@ -24,8 +24,8 @@ from .test_head_writes import every_row
 from .test_pages_text import entered_notes, entered_text, names_of, page_findings, step_4_findings
 from .test_units_pages import KG_OR_KM, set_units, svg_text, visible
 from .test_web import (  # noqa: F401 - fixtures
-    FIXED_NOW, NB, body_weight_card, bw_node, callouts_of, client, glued, lift_main, only_user, pinned, seam, shape,
-    sign_in, today_of, web_client,
+    FIXED_NOW, NB, body_weight_card, bw_node, callouts_of, client, figure_of, glued, lift_main, only_user, pinned,
+    seam, shape, sign_in, today_of, web_client,
 )
 
 TODAY = date(2026, 11, 10)  # FIXED_NOW's day, the person's own on the default zone
@@ -153,8 +153,9 @@ def test_the_opening_progress_page_draws_the_chart_it_drew_before(client, edges,
     assert root.find(f"{SVG}desc").text == ("4 weigh-ins from Wed 14 Oct to Tue 10 Nov. Latest 80 kg on Tue 10 Nov. "
                                             "The line is the smoothed trend, now 80.6 kg.")
     assert callouts_of(body_weight_card(page)) == [
-        ([], "High", f"80.3{NB}kg", "Wed 14 Oct"), ([], "Latest", f"80{NB}kg", "Tue 10 Nov"),
-        (["is-key"], "Trend", f"80.6{NB}kg", "Smoothed"), ([], "Low", f"80{NB}kg", "Tue 10 Nov")]
+        ([], "High", f"80.3{NB}kg", "Wed 14 Oct"), ([], "Low", f"80{NB}kg", "Tue 10 Nov"),
+        (["is-key"], "Trend", f"80.6{NB}kg", "Smoothed")]
+    assert figure_of(body_weight_card(page)) == (f"80{NB}kg", "Tue 10 Nov")
     card = bw_node(page)
     assert nav_links(card) == weight_links("1m")
     seen["trend"].clear()
@@ -234,18 +235,19 @@ def test_the_new_reads_chart_for_28_days_is_bodyweight_views(edges):
 
 @pytest.mark.parametrize("key", ["1w", "3m", "1y", "all"])
 def test_high_latest_and_low_follow_the_frame(client, edges, key):
-    """High, Latest and Low are the new read's for the frame, each as entered with its date; Trend stays get_trends'
-    smoothed weight. The count is the frame's."""
+    """High, Low and the big figure (the latest) are the new read's for the frame, each as entered with its date;
+    Trend stays get_trends' smoothed weight. The count is the frame's."""
     framed = progress_data.bodyweight_frame(edges, TODAY, DAYS[key])
     assert framed["weigh_ins"] == sum(1 for n in EDGES if in_frame(n, key))
     w = framed["weight"]
     box = lambda label, p: ([], label, formatting.show(p["kg"], "weigh_in", page=True),  # noqa: E731
                             formatting.day(p["date"], TODAY))
     smoothed = services.get_trends(edges)["bodyweight"]["smoothed"]
-    assert callouts_of(body_weight_card(client.get(f"/progress?weight={key}").text)) == [
-        box("High", w["high"]), box("Latest", w["latest"]),
-        (["is-key"], "Trend", formatting.show(smoothed, "bodyweight_derived", page=True), "Smoothed"),
-        box("Low", w["low"])]
+    card = body_weight_card(client.get(f"/progress?weight={key}").text)
+    assert callouts_of(card) == [
+        box("High", w["high"]), box("Low", w["low"]),
+        (["is-key"], "Trend", formatting.show(smoothed, "bodyweight_derived", page=True), "Smoothed")]
+    assert figure_of(card) == box("Latest", w["latest"])[2:]
     inside = [80 + i / 10 for i, n in enumerate(EDGES) if in_frame(n, key)]
     assert (w["high"]["kg"], w["low"]["kg"], w["latest"]["kg"]) == (max(inside), min(inside), 80.0)
 
@@ -290,7 +292,8 @@ def test_an_empty_frame_with_older_weigh_ins_says_so_and_keeps_the_control(clien
         page = client.get("/progress" if key == "1m" else f"/progress?weight={key}").text
         card = bw_node(page)
         assert nav_links(card) == weight_links(key)
-        wrap = card.elements()[1]
+        assert [shape(e)[:2] for e in card.elements()] == [("div", "card-head"), ("nav", "segments"), ("div", "bw-wrap")]
+        [wrap] = card.find_all("div", "bw-wrap")
         assert [shape(e)[:2] for e in wrap.elements()] == [("p", "empty-line"), ("dl", "callouts")]
         assert wrap.elements()[0].text() == f"No weigh-ins in {WORDS[key]}."
         assert callouts_of(body_weight_card(page)) == [
@@ -304,7 +307,8 @@ def test_one_weigh_in_in_the_frame_says_the_chart_starts_from_the_second(client,
     weigh(person, 40, 81)
     weigh(person, 3, 80.2)
     card = bw_node(client.get("/progress?weight=1w").text)
-    assert card.elements()[1].elements()[0].text() == \
+    assert [shape(e)[:2] for e in card.elements()] == [("div", "card-head"), ("p", "figure"), ("nav", "segments"), ("div", "bw-wrap")]
+    assert card.find_all("div", "bw-wrap")[0].elements()[0].text() == \
         "One weigh-in in the last 7 days. The chart starts from the second one."
     assert nav_links(card) == weight_links("1w")
     assert len(dots(client.get("/progress?weight=3m").text, "bodyweight-chart")) == 2
@@ -313,7 +317,8 @@ def test_one_weigh_in_in_the_frame_says_the_chart_starts_from_the_second(client,
 def test_all_with_one_weigh_in_names_no_frame(client, person):
     weigh(person, 40, 81)
     card = bw_node(client.get("/progress?weight=all").text)
-    assert card.elements()[1].elements()[0].text() == "One weigh-in. The chart starts from the second one."
+    assert [shape(e)[:2] for e in card.elements()] == [("div", "card-head"), ("p", "figure"), ("nav", "segments"), ("div", "bw-wrap")]
+    assert card.find_all("div", "bw-wrap")[0].elements()[0].text() == "One weigh-in. The chart starts from the second one."
 
 
 def test_all_with_every_weigh_in_gone_before_its_read_says_none_yet(client, person, monkeypatch):
@@ -330,7 +335,8 @@ def test_all_with_every_weigh_in_gone_before_its_read_says_none_yet(client, pers
     monkeypatch.setattr(web.progress_data, "bodyweight_frame", gone)
     page = client.get("/progress?weight=all").text
     card = bw_node(page)
-    wrap = card.elements()[1]
+    assert [shape(e)[:2] for e in card.elements()] == [("div", "card-head"), ("nav", "segments"), ("div", "bw-wrap")]
+    [wrap] = card.find_all("div", "bw-wrap")
     assert [shape(e)[:2] for e in wrap.elements()] == [("p", "empty-line"), ("dl", "callouts")]
     assert wrap.elements()[0].text() == "No weigh-ins yet."
     assert nav_links(card) == weight_links("all")
@@ -374,7 +380,8 @@ def test_a_weigh_in_dated_after_today_counts_as_todays_in_every_frame(client, pe
         card = body_weight_card(client.get(f"/progress?weight={key}").text)
         assert f"One weigh-in in {WORDS[key]}." in card
         assert [c[1:] for c in callouts_of(card) if c[1] != "Trend"] == [
-            ("High", f"70{NB}kg", "Wed 11 Nov"), ("Latest", f"70{NB}kg", "Wed 11 Nov"), ("Low", f"70{NB}kg", "Wed 11 Nov")]
+            ("High", f"70{NB}kg", "Wed 11 Nov"), ("Low", f"70{NB}kg", "Wed 11 Nov")]
+        assert figure_of(card) == (f"70{NB}kg", "Wed 11 Nov")
     for key in ("3m", "1y", "all"):
         page = client.get(f"/progress?weight={key}").text
         assert dots(page, "bodyweight-chart") == ["Thu 1 Oct: 72 kg", "Wed 11 Nov: 70 kg"]
@@ -412,7 +419,7 @@ def test_each_lift_frame_draws_the_sessions_of_its_days(client, edges, key):
     page = client.get("/progress/back-squat" if key == "all" else f"/progress/back-squat?range={key}").text
     card = chart_card(page)
     assert nav_links(card) == lift_links("back-squat", key)
-    assert [shape(e) for e in card.elements()][-2:] == [("svg", "chart"), ("nav", "segments")]
+    assert [shape(e) for e in card.elements()][-3:] == [("p", "figure"), ("nav", "segments"), ("svg", "chart")]
     lift = services.get_progress(edges, "Back Squat", for_page=True)["lift"]
     by_date = {p["date"]: p["estimated_max_kg"] for p in lift["estimated_max_over_time"]}
     assert dots(page, "progress-chart") == [
@@ -430,8 +437,8 @@ def test_a_lift_frame_with_no_session_says_so_and_keeps_the_figure_and_the_contr
     card = chart_card(page)
     assert card.classes == ["card", "chart-card"]  # not an empty card: the lift has a chart, this frame none
     assert [shape(e) for e in card.elements()] == [("h2", "card-label", "tile-max"), ("p", "card-sub"),
-                                                   ("p", "figure"), ("p", "empty-line"), ("nav", "segments")]
-    assert card.elements()[3].text() == "No sessions in the last 28 days."
+                                                   ("p", "figure"), ("nav", "segments"), ("p", "empty-line")]
+    assert card.elements()[4].text() == "No sessions in the last 28 days."
     assert card.elements()[2].text() == chart_card(client.get("/progress/back-squat").text).elements()[2].text()
     assert nav_links(card) == lift_links("back-squat", "1m")
     assert svg_of(page, "progress-chart") is None and glued(card) == []
@@ -595,7 +602,10 @@ def test_the_body_weight_cards_head_wraps_so_five_links_fit_a_phone():
 def test_the_two_frame_controls_fit_one_row_at_320_px_and_goals_keep_theirs():
     """At 320 px a card holds 248 px. Measured on the build before this rule, the links with 16 px side padding
     were 56, 54, 54, 51 and 52 px wide (their words and border 24, 22, 22, 19 and 20), with an 8 px gap: 299 px, so
-    All wrapped. With 8 px padding each link is held at its 44 px minimum, and a 4 px gap: 236 px, one row."""
+    All wrapped. With 8 px padding each link is held at its 44 px minimum, and a 4 px gap: 236 px, one row.
+    The drawn chip (drawn-chart-card.md): its 1.5 px border is 1 px wider than those links' 1 px, and the picked one
+    carries a 9 px tick and a 4 px gap. With any one picked the row is at most 246 px at 320 px, one row; from a
+    370 px screen (298 px in the card) the drawing's 14 px padding and 8 px gap, at most 297 px."""
     css = Sheet(CSS_PATH.read_text(encoding="utf-8"))
     for card in (".bw-card", ".chart-card"):
         assert css.value(f"{card} .segments", "gap") == "4px"
@@ -605,6 +615,19 @@ def test_the_two_frame_controls_fit_one_row_at_320_px_and_goals_keep_theirs():
     assert css.value(".segments a", "min-width") == css.value(".segments a", "min-height") == "44px"
     widths = [max(44, words + 2 * 8) for words in (24, 22, 22, 19, 20)]
     assert widths == [44] * 5 and sum(widths) + 4 * 4 <= 320 - 72
+    tick = '.bw-card .segments a[aria-current="true"]::before'
+    assert (css.value(tick, "width"), css.value(".bw-card .segments a", "gap")) == ("9px", "4px")
+    assert css.value(".bw-card .segments a", "border") == "1.5px solid var(--line-strong)"
+    wide = ("@media (min-width: 370px)",)
+    for card in (".bw-card", ".chart-card"):
+        assert css.value(f"{card} .segments", "gap", wide) == "8px"
+        assert css.value(f"{card} .segments a", "padding", wide) == "0 14px"
+    drawn = [words + 1 for words in (24, 22, 22, 19, 20)]
+    for picked in range(5):
+        tight = [max(44, w + 2 * 8 + (9 + 4 if i == picked else 0)) for i, w in enumerate(drawn)]
+        assert sum(tight) + 4 * 4 <= 320 - 72
+        roomy = [max(44, w + 2 * 14 + (9 + 4 if i == picked else 0)) for i, w in enumerate(drawn)]
+        assert sum(roomy) + 4 * 8 <= 370 - 72
 
 
 def test_frame_words_come_through_formatting():
diff --git a/tests/test_web.py b/tests/test_web.py
index 15b95b0..64ace49 100644
--- a/tests/test_web.py
+++ b/tests/test_web.py
@@ -1705,8 +1705,8 @@ def test_progress_shows_each_lift_and_the_body_weight_trend(client, stocked):
     current = services.get_progress(only_user().id)["lifts"][0]["current_estimated_max_kg"]
     assert formatting.show(current, "estimated_max", page=True) in row and "65\u00a0kg × 5" in row
     assert f'<a href="/day/{stocked["today"].isoformat()}">' in row
-    latest = ([], "Latest", "78.4\u00a0kg", formatting.day(stocked["today"], stocked["today"]))
-    assert latest in callouts_of(body_weight_card(page))
+    latest = ("78.4\u00a0kg", formatting.day(stocked["today"], stocked["today"]))
+    assert figure_of(body_weight_card(page)) == latest
     assert '<svg class="chart" id="bodyweight-chart"' in page and "<title" in page
 
 
@@ -1752,10 +1752,32 @@ def callouts_of(card: str) -> list[tuple]:
     return out
 
 
+def figure_of(card: str) -> tuple | None:
+    """The card's big figure, the latest weigh-in: (its figure, the date beside it), or None with no figure."""
+    from .test_pages_text import parse  # noqa: PLC0415 - test_pages_text imports this file
+
+    found = parse(card).find_all("p", "figure")
+    if not found:
+        return None
+    [p] = found
+    when = slot(p, "when")
+    return (p.text()[:-len(when)].strip() if when else p.text()), when
+
+
+def expected_figure(user_id: int) -> tuple | None:
+    """The big figure from the read: get_days' latest weigh-in of the 28 days, as entered, with its date. None with
+    no weigh-in in the 28 days."""
+    grid = services.get_days(user_id)
+    weight, today = grid["weight"], grid["today"]
+    if weight is None:
+        return None
+    return formatting.show(weight["latest"]["kg"], "weigh_in", page=True), formatting.day(weight["latest"]["date"], today)
+
+
 def expected_callouts(user_id: int) -> list[tuple]:
-    """Section L's four callouts, from the reads: High, Latest and Low from get_days' weight, each as entered
-    with its date, and Trend, the boxed one, get_trends' smoothed weight. With no weigh-in in the 28 days,
-    Trend alone."""
+    """The three figures under the chart (drawn-chart-card.md), from the reads: High and Low from get_days' weight,
+    each as entered with its date, then Trend, get_trends' smoothed weight. With no weigh-in in the 28 days, Trend
+    alone. The latest weigh-in is the big figure (expected_figure)."""
     trends, grid = services.get_trends(user_id), services.get_days(user_id)
     weight, today = grid["weight"], grid["today"]
     trend = (["is-key"], "Trend", formatting.show(trends["bodyweight"]["smoothed"], "bodyweight_derived", page=True),
@@ -1764,7 +1786,7 @@ def expected_callouts(user_id: int) -> list[tuple]:
         return [trend]
     box = lambda label, point: ([], label, formatting.show(point["kg"], "weigh_in", page=True),  # noqa: E731
                                 formatting.day(point["date"], today))
-    return [box("High", weight["high"]), box("Latest", weight["latest"]), trend, box("Low", weight["low"])]
+    return [box("High", weight["high"]), box("Low", weight["low"]), trend]
 
 
 def test_body_weight_with_every_weigh_in_older_than_28_days_says_so(client):
@@ -1786,13 +1808,14 @@ def test_body_weight_with_one_weigh_in_in_the_28_days_waits_for_the_second(clien
     card = weigh_card(client, *weigh_ins)
     assert "<p class=\"empty-line\">One weigh-in in the last 28 days. The chart starts from the second one.</p>" in card
     assert "No weigh-ins in the last 28 days." not in card and 'id="bodyweight-chart"' not in card
-    # The callouts all show: the one weigh-in is High, Latest and Low.
+    # The figures all show: the one weigh-in is the big figure, High and Low.
     shown = callouts_of(card)
     assert shown == expected_callouts(only_user().id)
-    assert [c[1] for c in shown] == ["High", "Latest", "Trend", "Low"]
+    assert [c[1] for c in shown] == ["High", "Low", "Trend"]
     one = (f"{weigh_ins[-1][1]}\u00a0kg", formatting.day(today_of(only_user()) - timedelta(days=weigh_ins[-1][0]),
                                                          today_of(only_user())))
-    assert [c[2:] for c in shown if c[1] != "Trend"] == [one] * 3
+    assert [c[2:] for c in shown if c[1] != "Trend"] == [one] * 2
+    assert figure_of(card) == expected_figure(only_user().id) == one
     assert "7-day average" not in card and "Latest weigh-in" not in card and "Dots are weigh-ins" not in card
 
 
@@ -6377,36 +6400,37 @@ def bw_node(page: str):
 
 
 def test_the_body_weight_card_on_the_fixed_day(progress_fixed):
-    """Section L, the Body weight card: a section named by its own h2, the head "Body weight" and "4 weeks", the
-    chart over 28 days beside four callouts in .bw-wrap (High, Latest, Trend boxed, Low), the legend with the open
-    goal's target, then the small line in its new words."""
+    """Section L, the Body weight card, as drawn (drawn-chart-card.md): a section named by its own h2 in its head,
+    the latest weigh-in big with its date, the time frame control, the chart over 28 days with three figures under it
+    in .bw-wrap (High, Low, Trend), the legend with the open goal's target, then the small line in its new words."""
     card = bw_node(progress_fixed)
     assert card.attrs == {"class": "card bw-card", "id": "body-weight", "aria-labelledby": "body-weight-title"}
-    assert [shape(k) for k in card.elements()] == [("div", "card-head"), ("div", "bw-wrap"), ("ul", "legend"),
-                                                   ("p", "small")]
+    assert [shape(k) for k in card.elements()] == [("div", "card-head"), ("p", "figure"), ("nav", "segments"),
+                                                   ("div", "bw-wrap"), ("ul", "legend"), ("p", "small")]
     head = card.elements()[0].elements()
-    assert [(shape(h), h.attrs.get("id"), h.text()) for h in head] == [
-        (("h2",), "body-weight-title", "Body weight"), (("nav", "segments"), None, "1W 1M 3M 1Y All")]
-    assert head[1].attrs == {"class": "segments", "aria-label": "Time frame"}
-    assert [(a.tag, a.attrs, a.text()) for a in head[1].elements()] == [
+    assert [(shape(h), h.attrs.get("id"), h.text()) for h in head] == [(("h2",), "body-weight-title", "Body weight")]
+    assert figure_of(body_weight_card(progress_fixed)) == ("78.6 kg", "Tue 10 Nov") == expected_figure(only_user().id)
+    nav = card.elements()[2]
+    assert (nav.attrs, nav.text()) == ({"class": "segments", "aria-label": "Time frame"}, "1W 1M 3M 1Y All")
+    assert [(a.tag, a.attrs, a.text()) for a in nav.elements()] == [
         ("a", {"href": "/progress?weight=1w#body-weight"}, "1W"),
         ("a", {"href": "/progress#body-weight", "aria-current": "true"}, "1M"),
         ("a", {"href": "/progress?weight=3m#body-weight"}, "3M"),
         ("a", {"href": "/progress?weight=1y#body-weight"}, "1Y"),
         ("a", {"href": "/progress?weight=all#body-weight"}, "All")]
-    wrap = card.elements()[1].elements()
+    wrap = card.elements()[3].elements()
     assert [(e.tag, e.attrs.get("id")) for e in wrap] == [("svg", "bodyweight-chart"), ("dl", None)]
     assert callouts_of(body_weight_card(progress_fixed)) == [
-        ([], "High", "80.1 kg", "Fri 16 Oct"), ([], "Latest", "78.6 kg", "Tue 10 Nov"),
-        (["is-key"], "Trend", "79.2 kg", "Smoothed"), ([], "Low", "78.6 kg", "Tue 10 Nov")]
+        ([], "High", "80.1 kg", "Fri 16 Oct"), ([], "Low", "78.6 kg", "Tue 10 Nov"),
+        (["is-key"], "Trend", "79.2 kg", "Smoothed")]
     assert callouts_of(body_weight_card(progress_fixed)) == expected_callouts(only_user().id)
-    legend = card.elements()[2]
+    legend = card.elements()[4]
     assert legend.attrs == {"class": "legend", "aria-label": "Key"}
     assert [([k.classes for k in li.elements()], [k.attrs.get("aria-hidden") for k in li.elements()], li.text())
             for li in legend.elements()] == [
         ([["key", "dot-key"]], ["true"], "Weigh-in"), ([["key", "line"]], ["true"], "Smoothed trend"),
         ([["key", "line", "goal"]], ["true"], "Goal 77 kg")]
-    assert card.elements()[3].text() == \
+    assert card.elements()[5].text() == \
         "Dots are weigh-ins. The line is the smoothed trend, which evens out day-to-day swings."
     assert "steadies" not in progress_fixed and "7-day average:" not in progress_fixed
     assert glued(card) == []  # a figure never touches the words under it
@@ -6434,20 +6458,21 @@ def bw_state(state: str) -> None:
 @pytest.mark.parametrize("state, wrap, calls, tail", [
     ("no weigh-ins", None, [], [("p", "empty-line")]),
     ("none in 28 days", [("p", "empty-line"), ("dl", "callouts")],
-     [(["is-key"], "Trend", "80 kg", "Smoothed")], [("div", "bw-wrap")]),
+     [(["is-key"], "Trend", "80 kg", "Smoothed")], [("nav", "segments"), ("div", "bw-wrap")]),
     ("one in 28 days", [("p", "empty-line"), ("dl", "callouts")],
-     [([], "High", "80.2 kg", "Sat 7 Nov"), ([], "Latest", "80.2 kg", "Sat 7 Nov"),
-      (["is-key"], "Trend", "80.9 kg", "Smoothed"), ([], "Low", "80.2 kg", "Sat 7 Nov")],
-     [("div", "bw-wrap")]),
+     [([], "High", "80.2 kg", "Sat 7 Nov"), ([], "Low", "80.2 kg", "Sat 7 Nov"),
+      (["is-key"], "Trend", "80.9 kg", "Smoothed")],
+     [("p", "figure"), ("nav", "segments"), ("div", "bw-wrap")]),
     ("two in 28 days", [("svg", "chart"), ("dl", "callouts")],
-     [([], "High", "80.6 kg", "Sat 7 Nov"), ([], "Latest", "80.2 kg", "Tue 10 Nov"),
-      (["is-key"], "Trend", "80.9 kg", "Smoothed"), ([], "Low", "80.2 kg", "Tue 10 Nov")],
-     [("div", "bw-wrap"), ("ul", "legend"), ("p", "small")]),
+     [([], "High", "80.6 kg", "Sat 7 Nov"), ([], "Low", "80.2 kg", "Tue 10 Nov"),
+      (["is-key"], "Trend", "80.9 kg", "Smoothed")],
+     [("p", "figure"), ("nav", "segments"), ("div", "bw-wrap"), ("ul", "legend"), ("p", "small")]),
 ])
 def test_the_body_weight_card_in_each_state(client, pinned, state, wrap, calls, tail):
-    """No weigh-in: the card is empty and points to Today. None in the 28 days: their words in the chart's place
-    and the Trend callout alone. One: the four callouts, and the ruled words in the chart's place. Two or more:
-    the chart, the legend and the small line. No Goal key without an open body weight goal."""
+    """No weigh-in: the card is empty and points to Today. None in the 28 days: their words in the chart's place,
+    no big figure, and the Trend figure alone. One: the big figure, the three figures, and the ruled words in the
+    chart's place. Two or more: the chart, the legend and the small line. No Goal key without an open body weight
+    goal."""
     sign_in(client)
     bw_state(state)
     page = client.get("/progress").text
@@ -6460,8 +6485,10 @@ def test_the_body_weight_card_in_each_state(client, pinned, state, wrap, calls,
         assert card.elements()[1].text() == words[state]
         assert [(a.attrs, a.text()) for a in card.find_all("a")] == [({"href": "/today"}, "Today")]
     else:
-        bw_wrap = card.elements()[1]
+        [bw_wrap] = card.find_all("div", "bw-wrap")
         assert [shape(e)[:2] for e in bw_wrap.elements()] == wrap
+        assert figure_of(body_weight_card(page)) == expected_figure(only_user().id)
+        assert (figure_of(body_weight_card(page)) is None) == (state == "none in 28 days")
         if state in words:
             assert bw_wrap.elements()[0].text() == words[state]
     assert callouts_of(body_weight_card(page)) == calls
@@ -6513,7 +6540,7 @@ def test_an_open_body_weight_goal_puts_its_target_in_the_legend(client, pinned):
 def test_a_weigh_in_dated_after_today_is_the_cards_one_weigh_in_under_its_own_date(client, pinned):
     """Carried from an earlier review. Logged today in Pacific/Kiritimati (UTC+14), then the zone moves to
     Pacific/Pago_Pago (UTC-11), and one more 40 days back. The later weigh-in counts as today's: it is the one
-    weigh-in of the 28 days, so High, Latest and Low show it, under its own date, a day after today."""
+    weigh-in of the 28 days, so the big figure, High and Low show it, under its own date, a day after today."""
     sign_in(client)
     uid = only_user().id
     services.update_settings(uid, {"time_zone": "Pacific/Kiritimati"}, "web")
@@ -6526,8 +6553,9 @@ def test_a_weigh_in_dated_after_today_is_the_cards_one_weigh_in_under_its_own_da
     card = body_weight_card(r.text)
     assert "One weigh-in in the last 28 days. The chart starts from the second one." in card
     assert callouts_of(card) == expected_callouts(uid) == [
-        ([], "High", "70 kg", "Wed 11 Nov"), ([], "Latest", "70 kg", "Wed 11 Nov"),
-        (["is-key"], "Trend", "71.8 kg", "Smoothed"), ([], "Low", "70 kg", "Wed 11 Nov")]
+        ([], "High", "70 kg", "Wed 11 Nov"), ([], "Low", "70 kg", "Wed 11 Nov"),
+        (["is-key"], "Trend", "71.8 kg", "Smoothed")]
+    assert figure_of(card) == expected_figure(uid) == ("70 kg", "Wed 11 Nov")
     assert 'id="bodyweight-chart"' not in card
 
 
@@ -6545,8 +6573,9 @@ def test_the_card_reads_the_persons_own_date_not_the_utc_date(client, monkeypatc
     page = client.get("/progress").text
     card = body_weight_card(page)
     assert callouts_of(card) == expected_callouts(uid) == [
-        ([], "High", "81 kg", "Sun 8 Nov"), ([], "Latest", "80 kg", "Wed 11 Nov"),
-        (["is-key"], "Trend", "80.9 kg", "Smoothed"), ([], "Low", "80 kg", "Wed 11 Nov")]
+        ([], "High", "81 kg", "Sun 8 Nov"), ([], "Low", "80 kg", "Wed 11 Nov"),
+        (["is-key"], "Trend", "80.9 kg", "Smoothed")]
+    assert figure_of(card) == expected_figure(uid) == ("80 kg", "Wed 11 Nov")
     desc = re.search(r'<desc id="bodyweight-chart-desc">(.*?)</desc>', card, re.S).group(1)
     assert desc.startswith("2 weigh-ins from Sun 8 Nov to Wed 11 Nov.")
     assert tiles_of(page)[0]["value"] == "80.9"
@@ -7055,7 +7084,8 @@ def test_with_weigh_ins_in_the_28_days_and_no_chart_nothing_stands_in_the_charts
     monkeypatch.setattr(web.charts, "bodyweight_svg", lambda *a, **k: None)
     card = bw_node(client.get("/progress").text)
     assert services.get_trends(only_user().id)["bodyweight"]["weigh_ins_28d"] == 2
-    assert [shape(e)[:2] for e in card.elements()[1].elements()] == [("dl", "callouts")]
+    assert [shape(e)[:2] for e in card.elements()] == [("div", "card-head"), ("p", "figure"), ("nav", "segments"), ("div", "bw-wrap")]
+    assert [shape(e)[:2] for e in card.find_all("div", "bw-wrap")[0].elements()] == [("dl", "callouts")]
     assert "No weigh-ins" not in card.text() and "One weigh-in" not in card.text()
 
 
@@ -7124,10 +7154,10 @@ def test_the_lift_page_on_the_fixed_day(client, progress_fixed):
     chart = main.elements()[3]
     assert chart.attrs == {"class": "card chart-card", "aria-labelledby": "max-title"}
     assert [shape(e) for e in chart.elements()] == [("h2", "card-label", "tile-max"), ("p", "card-sub"),
-                                                    ("p", "figure"), ("svg", "chart"), ("nav", "segments")]
+                                                    ("p", "figure"), ("nav", "segments"), ("svg", "chart")]
     assert chart.elements()[0].attrs["id"] == "max-title" and chart.elements()[0].text() == "Estimated max"
     assert chart.elements()[1].text() == "Worked out from your sets, not a tested max"  # the sub, as ruled
-    assert chart.elements()[2].text() == f"107.9{NB}kg" and chart.elements()[3].attrs["id"] == "progress-chart"
+    assert chart.elements()[2].text() == f"107.9{NB}kg" and chart.elements()[4].attrs["id"] == "progress-chart"
     assert main.elements()[4].attrs == {"class": "card bests-card", "aria-labelledby": "bests-title"}
     assert main.elements()[5].attrs == {"class": "card", "aria-labelledby": "sessions-title"}
     bests, sessions = lift_lines(page, "Bests"), lift_lines(page, "Sessions")
@@ -7595,8 +7625,8 @@ def test_a_last_day_in_the_year_before_carries_its_year(client, monkeypatch):
 
 
 def test_high_latest_and_low_each_show_their_own_weigh_in(client, pinned):
-    """rev_b8 finding 2: weigh-ins of 81, 79 and 80 kg at 5, 3 and 0 days back, so High, Latest and Low are three
-    weigh-ins. Each callout shows its own, with its date."""
+    """rev_b8 finding 2: weigh-ins of 81, 79 and 80 kg at 5, 3 and 0 days back, so High, the latest (the big figure)
+    and Low are three weigh-ins. Each shows its own, with its date."""
     sign_in(client)
     uid, today = only_user().id, date(2026, 11, 10)
     for n, kg in ((5, "81"), (3, "79"), (0, "80")):
@@ -7604,8 +7634,9 @@ def test_high_latest_and_low_each_show_their_own_weigh_in(client, pinned):
                                                       "claude")
     card = body_weight_card(client.get("/progress").text)
     assert callouts_of(card) == expected_callouts(uid) == [
-        ([], "High", f"81{NB}kg", "Thu 5 Nov"), ([], "Latest", f"80{NB}kg", "Tue 10 Nov"),
-        (["is-key"], "Trend", f"80.7{NB}kg", "Smoothed"), ([], "Low", f"79{NB}kg", "Sat 7 Nov")]
+        ([], "High", f"81{NB}kg", "Thu 5 Nov"), ([], "Low", f"79{NB}kg", "Sat 7 Nov"),
+        (["is-key"], "Trend", f"80.7{NB}kg", "Smoothed")]
+    assert figure_of(card) == expected_figure(uid) == (f"80{NB}kg", "Tue 10 Nov")
 
 
 def test_the_maintenance_sheet_counts_its_logged_days_not_its_window(client, pinned):
```
