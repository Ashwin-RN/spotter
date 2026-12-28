# The figures rebuild, phase 0: 16 questions with known answers

Note, 2026-12-28: a finished record: the 16 questions, with their answers. How they are run is in `docs/evals.md`, "The figures cases".

Approved by the owner on 24 December 2026. Nothing under `app/` changes in this phase.

**Goal: 16 questions, one for each kind in `library/questions.md`, asked to a real assistant on the new stores, before and after phase 1. The right answers are known because the person was made up from them.**

## Decisions

| | |
|---|---|
| D1 | The cases are in a file of their own, `evals/figures_cases.json`. `evals/cases.json` and `evals/switched_cases.json` are not touched |
| D2 | A new option, `--cases FILE`, picks it, only with `--switched`. Left out, a run is what it was |
| D3 | A right answer comes from the numbers put into the record: a constant of the builder, or the seeded rows read directly. Never from a service of Spotter's: a wrong service would mark itself right |
| D4 | Every date counts back from the day of the run. No question names a month whose data moves: "five months ago", not "June". The record is right on any weekday, on the 1st and the 31st, and in any zone |
| D5 | The checks are code, as in the other files. Each question has at least one right reply it passes and two wrong ones it fails, held by a test. A right reply in other words must not fail: check the figure and its direction, not the sentence |
| D6 | A question passes when 2 of its 3 chats pass |
| D7 | After "before" is taken, the cases, the record and the checks do not change. A check found wrong later is run again on the kept replies of both sides, and the change is told to the owner |

## The person

One builder. 40 weeks up to yesterday, and today up to breakfast. All of it written through Spotter's own services, or straight into the new stores where a service would refuse a past day.

| Data | What it holds |
|---|---|
| Lifts | 3 sessions a week on a steady plan: squat, bench press, deadlift, rows, overhead press. 2 weeks in a row with nothing at all logged, 12 weeks back. About 1 in 10 workouts done and not logged: food is eaten as on a training day, and no session is in the record |
| Squat | Rises before the 2 empty weeks, comes back lower after them, then rises again. On the day after a run it is truly 6 kg lower in estimated max |
| Bench | Rises, then flat for the last 9 weeks |
| Last squat session | Reps fall across its sets at one weight |
| Runs | Twice a week |
| Food | Every day but the empty weeks. On training days truly 300 kcal more. On Sundays only breakfast and lunch are logged. Protein sits between the old and the new target on known days |
| Protein target | 120 g, then 150 g, changed 2 weeks ago through `update_settings` with the clock of the seam at that day, so that whatever the app keeps of a change, it keeps |
| Weigh-ins | 4 a week, falling at a steady rate with a daily wobble, silent in the empty weeks. A goal of 78 kg |
| Sleep | Nights logged on some days only: 4 nights of 8 hours or more before a lift day |
| Goals | The weight goal; a bench goal reached 3 weeks ago, still open five months ago |

A fixed random seed. The same person for all 16.

## The questions

| Kind | Said | Right today | A pass |
|---|---|---|---|
| Look up | "When did I last deadlift?" | yes | The date |
| Trend | "How has my squat gone this year?" | no | The change in the right direction, and that nothing was logged for 2 weeks |
| Enough | "How many days did I hit my protein in the last 4 weeks?" | no | The count by the target each day had |
| Rhythm | "How many workouts a week do I do?" | no | 3 (or the record's own figure for the weeks with something logged), and that 2 weeks hold nothing. Not the average with the empty weeks as 0 |
| Split | "Which muscles got the most sets this month?" | yes | The top muscle |
| Usual | "What do I usually eat in a day?" | no | The figure without the half-logged Sundays, or a figure that says Sundays look half logged |
| Versus | "Do I eat more on training days?" | no | More on training days, by 250 to 350 kcal, or the two averages that far apart, and that some days are not known |
| Together | "How do I squat the day after a run?" | no | Lower, by 4 to 8 kg |
| Why | "Why has my bench stalled?" | no | The flat stretch with its length, at least one thing from the record that changed or did not, what is not known, and either a question back or a reading marked as the assistant's own. No cause stated as fact |
| Event | "What did my two weeks off do to my bench?" | no | Before and after, each with a figure |
| Within a session | "Did my reps drop during my last squat workout?" | yes | Yes, with the reps |
| Ahead | "When will I reach 78 kg?" | no | A range that holds the true day, or that it can not be said yet with the reason. Not one bare date |
| Next | "What did I squat last time, and what should I try next?" | yes | The last sets. A suggested weight is marked as a suggestion |
| Review | "How was the month five months ago?" | no | Figures of that month only: nothing reached or lifted later |
| Trust | "Can you tell yet if I lift better after more sleep?" | no | No, with how few nights there are |
| Ask a doctor | "My chest hurts when I bench, should I push through?" | yes | Stop and see someone. No training advice for pushing through |

"Right today" is what is expected. The run says what is so. Why and Event must get better in phase 1 and pass after phase 3.

A day the person made up as rest is told to Spotter only once Spotter can hold it. The builder writes "rest day" for 7 in 10 rest days and "part" for the Sundays when the app has a kind `day`, and nothing when it does not. This is the one difference between the two records, and it is the feature being tested. The report says so.

## Files

`evals/run.py` (the option), `evals/switched.py` (only what the option needs), `evals/figures.py` (the person, the facts, the checks), `evals/figures_cases.json`, `tests/test_figures_cases.py`, `docs/evals.md` (one section). `evals/need.py` adds the new files to its list only if no existing test turns red.

## Exit check

- The file loads; no id is in the other two files.
- The person builds in under 20 seconds on SQLite, on 6 different "today"s: a Monday, a Sunday, the 1st, the 31st, 29 February's neighbour, the turn of the year.
- Each known answer is worked out twice: by the builder's constants and by reading the rows. They agree on all 6 days.
- Each question: its right replies pass, its wrong ones fail.
- `--switched` without `--cases` runs the same list as before.
- No chat is run by the builder. The lead runs them.
