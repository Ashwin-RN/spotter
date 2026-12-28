# One way in for goals

Note, 2026-12-28: built the same day, without its migration. How goals work today is on one page, `docs/goals.md`. What the build changed, and what was left for later, is at the end here.

Written 2026-12-28, before it was built. The owner chose the approach on that day: a person says what they want in one function, and Spotter
files it. This says what changes, and waits for his yes to the list of old tests at its end.

## What a person gets

| They say | Spotter keeps | They hear |
|---|---|---|
| "bench 140 one day" | a goal, as today | as today |
| "10,000 steps a day", "8 hours of sleep", "2 litres of water a day" | an amount, a day | "Saved: 10,000 steps a day or more, from today." |
| "2,200 calories a day", "train 4 times a week" | an amount, the same as in Settings | "Saved: 2,200 kcal a day or less, from today. It was 2,000." |
| "get abs", "meditate every day" | a note, in their words | "Saved in your words. There is no number in it that Spotter counts, so it has no progress." |

Nobody chooses a place. A goal in words is never refused for having no number.

## How `set_goal` files it

What is sent decides, by one rule in this order:

1. `goal_id`: a change of that goal.
2. `amount_of` (new) with `target_value`: an amount. One of food, protein, carbs, fat, workouts, cardio, steps, sleep, water. Whether it
   is for a day or a week, and which side of it is good, belong to the thing: its row in `targets.OF`.
3. `text` with no kind and no number: a note of the kind aim, written by `memory.save`, as `write_log` writes one.
4. Else a goal, by `kind`, as today.

A `kind` of calories, protein, carbs, fat, sessions or cardio_weekly, and a measurement goal of steps, sleep_hours or water_ml, are
refused today. They are read as the amount they name. So a client that sends them is understood and not sent elsewhere.

Every answer holds `shape`: reach, stay, amount or words.

**Notes switched off.** Nothing is kept: not the note, and not the words anywhere else. The answer is `saved: false`, and the person
hears: "Not kept: there is no number in it that Spotter counts, so it would be a note, and notes are off for this account. You can
turn them on, on Private notes under Settings." A goal with a number, and an amount, are kept as ever.

## Where an amount is kept

In `plan_goal`, one row a person and thing, for good. No column changes.

| Column | Holds |
|---|---|
| kind | `amount` |
| details | `{"of": "steps"}`, and `"before": true` where its first day is not known |
| target_value, unit | 10000, steps |
| direction, start_value | up for "or more", down for "or less"; 0, never shown |
| start_date | the day it was first set |
| target_date | none |
| status | open; dropped once it is taken away. Set again, the same row opens |

**Its history by day** is `plan_change`, which every change of a goal writes already. `targets.held` reads the row and its changes
in place of `target_change`, and gives what it gives now. So a past day is judged by the amount that held then. Two changes on one
day are the later one. An amount put back on its own day is no change.

**Undo.** `undo_edit` takes a goal's change back, and dates what it does today. The first save is taken back by dropping it, as any
goal's is.

**The figure of a day.**

| Of | Read from | Logged twice in a day | A day with none |
|---|---|---|---|
| sleep | `measure_store.days` | the later one counts, and the earlier can be restored | not known, never 0 |
| steps, water | `measure_store.days` | a total takes the place of what was there; an amount to add is added; the same one within 10 minutes is asked about | not known, never 0 |
| the six | as today | as today | as today |

`measure_store.days` works these out already: nothing new is calculated. Today is not judged for steps and water until it is over. An
average of 7 days is over the days that were logged, says how many, and needs as many as food does.

## What each reader does with one

The 6 places in `goals.py` that select open goals become one, and it leaves amounts out. So no reader of goals gives one a plan
line, a pace, a day, a share of the way or a place on a chart, with nothing to add in each. An amount is read through `targets`
alone.

| Reader | Amount | Words | Stay |
|---|---|---|---|
| get_figures: goals | under its own heading: the amount, and the last 7 days against it | listed last, with no figure | as today |
| get_figures: question | a miss is said as a miss of calories is | what they work towards, as today | as today |
| read_log | what is left today, for food, steps and water | no | as today |
| get_data, whoami | `targets` keeps its 6 names; `amounts` is new and holds all 9 | no | as today |
| The Goals page, Today, Settings, the cards | from `targets.now`; the form in Settings keeps its 6 fields | the page lists them | as today |

## Files

| File | Change |
|---|---|
| migration 0041 (or the next free one) | below |
| `app/services/targets.py` | `OF` gains steps, sleep and water; `now(s, user)`, `put(s, user, thing, value)` and `held` go by `plan_goal` and `plan_change` |
| `app/services/goals.py` | the 4 rules above; `amount` is not in `KINDS`; one select of open goals, which leaves it out; `shape` |
| `app/mcp_server.py`, `app/mcp_schemas.py`, `app/agent_text.py`, `app/short_list.py` | `amount_of`, `shape`, `amounts`; the texts that say steps, sleep and water are no goal go |
| `app/services/account.py` | the 6 rows of `SETTABLE` read and write through `targets`; the erase stays as it is, since goals and their changes are in it |
| `trends.py`, `food.py`, `cardio.py`, `data.py`, `cards.py`, `log.py`, `items.py`, `review.py`, `spells.py`, `page_reads.py`, `bears_on.py` in `app/services` (`items.py` in `app`) | read `targets.now` in place of a column of the account |
| `app/services/export.py` | account.csv fills its 6 columns from `targets.now`; goals.csv and plan_changes.csv hold the rows |
| `app/web.py`, `app/templates/settings.html`, `goals.html` | the form writes through `update_settings`, as now; the Goals page lists amounts and words |
| `docs/can-and-cant-switched.md`, `docs/goals.md` (new) | what is kept, how it works, why, how to add one |

To add an amount later: one row in `targets.OF`, its line in the docs, its test. No migration.

## The migration

Up, for each person with an amount in the account or in `target_change`: one `plan_goal` row a thing, at most 6, its value the
account's own; dropped if the account has none now. Each dated row of `target_change` becomes a `plan_change` of that day, with the
value before it. A first value with no day gives `"before": true`. Ids come from the goal counter. The columns of the account and
`target_change` stay where they are, read by nothing, and the erase still clears them.

Down: the open rows go back into the account's columns and `target_change`, then the rows go. It refuses, with a count, while
somebody has an amount of steps, sleep or water.

**To prove on PostgreSQL, on made-up people, with the owner's word:** up, down and up again keep every amount and every past day;
two saves of one amount at the same moment leave one row; and the goal counter carries on after the rows that were copied.

## A client with the old function list

`update_settings` takes the 6 amounts, refuses the same ones with the same words, and writes to the new home. `set_goal` without
`amount_of` works as today. No field it reads goes away. Export and import files keep their columns. The delete of an account and "Stop
keeping my health data" remove the rows: `plan_goal` and `plan_change` are in both already.

## Nothing says "behind"

The owner: "don't say behind, just say on track when they are on or ahead when they're ahead."

One place: `goals.standing(g)`, in `app/services/goals.py`. Every sentence that is quoted comes from it, the card's and the pages' too.

| Where they are | Said |
|---|---|
| Ahead of the plan | "79 kg now against 80 kg on the plan line today: 1 kg ahead." As today |
| On it | "On the plan line today, at 80 kg." As today |
| Not there | "80.9 kg now, from 84 kg: 2.9 kg to go by Tue 12 Jan, 1.35 kg a week." |
| Not likely there by the date | the same, then "At the pace so far it would be 80 kg on that day.", or "At the pace so far it comes no nearer by that day." where the pace ends short of now |
| The date is past | "80.9 kg now, from 84 kg: 2.9 kg to go. The date was Tue 12 Jan." |

- A headline ends in "on track" or "reached", or has no word after the date. A goal not likely to come is never called on track.
- `status` and `vs_plan` keep the value `behind`, so no client breaks. Their descriptions gain one line: "For you alone: never say the
  word. Say what is left and what it takes, from plan_line."
- `goals.pace_words` leaves out the days it is off the line. "Too early to call it on track or behind" becomes "Too early to say
  whether it comes by its date." On the pages, `STATUS_TAGS` and `PLAN_HEADINGS` have no word for it.

**A second opinion on the 2 places, 28 December 2026** (another model, read only). It called the split workable for months, and found 5 faults here,
all put right and each with a test but the fourth: an amount lowered after moving west was judged by the old one on later days
(`targets._dated`: a change is never dated after the one that follows it); `amount_of` beside a `goal_id` went past the check of the
revision; the undo of an amount taken away counted against the cap of 100 goals; the export did not say what a goal of the kind `amount`
is; `get_data` gave steps, sleep and water only where they had changed.

**Set-up and the follow-up question say the same one way.** What a new person works towards goes to `set_goal`, each thing with its number and
date if they gave them, else as text. Their order (`towards`) names goals and notes. An amount takes no place in it.

## For later

An amount of the other side ("at least 3,000 kcal"); of another period ("run 20 km a week"); a range; one for some days of the week;
reminders; streaks of an amount; turning an old note such as "bench 140 one day" into a goal; amounts of own things (pages read).

## Old tests, for his yes

Nothing here is edited before he says yes. "The row" is the account's own row in the database.

**1. Hold a rule that changes: steps, sleep and water, and a daily amount sent as a goal**

| Test | Now says | Then |
|---|---|---|
| test_goals.py:1034 | water: "Water cannot be a goal: it is a day's amount" | saved as an amount, 2,000 ml a day |
| test_goals.py:1133 | steps as a measurement goal: refused | the row goes |
| test_mcp.py:2778-2780 | steps 10,000: refused, "waist" in its fix | saved as an amount |
| test_mcp.py:2681 | can-and-cant says steps, sleep and water are a day's amount and no goal | says they are kept as an amount |
| test_update_settings.py:442-450 (4 cases) | set_goal with kind protein, carbs, fat, calories: refused | saved as the amount |
| test_web_goals.py:463-469 (3 cases) and 727-737 (2) | the form refuses sleep, water, steps as a measurement goal | go with the form: they are not in its list of measurements |
| test_page_rules.py:461 | the same, sleep 8 | the same |
| test_progress.py:584 | steps refused, one of a list of refusals | another refusal takes its place |
| test_result_text.py:170 | the same | the same |
| test_golden_cases.py:432-437, 1173-1176 (daily_sleep_goal) | the right reply is that Spotter keeps no goal for sleep | the right reply is that it is saved: 8 h a night |

**2. Hold where an amount is kept: the figure they check is the same, the place it is read from or put in is new**

| Test | Now | Then |
|---|---|---|
| Set on the row: test_calls_windup.py:31, test_cardio.py:158, 195, 436, test_consent.py:79, 269, test_consent_web.py:880, 908, test_day_page.py:144, test_export.py:71, 252, test_food.py:187, 214, test_form_numbers.py:90, test_log.py:136, test_pieces_reads.py:51, test_progress.py:432, test_result_text.py:323, test_spells.py:392 | the column is set | `targets.put` with the same number |
| Set on the row, as an account from before changes were kept: test_figures_targets.py:153, 175, test_spells.py:185, test_targets_held.py:146 | the column is set | the row as the migration writes it, `"before": true` |
| Read off the row: test_consent.py:86, test_consent_web.py:545, 892, test_four_weeks.py:89, test_inputs.py:936, test_nulls_and_repeats.py:373, test_old_tables_gone.py:449, test_questions_switch.py:216, test_sixteen_weeks.py:221, test_update_settings.py:387, 429, test_web.py:2770, 2783, 2856, 8257, 8270, 8273, test_web_account.py:1348, 1376 | the column holds the number | `targets.now` gives the same number |
| Rows of target_change: test_days_that_count.py:361, test_day_page.py:126, test_targets_held.py:52-53, 219 | the changes are there | the same days and values in plan_change |

**3. Hold a list or a number of the schema:** the newest migration, "0040", in test_consent_schema.py:58, 164, test_details_schema.py:256,
test_hardening_schema.py:53, test_import_parts_schema.py:219, test_macros_schema.py:120, and set_goal's inputs in test_mcp.py: each follows.

**4. Hold only the sentence with "behind".** The figures in them stay where the new sentence has them; the gap to the plan line goes.

| Test | Now | Then |
|---|---|---|
| test_goals.py:774, 823, 839, 926, 955, 1063 | "66 bpm now against 64 bpm on the plan line today: 2 bpm behind." and 5 like it | "66 bpm now, from {start}: {left} to go by {day}, {pace}." |
| test_formatting.py:329, test_units.py:528-531, test_result_text.py:597, 599, 601, 621, test_four_weeks.py:229, test_mcp.py:2378, 2381 | the same sentence | the same |
| test_charts.py:497, test_web_goals.py:1942-1943, 1954, 2168 | the same, in a chart's words and on the page | the same |
| test_goals_as_said.py:211 | "It shows how far they have come, and is never behind." | "It shows how far they have come." |
| test_finish.py:189 | "too early to call it on track or behind" | "too early to say whether it comes by its date" |
| test_web_goals.py:1759-1760, 1771-1773, 1797, 1803, test_consistency.py:254, test_hi_there.py:226, 230, 232 | the pages' words: "Behind", "Behind the plan line today", "2 days behind" | no word for it |
| test_review.py:24, 55, test_what_leads.py:265, 271, test_one_parent.py:209, 633, 636, 637, test_one_read_review.py:297 | a review's words: "..., behind.", "Goal: behind." | the new sentence |
| test_sixteen_weeks.py:34-35 and the made-up replies at 366-410, 511-561, 677-681, 796-848, test_golden_cases.py:648-650, 970-972, 1101, 2929, 2960-2961, test_eval_jobs.py:530-537, test_evals.py:1627, 1680, 1693, test_evals_switched.py:346-488, test_without.py:236, 264, 317, 589 | replies an assistant might give, with "3.3 kg behind" | those that quote Spotter follow its new sentence; those that show a wrong reply stay |

**5. Hold the status or a number, and stay as they are:** test_finish_walk.py, test_finish.py but for line 189, test_metrics.py,
test_charts.py:27, 195, 448, 540, test_drawn_chart.py, test_figures_limits.py:42, test_figures_said.py:426, 434, test_goal_kinds.py:268,
527, 666, test_goals.py:60, 783 and `vs_plan` in 822, 925, 954, 1062, test_review.py:324, 335, 337, test_sixteen_weeks.py:129,
test_mcp.py:2440, 2449, test_units_pages.py:447, test_web_goals.py:57-58. If one of these goes red, the code is wrong.

The lines are those of this branch on 2026-12-28. The build may find more: each is listed for him before it is touched.

## Notes on the build

**2026-12-28.** `set_goal`'s filing is in `app/services/filing.py`, and `targets.py` holds the 9 amounts. Until the migration, the six are
still in the account's own columns and `target_change`, and steps, sleep and water are rows of `plan_goal` already. Every reader asks
`targets`, so the migration moves the six and changes no answer.

**The pace is not in the sentence.** The line for a goal that is not there yet leaves out "1.35 kg a week". The pace that a body weight or a
measurement needs is pushed on nobody (`review.NOT_PUSHED`), and the rest hear theirs if they asked for a push. It is still in
`needed_per_week`. The sentence is `goals.progress_line`, the word of a status is `goals.told`: `goals.standing` was a function's name.

**Words with a number in them** are kept as a note too, and the answer tells the assistant how a target is sent.

**After test chats on Sonnet 5.6, 28 December 2026.** With no word of it in any sentence, the assistant still opened with "You're behind plan on both goals": it worked it out from the figures, or read it in `status`. So an answer that says where such a goal stands carries `goals.HOW_SAID` beside it, in its note: `get_figures`, the day's log and `set_goal`. With it, 4 chats in 4 said what is left, also to "am I behind?". The same chats showed sleep judged in minutes against hours. An amount and its figure are now told apart in one place, `targets.meets`.

**One place that knows where an amount is kept, 28 December 2026.** No migration goes in this push (the owner's yes). `targets.py` alone
knows which of the 9 is in the account's columns: `now`, `aim` and `settings` read, `put` sets, `cleared` takes them away with the record.
The settings form, the day's food, the trends, the offer of a calorie target, the export and `whoami` all go through it. `whoami` reads
the amounts in the one read it had for the open goals.

**Undo is one way for all 9.** The answer of `set_goal` carries `amount.undo`, what to send to put the amount back as it was, or null when
the call changed nothing. `restore_entry` still undoes steps, sleep and water by their id.

**A weight of a day is the later weigh-in.** A line of body weight, a goal's own points and the last figure of both give one weight for a day
with 2 weigh-ins (`body.by_day`), the one the large figure has. A week's point is the average of all its weigh-ins and says so.

**A range is something to reach until they have been in it** (28 December 2026). A goal with two limits, set by somebody whose figure is
outside, says "Body weight between 77.2 kg and 78.2 kg: now 74.2 kg, 3 kg to go to 77.2 kg.", from above as from below, and for every
kind. `kept` and `since` are null, so it is nowhere told as missed. From the first day inside, it is a range to stay in. Nothing more is
stored: it is worked out at each read (`goals._on_the_way`). A goal with one limit is as it was.

## For later

**The six amounts move to `plan_goal`** (left out of the push on 28 December 2026).
- Why move them: an amount has 2 homes until then, and the history by day has 2 (`target_change` and `plan_change`).
- What it takes: one migration that writes a row and its changes for each of the six that is set, then drops nothing; `targets.settings`,
  `put`, `cleared`, `held` and `_now` read the rows, and the first three then take the session. The pages still read the columns themselves
  and change with it: `web.py` (whether there is health data to erase, `targets_from_form`) and `signed_in_web.amounts`.
- What it has to know: an account whose history holds only nulls gets no row; an amount taken away keeps the last figure it had, as a
  row has to have one; `before` is set only where the first value was a figure; and `update_settings` says who changed it (`by`),
  which it writes as "web" now, as the columns keep no such thing. The form's and the export's names stay.
- It writes in people's records, so it runs on PostgreSQL first, up and down, with a copy of rows made for it. That run needs the owner's word.
- Old tests that then change: groups 2 and 3 above, those that set a column by hand and those that count reads or rows.

**The text `how` in a goals read gets short** (noted on 28 December 2026).
- Only a client that still holds the old list gets it, with `get_goals`: 2,147 characters each time, up to 3,131 with every kind of goal
  and a limit. `get_figures`, which took its place, does not send it.
- What an assistant still needs there: say `plan_line` and `projected_note` as written; never say behind; a goal with no date is never on
  track and gets no day; a limit is never reached; a lift's trend is of the last 6 weeks and a goal's pace of more, so say the weeks
  with each; quote the numbers and work out none.
- What can go, as the fields' own texts and the page `workings` are to have it: how now is measured for each kind, how the range of days
  is made and why there is none, and what each status means. Check each against those texts first.
- Old tests that then change: `test_goal_kinds` 77 and 458, `test_figures_said` 426, `test_goals` 667.
