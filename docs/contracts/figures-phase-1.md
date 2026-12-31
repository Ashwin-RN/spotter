# The figures rebuild, phase 1: answers that hold

Approved by the owner on 24 December 2026, with the plan's numbered list. The live site runs on the new stores since that day, so what merges is live.

**Goal: Spotter knows what kind of day it was, never reads silence as "it did not happen", and never shows luck as a difference or a guess as a date.**

## A. Rules over all

1. "Nobody said" is not "it did not happen", and is never guessed. A day, a week or a range nobody can speak for is named as such, with its count.
2. Every number is worked out in Spotter's code. An answer that lacks something names it, so that the assistant knows what to ask the person.
3. No result field is removed, renamed or made required. A field with a wrong value gets the right one; new facts go in new fields that are null by default.
4. A sentence and the picture beside it come from one working.
5. The cause is fixed, not the case: one rule that is true of every record, in one place, that lets the case come out right by itself. Code that catches one case and mends it is not built. Where no such rule is found, the hand-over says so and the owner decides (his word, 2026-12-25; it holds for what was built before too).
6. Shared rules live once: `app/day_rules.py` says where a record breaks off (over 21 days and over 3 times the usual gap) and which food days count.
7. Code that runs with no store switched is run by nobody now. It is touched only where both sides share a file, and stays right.

## B. The pieces

### 1a. What kind of day it was

- `app/shapes.py` is the one list. A row for each kind: its name, its shape (`day`, `event`, `number`), its words, how each is said, how a reader finds it, the sentence when it is empty. Log, read, edit, guide, `get_data`, export, purge and pages read that list, so that one more kind of a shape that exists is a row there. Phase 1 has two rows of shape `day`:
  - `food`: `all`, `part`, `nothing` ("I ate nothing").
  - `training`: `rest`, `missed`, `trained` ("I trained, no details").
- `log(kind="day", date?, notes?, details={about, state})`; several in `items`. One answer for a day and a subject: a second replaces the first, and the reply says what it was. `edit_entry`, `delete_entry` and `restore_entry` take it.
  Note, 2026-12-31: a second answer for a day and a subject is refused, with the first one shown. `edit_entry` changes it.
- A workout logged that day wins over `rest` and `missed`. The entry is kept as said, and the answer names the two.
- `all` with no food logged is kept; its calories are not known, not 0. `nothing` with food logged is kept and not counted as whole.
- Read back in `get_log` (a new key inside a day, only on a day that has one), `get_data` (an area of its own), `get_figures` and `/view`, the day page, the export.
- The seam for the others: `day_facts.said(s, user_id, first, last) -> dict[str, dict[date, str]]`, by subject, live rows only.
- Gone after "stop keeping my health data", account delete and each clean-up, versions included. One test for each.
- On the day page a person sees the kind of day and can delete it. No form in this phase.

### 1b. Old daily targets

- `update_settings` writes the change. The first time a target changes, the value it had is written with no start: "before this date, start not known". Two changes on one of the person's days keep the last. A target cleared is a change to none. The day is the person's own, in their zone then.
- Every reader that judges a past day uses the target it had: the log's day, the answer to an entry logged for a past day, the day page, the 7-day chart and its words, `get_data`, the export, `get_figures` and `/view`. Today is as before.
- The rows are in the export and gone with the account and with "stop keeping my health data".

### 1c. Luck

- `app/chance.py`, pure. `clear(points) -> -1, 0 or 1` from (day, side, value): a least-squares fit of the value on the side and on time; how alike neighbouring readings are, at any gap, read from what is left over; a 95% limit on Student's t, no surer than the number of separate spells behind it (the count of runs of one side, less 2).
- A figure needs 5 days on each side. A claim needs 10 on each side, in at least 4 separate spells on each, a clear difference, and one bigger than the thing's small change.
- Small changes: estimated max 4%; body weight 0.5%; tape 1 cm; resting heart rate 3; 100 kcal; protein 10 g; sleep 30 minutes; steps 1,000; volume, minutes and kilometres 10%; 2 sets a week for a muscle. A thing with none has no claim.
- Proof: over the 168 sorts of record of the trial, at 10, 20 and 30 days a side, a false claim in at most 8% of any sort. A true gap of 300 kcal found at least 75% of the time with 30 days a side, unless the habit runs in whole weeks.

### 1d. Comparisons

- Four groups of days: with; known to be without (said to be rest or missed; for a new best, a day that lift was done with no best); other training logged and none of this; nobody said. The last two are named with their counts and are never in "without". Lifting, cardio and climbs are training; "a workout" stays lifting. For food, sleep, water, steps and the like, a day with none logged is a day nobody spoke for.
- `trained` counts as a workout, and as not known for anything narrower: one lift, running, cardio, climbs (1p).
- Under 5 days on a side: the day counts, no averages. 5 to 9, or too few spells: both averages and "too few days to tell". From 10: "tends to be higher" or "lower", or "no clear difference". The record does not say why, and the answer says that.
- When fewer than 5 days are known to be without and at least 5 are days nobody spoke for: both averages, the second named "days with none logged", no claim, and what would settle it: naming the rest days.
- Asked either way round, the claim is worked out for the way that has enough days. Nothing is said twice.
- "X the day after Y", "X two days after Y" and "X at the next session after Y", in `show` and in a link.
- A food figure leaves out the days `day_rules.food_days` leaves out, and says how many.
- One mark a day in the picture, with the group's average as a line: not two bars.
- Proof: a mean gap of 285 to 315 kcal with 0, 10, 30 and 50% of workouts not logged, 7 of 10 rest days named; no claim at all when none is.

### 1e. Charts and weekly averages

- A week with nothing of any kind of training logged and no day said is a week nobody spoke for: a hollow mark, no value. A week with other training and none of this is a 0 of this. A week is a true 0 when each of its days is logged or said.
- "a week" is over the weeks that can be spoken for, and the sentence gives how many can not. Someone who trains every second week is told of the weeks between, not that they train every week. `get_trends`, `get_figures`, `/view`, `/progress` and the lead of the day page use one count.
- A line stops at a break (`day_rules.runs`) and starts again after it.
- A chart's height covers at least 4 small changes of its thing.
- Proof: 180 minutes, not 150, with 2 of 12 weeks empty; a wobble of 0.1 kg under 10% of the height.

### 1f. Looking back

- For a period that ended before today, goals and bests are as they stood on its last day: goals found, named and ordered by what they were then, those made since left out, those closed or changed since as they were. "Reached" only if it was by then. "Best set by 30 Jun".
- The cut is made where the rows are read, not where they are said.
- Proof: June exact for every kind of goal, and for a goal renamed, retargeted, closed, and made since.

### 1g. The day a goal is reached

- `app/finish.py`, pure. From the readings since the last break (`day_rules.current_run`), at most the last 26 weeks and at least 42 days where there are that many.
- The days and the status are one chance: how likely the person is to stand at the target by a day. The first day is where it is 1 in 10, the middle where it is even, the last where it is 9 in 10 with 10% of the pace taken off the way to the target, whichever way the pace goes.
- The chance comes from a local linear trend: a level that wanders, moved on by a pace that can itself move, each reading a swing off the level. The equations are on the page of [statsmodels' UnobservedComponents](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.structural.UnobservedComponents.html), opened 25 December 2026, which names Durbin and Koopman, Time Series Analysis by State Space Methods, 2nd edition, 2012.
- It is told as two stories, one in which the pace holds and one in which it is free to move. Each counts by how well it told every reading from the ones before it. That is Spotter's own step: the page works out one size of move by fitting it. The two sizes were picked on made-up people, and the figures below are from others.
- It took the place of a random walk over stretches of the history on 25 December 2026. That one held a pace that had changed, and stayed changed, for chance: a squat up from 81.7 to 116.7 kg in 9 weeks and flat for the 7 since was "on track" for 150 kg in 12 weeks (`tests/test_sixteen_weeks.py`).
- For a lift the range aims at the best of 28 days, as "reached" does, and its first day at the furthest a best has stood above the level. Each reading is measured against the level looked for on its own day, so a rise that slowed or a slide is not taken for a swing.
- No day at all with fewer than 6 readings, or readings over less than 4 weeks, or when the record has gone silent. No day further off than twice the history. A last day for a lift only after 12 weeks.
- New on each goal: `projected_range` {`from`, `to` (null: no last day can be given), `days_of_history`} and `projected_note`, the sentence. `projected_date` stays: the middle, or null.
- `status`: `behind` when the chance to be there by the person's date is under 1 in 4, the same chance the days are read from. One rule for every kind of goal. A date that is past is asked first: not reached, it is `behind`, whatever the goal's age and however few the entries. Flat or moving away has no chance: the working puts the measure no nearer the target twice the history ahead than it is today. In a goal's first 4 weeks, its date still to come, never `behind`: `not enough data`. No new word for `status`. It took the place of rules by kind of goal (`LATE`) on 25 December 2026.
- A first day with no last day is not said when it is nearer than a third of the way to the middle day: it narrows nothing. The sentence says that no day can be given yet, and `projected_range` and `projected_date` are null. The status still reads that first day.
- The pace on a card is the straight line through the entries: what has been. The days do not rest on it at all. So their sentence does not name a pace. It opens "Going by the entries so far", or "Going by the last 16 weeks" (`finish.going_by`).
- The dotted line of a goal's chart is of the same working (`finish.line_to`): it meets the target on the middle day, and with no middle day given it runs to the goal's date, to where the measure is as likely above as below. The card says "Going by your entries, the target is likely reached by the date" when the middle day is by that date. On track with a later middle day, or none, it says that the target can still be reached. `projection.projected` is where the same working puts the measure on the goal's date (`finish.stands`), null once that date is past. A lift's page draws a line only where the goal's card does (`charts._projection_end`), to that figure.
- "Reached" for a lift stays one session at the target, and the answer names that session and its day.
- Words on the Goals page, the goal chart, `/hi`, the home page's example, both can-and-cant pages and the functions' own.
- Marks: the true day before the first day in at most 10 in 100 (lifts 15); from halfway on, inside at least 80 in 100 of the ranges with both ends (lifts: goals of 1 year). People exactly on pace told `behind`: at most 10 in 100 for body weight, 15 for lifts, times and measurements. 3 years: the share that gets a day at all, as it is.
- Proof, 25 December 2026, on made-up people who slow down, stall, stop for 3 weeks, start fast, change pace, log daily or once a week, or swing nearly twice as far: 1,350 at each point, and 400 exactly on pace for each way of logging. Goals of 2 months, 3 months, 1 year and 3 years, asked at a third, half and two thirds. Slowing is Hall 2011's and a lift's swing Halperin 2022's (phases 3 and 2 name them). How far a weight, a time and a waist swing is picked. Old is the rule of 24 December, stretches the one between, now the rule as built. All in 100:

| Old, stretches, now | Weight | Lift | Time | Waist |
|---|---|---|---|---|
| True day before the first, all | 5.0, 3.0, 2.6 | 5.9, 2.0, 1.4 | 4.7, 1.3, 0.4 | 5.5, 1.8, 1.3 |
| True day inside, both given | 81.0, 83.9, 82.6 | 93.9, 91.2, 93.9 | 91.7, 81.3, 91.5 | 84.0, 87.5, 87.2 |
| at its worst point, from halfway | 66.9, 67.3, **76.6** | 93.5, 89.6, 92.0 | 91.1, 90.3, 94.7 | 74.5, 73.2, 84.8 |
| Both days given | 10.9, 19.7, 18.5 | 2.5, 2.7, 3.3 | 1.0, 0.5, 0.5 | 4.9, 6.0, 6.7 |
| Any day given | 59.0, 63.3, 62.4 | 30.5, 26.7, 29.4 | 14.3, 6.5, 4.9 | 29.7, 33.4, 35.4 |
| On pace, told `behind`, at its worst, whichever way they log | 26.8, 10.8, **13.8** | 45.0, 14.2, **16.2** | 54.0, 26.2, **26.5** | 12.0, 13.2, **15.2** |

- Told `behind` on straight made-up lines, 1,000 a case, asked at half and at two thirds of the goal. Late: late by half the time left. Still: no move in the last third.

| Old, stretches, now | Weight | Lift | Time |
|---|---|---|---|
| 2 months, on pace, half | 19, 10, 10 | 18, 10, 10 | 18, 9, 10 |
| two thirds | 15, 10, 10 | 45, 19, 20 | 45, 19, 21 |
| 2 months, still, half | 61, 35, 39 | 22, 11, 12 | 24, 12, 13 |
| two thirds | 82, 60, 70 | 60, 28, 32 | 61, 31, 35 |
| 2 months, late, half | 48, 30, 30 | 21, 11, 11 | 22, 11, 12 |
| two thirds | 51, 35, 39 | 54, 24, 28 | 54, 26, 28 |
| 1 year, on pace, half | 5, 3, 2 | 15, 10, 11 | 17, 8, 11 |
| two thirds | 4, 4, 2 | 16, 13, 15 | 19, 12, 14 |
| 1 year, still, half | 100, 100, 95 | 94, 93, 94 | 89, 85, 89 |
| two thirds | 100, 100, 98 | 99, 99, 96 | 99, 99, 97 |
| 1 year, late, half | 82, 100, 100 | 71, 86, 88 | 68, 75, 77 |
| two thirds | 80, 100, 100 | 69, 82, 86 | 68, 72, 77 |

- The ceiling. In a goal of 2 months, at two thirds, no rule can tell late people with a lift or a time as often as the old one did, less 5 in 100, without telling 37 in 100 on pace with a lift that they are behind, and 39 with a time. For people who have stood still it is 28 and 35. That is for the best test there can be, one that is told the true start, the true swing and which two paces to choose between (Neyman and Pearson's). The old rule told so to 49 in 100 on pace.
- Far readings. A reading that lands more than 1.5 swings from where it was looked for counts for less, the further the less, so one light day does not read as a new pace. The limit is Huber's (Robust Statistics, 1981), at the 1.5 that [huber() in R's MASS package](https://stat.ethz.ch/R-manual/R-devel/library/MASS/html/huber.html) has, opened 25 December 2026; statsmodels has 1.345, and 1.345 and 1.5 come within 3 in 100 of each other here. On pace in a goal of 1 year, the last reading 4 swings to the wrong side, told `behind` (stretches, now): weight 10 to 11, 4 to 6; lift 31 to 37, 20; time 30 to 35, 16 to 20; waist 32 to 34, 25 to 29. Without it a lift was 62 to 69. In a goal of 2 months at two thirds it does not help a lift or a time: 70 and 71, 70 and 68. Run times get both days in 0.5 in 100 cases, as with the stretches (goals of 1 year: 1.8, now 2.0), and any day in 4.9 (6.5 before).
- What gets worse than with the stretches:
  - A wild entry in the middle, 8 swings to the wrong side, in a goal of 1 year: on pace told `behind` 6 to 8 in 100 with a lift (1 to 2 before), 6 with a time (2), 4 to 6 with a waist (2 to 3). It counts for less now, so it no longer widens the days.
  - On pace, told `behind`: at worst 3 in 100 more with a weight, 2 with a lift or a waist. In goals of 1 year 1 to 4 more with a lift and 2 to 4 with a time.
  - Standing still in a goal of 1 year: 95 in 100 weights are told at halfway (100 before), 96 lifts at two thirds (99).
  - A slow wave in the readings can read as a new pace, and the days then stand far from where the card's pace points.
  - Flat readings from before the goal was set read as a pace that has changed. With 10 weeks of them, on pace told `behind` at worst: weight 40 (27 before), lift 22 (22), time 52 (55), waist 34 (27).
- Changed the same day, after an outside review: what is flat or goes away, what a best is measured against, what slower means, `projected`, and a date that is past. Beside the rule before it, on new made-up people. The tables above are from before.

| Before, after | Weight | Lift | Time |
|---|---|---|---|
| Told `behind`: 2 months, on pace, half | 7, 8 | 10, 10 | 7, 7 |
| two thirds | 11, 11 | 23, 21 | 24, 23 |
| 2 months, still, half | 42, 42 | 14, 14 | 16, 14 |
| two thirds | 66, 66 | 34, 34 | 36, 35 |
| 2 months, late, half | 31, 31 | 13, 13 | 11, 12 |
| two thirds | 41, 41 | 30, 29 | 26, 25 |
| 1 year, on pace, half | 2, 2 | 12, 7 | 10, 6 |
| two thirds | 2, 2 | 18, 9 | 14, 7 |
| 1 year, still, half | 94, 94 | 94, 93 | 87, 86 |
| two thirds | 98, 98 | 96, 96 | 97, 98 |
| 1 year, late, half | 100, 100 | 88, **84** | 77, **71** |
| two thirds | 100, 100 | 89, **80** | 78, **68** |
| True day before the first | 2.4, 2.4 | 1.4, 1.0 | 0.1, 0.1 |
| True day inside, both given | 84.2, 84.2 | 94.2, **90.8** | 97.6, **90.9** |
| Both days given | 17.8, 17.8 | 3.3, 3.6 | 0.5, 0.6 |

- A fast start, 36 kg in 8 weeks for a lift, and then no move, with real swings, the date 12 weeks off. Told `behind`, before and after, 500 a case; the other kinds in the same proportion:

| Before, after | Weight | Lift | Time | Waist |
|---|---|---|---|---|
| 4 flat weeks, 2 kg short | 2, 58 | 2, 49 | 1, 28 | 3, 28 |
| 6 kg | 4, 61 | 7, 54 | 3, 35 | 3, 27 |
| 12 kg | 10, 61 | 12, 56 | 6, 38 | 3, 25 |
| 6 flat weeks, 2 kg short | 1, 55 | 3, 51 | 2, 42 | 5, 39 |
| 6 kg | 5, 54 | 6, 55 | 4, 48 | 9, 39 |
| 12 kg | 13, 52 | 19, 61 | 11, 50 | 16, 38 |
| 8 flat weeks, 2 kg short | 2, 51 | 4, 50 | 3, 39 | 10, 39 |
| 6 kg | 5, 50 | 9, 54 | 5, 50 | 15, 44 |
| 12 kg | 19, 52 | 20, 53 | 13, 51 | 20, 46 |
| 8 weeks sliding, 6 months to go | 5, 79 | 9, 78 | 5, 74 | 19, 58 |
| 18 months to go | 0, 80 | 1, 81 | 1, 75 | 14, 57 |

- What these leave open. About half of those who stand still after a fast start are still "on track": with real swings a flat stretch reads as a small rise as often as a small fall, and the pace that is free to move leaves a wide chance 12 weeks on. A lift said to be possible "today" though it stood 6 kg short for 8 weeks: 84 in 100 before, 6 now.
- What gets worse: in bold. Goals of 1 year with a lift or a time: late is told less often, by 4 to 10 in 100, and on pace is wrongly told `behind` less often, by 4 to 9. A straight line under a level that wanders put a lift's best too low, 2.5 kg where it stood 3.5 on made-up lifts that swing by 2.5, and so asked too much of everyone. It is 3.3 now.
- What is in bold in the first table misses its mark. No mark covers a goal at a third of the way or one of 3 years, and both days hold less there: 39 in 100 weights in a goal of 3 months (56 people), 44 in one of 1 year (109).

### 1h. Calories that keep weight steady

- Counts the days `day_rules.food_days` gives. Under 14 there is no figure, and the answer says which days were left out and how many more are needed.
- Proof: within 60 kcal of 2,500 with one or two part days a week, marked.

### 1i. The slip check

- A lift said through an assistant, a new set or an edit, over 1.5 times the person's heaviest of that lift in the last 365 days, waits for a yes. A lift with no history does not wait. The other sets of the call are saved.
- It waits as a doubtful weigh-in does, in `weight_proposal`, with no end: until it is answered. The day page shows it with a yes and a no.
- A yes for lifts and a yes for weigh-ins are separate, each answered by its own kind. The answer itself says what to send, since an assistant with the old instructions knows only the weigh-in's.
- How it waits, and what a yes covers: 1p, which takes the place of what this piece first did.
- It is in no best, goal, chart, figure, count or export until the yes. It goes with the account and with "stop keeping my health data".

### 1j. One question at a time

- Two questions: "Is that everything you ate today?" after food logged that day, and "Was Tuesday rest, or missed?" about the latest usual training day with nothing logged or said. At most one a day in all, in the answer to a write that is about something else. It is an offer to the assistant, in its own field, not a step.
- Not answered by the time that question would next be asked is a skip. After 2 skips in a row it is not asked again. Saying either thing unasked counts as an answer.
- Kept: which question, about which day, when, and whether it was answered. In the export; gone with the account and with "stop keeping my health data".

### 1k. Three clear refusals

- A thing `get_figures` can not show gets one of three: "Spotter keeps that: use this function" with its name; "Spotter does not keep that"; "I do not know that word", with the closest names. "last month" and other periods in words are read as what they say, never as another period.
- A list of about 30 words, each with its one right answer, is the test.

### 1l. Four calculations

- A limit the person names: "bench after nights under 6 hours". This week or month against the one before it, and any two periods. Now against before the last break. A day or a value ahead with no goal set, by the rule of 1g.
- Each by the rules of 1c to 1e: counts, small changes, groups nobody spoke for.

### 1m. Today is not over (added 2026-12-25, on the owner's yes that day)

- Found on the pages' pictures: 2,000 kcal eaten every day and only breakfast logged today gave 1,771 for the last 7 days, and 1,924 as the calories that keep weight steady.
- What adds up through a day is food with everything in it, water and steps. An average of one, a comparison, a week's mark in a line and the calories that keep weight steady leave today out until it is over by the person's own date. Food counts as soon as they say `all` or `nothing` of today. Nothing else is left out: a weigh-in, a night's sleep, a workout is whole when it is logged.
- Today itself is always shown: asked for alone, against another day, in `get_log`, on the pages, against its target. Where one figure is of today alone, it says "so far".
- The answer says it: today, not over yet, is left out. When today is all there is, there is no average: today's figure so far, and that it is today's.
- The windows stay as they are: 7, 21 and 28 days ending today. The counts beside a figure are of the days it rests on.
- On the switched stores alone, as 1h. No field goes; none is needed.
- Proof: for a person who eats the same every day, each average and the steady-weight figure are the same number at breakfast, at noon and at night.

### 1n. A switch for the questions (added 2026-12-25, on the owner's yes that day)

- A setting of the account, on for everyone until they turn it off: "Let Spotter suggest a question". On Settings, with one line that says what it does. An assistant can set it too, when the person says so ("stop asking me that"), by `update_settings`.
- Off: no question is offered and none is written down. What a person says of a day unasked is kept as before. Two skips in a row still stop a question of its own.
- Turned on again, a question that skips had stopped may be asked again: the person asked for it. The time of that yes is kept, because the rows read the same before it and after.
- It is a setting like the others: in the export and in what an assistant reads of the settings, gone with the account, kept by "stop keeping my health data". The choice is a table of its own in 0036, which is not live yet: a column on `user` would have broken code that reads an older database.

### 1o. What the 16 questions showed (added 2026-12-25)

The questions of phase 0, asked again on the joined code, left three that Spotter does not answer in full. The assistant then counted or reckoned for itself, and was wrong: 5 and 8 days on target where 17 were.

- **Days on target.** An answer over several days about a thing that has a target says on how many of the days it counts the target was met, each day by the target it had, and names the targets with the day one changed. The six targets are one rule: kcal, protein, carbs and fat by the day; workouts and cardio minutes by the week, over the weeks that can be spoken for. It says what is so ("120 g or more"), with no praise and no blame. A day the average leaves out is in no count. No target on any of the days: nothing is said.
- **A hole in a line.** Where a line over time has a stretch with no figure between two that have one, the words say it, with its days, from the same marks as the picture. That goes for whatever has a line. Many holes: the longest are named and the rest counted.
- **A day ahead is asked for, never reckoned.** What gives a pace or a rate says where the day comes from: `get_figures` ("weight to 78 kg", "squat to 140 kg") or `get_goals`. It stands where an assistant picks its function as well as beside the rate.
- Proof: the three questions pass in 2 of 3 chats on both assistants; the count is right on made-up people whose target changed, was cleared, or was set part way.

### 1p. What two reviews proved (added 2026-12-25)

Two outside readers gave 46 findings on the joined code; each was tried on made-up records before it was believed. These rules put the proven ones right.

**A set that waits**
- The record never holds what nobody said, before the answer, after a yes or after a no.
- One question a call. It names every doubtful weight, each with the heaviest there is of its lift. A yes covers the weights named and no other.
- A log: its other sets are saved. A set that waits keeps the number and the place it was said in, and belongs to the session of its call: the yes puts it there, in that one session, with the call's notes once.
- An edit waits whole. Until the yes nothing of it is written. A no leaves the session as it was, and the answer says how to put the right number in that same set. A yes to an edit of a session that has changed since writes nothing, says how the session stands and asks for the edit again. So does a yes whose session is gone.
- The same call sent again writes nothing twice: while it waits it is the same question, after a yes it is answered as saved, after a no as not saved. A true second set of that weight has a way in, and the answer says it.
- Over 1.5 times is the whole rule: no least step in kg.
- The answer to a yes says what a log's own would: a clash with `rest` or `missed` too.
- A question of 1j is in the first answer of a call alone, never in the kept one that a repeat gets.

**Days**
- One source for the days trained: a logged lift, cardio or climb, or `trained`. The streak, the first workout of a week, the four weeks and the 28 days, `get_trends`, `get_figures` and the pages read it. `trained` is said as a workout of no known kind, never as a lift session; in a week it leaves the count and the minutes of anything narrower not known, never 0. A week that holds some of the narrower thing keeps its figure, since what was logged was done, and the answer then says how many workouts of its days have no details: one note, in the one place that adds the notes to a line, for everything narrower than a workout (settled 25 December 2026). The mark of a week with no figure is called "Not known" in a chart's key, which is true of a week nobody spoke of and of one that holds only `trained`.
- One source for the food days of every average, sum over days and comparison: `day_rules.food_days`, in `get_trends`, `get_progress`, `get_data`, `get_figures` and the pages. A day said `nothing` with food logged is a day that may not be whole: left out and named. Today said `nothing` is over, as `all` is.
- A day said `rest` or `missed` with training logged is a day of other training, never one known to be without.
- `all` with no food logged: what was eaten, what is left and the net are not known, on every page and in every answer.
- Nothing eaten is a figure of 0 that was said: a record that holds only that is not an empty one.
- An average nobody can speak for is not shown as 0. Where a field must be a number, a field beside it says that it is not known, and no page draws the 0.
- A day of a person who moved west is counted once, by the last word said, and the same in every reader.
- Targets are dated by the person's day in the zone the call sets.
- "None logged" is said only where nothing was logged. Where days were left out, they are named.

**Comparisons**
- "The next session": known to be without when each day between the two is known. The first session ever has none before it. What is counted in days is called days.
- A claim needs the step itself to pass the least change that matters, on the side the two averages show. What is claimed is what is seen.
- Two periods are compared by a measure both hold. Days outside them choose nothing.

**Days ahead and limits**
- A measure that is flat or goes away (1g) is `behind`, with no day, also where its readings have touched the target.
- A lift's best stands above its level whichever way the level goes.
- The picture draws a last day only where the sentence gives one.
- A look back at an earlier year gives the year, speaks of the past, and uses the names of then. `get_data` over days that are gone carries the goals as they stood, as `get_figures` does (1f).
- A distance or a weight asked for in a person's unit is met by an entry that says the same in that unit.
- `m` is never months. Two ends said from now are both read from now. A day said with no year is the nearest one there is on the side asked for: before today for the past, after today for what is to come.
- Every line over time breaks at a silence and stands on a height of at least 4 small changes: the small ones on the pages too.

### 1q. The code made general (added 2026-12-25)

The code of phase 1 was read for branches, lists and second paths that stand for one case. What a person or an assistant reads stays the same, but for the two marked lines. Each becomes one rule:

- What a thing is, is said in its own row: its unit, its least change, its plural, whether it is of a night, which figure of it has a least change. No list of names beside the table.
- "The day after", "two days after" and "the next session" are one row each: the days between and the words.
- A sentence is written once by the one that knows what differs. None is mended after, and no number is read back out of a sentence.
- What a line has at each mark, a figure or the reason there is none, is one list, read by the sentence, the picture and the links.
- Points, pace and unit are asked for by thing. Nothing is dressed as a goal to be let in.
- A span of days is handed on as days, not written out and read again.
- A setting's row holds how it is checked, read, written and said. A question's row says what answers it. A kind's row says its key for a day and who edits it.
- An area of data says itself when it is there. One list.
- The export has the same columns for everyone. (Read by people: `account.csv` says `suggest_questions` for all.)
- The other names of a field stand in the one table of such names. (Read by assistants: a name taken before is still taken.)

No general rule was found for four, and the owner kept them (25 December 2026). One has since been found for "behind" by kind of goal, which was `LATE` in `app/finish.py`: one chance for every kind (1g). Three are left: a very near first day with no last day held back (`tells_nothing`), the phrases that name nothing here with where to go (`ELSEWHERE` in `app/pieces.py`), and the patterns that judge the 16 questions (`evals/figures.py`). `tells_nothing` was tried again on the new days: it holds back 12 in 100 body weights, 41 lifts, 57 times and 16 waists, and in 92 to 99 of 100 of those the true day was over twice as far off.

## C. The database: one change, 0036

| Table | Columns |
|---|---|
| `day_fact` | id, user_id (cascade), shape (day, event, number), name (32), on_date, until, word (200), value (floor and ceiling), unit (16), moment (before, during, after), place (32), method (200), notes, and the columns every entry of the new stores has. One live row a person, day and name where shape is `day` |
| `target_change` | id, user_id (cascade), name (one of the 6 targets), value (null: no target), from_date (null: start not known), created_at |
| `question_asked` | id, user_id (cascade), name (32), about_date, asked_on, answered (null: not yet), created_at |
| `question_choice` | user_id (primary key, cascade), suggest (true or false), said_at (when they last said either). One row a person at most; no row means on |

- Down drops `target_change`, `question_asked` and `question_choice`, and refuses while a day fact or a kept version of one is held, or a lift waits for a yes. No older table is altered, up or down.
- The day the phase ships, a build from before it does not start on the changed database. After that, faults are put right forwards.

## D. Packages

Built apart, each in its own worktree from the commit that holds this contract, and joined by the lead.

| Package | Pieces | Owns |
|---|---|---|
| P1 days and targets | 1a, 1b, 1h | `shapes`, `shape_store`, `services/day_facts`, `services/targets`, migration 0036 with its first three tables, `log_shape`, `reading`, `items`, `fitness_store`, `weight_store`, `mcp_server`, `mcp_schemas` (kind `day`), `agent_text`, `calllog`, `services/entries`, `fields`, `data`, `log`, `export`, `account`, `common`, `food`, `web`, `day.html`; `services/trends` and `metrics` for 1h; `charts` for the 7-day chart |
| P2 figures | 1c, 1d, 1e, 1f | `chance`, `services/days` (the seam: `said()` gives nothing until joined), `services/compare`, `services/page_reads`, `pieces`, `_bars.html` and its styles, `charts` for strips and lines, `services/trends` for the weekly count, `services/goals` for looking back only |
| P3 goal dates | 1g | `finish`, `metrics`, `services/goals`, `charts` for the goal chart, `mcp_schemas` (goals), `goals.html`, `hi.html`, the home page's example |
| P4 asking | 1i, 1j | after the join |
| P5 words and calculations | 1k, 1l | after the join |
| P6 today is not over | 1m | `day_rules`, `services/compare`, `services/page_reads`, `services/trends`, the words that go with them |
| P7 the switch | 1n | `question_choice` in 0036, `services/account`, `services/asks`, `services/export`, `settings.html`, the privacy page's line |
| P8 what the questions showed | 1o | `services/page_reads`, `services/targets`, `agent_text`, the words of `trends` and `progress` |
| P9 reply checks | phase 0 | `evals/figures.py` |
| P10 the set that waits | 1p, first part | `services/slips`, `lifts`, `entries`, `weight`, `mcp_server`, `agent_text`, `day.html`, 0036's way down |
| P11 days | 1p, second and third part | `day_rules`, `services/compare`, `trends`, `progress`, `data`, `food`, `log`, `account`, `days`, the pages' words |
| P12 ahead and limits | 1p, last part | `finish`, `chance`, `charts`, `times`, `pieces`, `services/goals`, `data`, `page_reads` |
| P13 made general: figures | 1q, first six | `pieces`, `services/page_reads`, `goals`, `trends`, `charts`, `chance`, `times`, after P11 and P12 |
| P14 made general: the joins | 1q, last four | `services/fields`, `data`, `export`, `account`, `asks`, `entries`, `web`, `mcp_server`, `reading` |
| The lead | the join, the fingerprints, the can-and-cant pages, the first instructions, the privacy pages, dated notes in older contracts, the rule pages in `library/` | |

## E. Tests

- Every new test fails on the code before its piece.
- Each piece is tried on the 12 people: logs everything; forgets a third of workouts; never says what kind of day it was; half-logs weekends; stops for 2 weeks; stops for 5 months and returns; has 1 entry; has 10 years; uses lb; crosses time zones; imported everything; logs nothing.
- The proofs of section B run as tests with a fixed seed where they take seconds, and as scripts of the lead's where they take minutes.
- The edits to existing tests are the owner's list of 24 December 2026, by file and line. A row marked "at build" is reported with its exact new value and left red. A red test that is not on the list stops the package.
- Fingerprint tests stay red until the join.
- 0036 up, down and up on a local Postgres, over written rows, by the lead.

## F. Exit check

- Each proof of section B, with its figure before and after.
- One more kind of shape `day` added in a throwaway copy changes fewer than 10 files under `app/`.
- Every changed page through `tools/ui_capture.py`, before and after on one day, and the pictures opened.
- The 16 questions of phase 0 again: same cases, model, effort and client.
- Two reviewers on a frozen copy.
- The whole suite on a clean export before a push.

## 2026-12-28: a gap is one question, and a doubt says less

The owner's word.

- 1j, the training question: it is about the latest gap in one go, from its first to its last usual training day, up to 6 days back.
  Before, it was about 1 day of it. The answer to it is one call with an item for each day. Days inside an illness or a trip
  the person told of are not asked about. A day nobody spoke of stays not known: never rest, never missed.
- 1i, why a set waits: "180 kg for 5 is far above your heaviest Bench Press in the last year, 80 kg." The rule, 1.5 times, is as it was.

## 2026-12-28: the day the scale first shows the goal

A goal of body weight goes by a smoothed figure, which gets to the target days after the scale does. So the day itself is said.

- The first weigh-in at or past the target since the goal was chosen says so, before anything else: "The scale shows 75 kg, your
  goal weight, for the first time since you chose it. Your smoothed trend is 75.6 kg, and the goal counts as reached once that
  gets there." It is the same for a goal to gain, and in pounds.
- Any later weigh-in says what is left, from the figure the goal goes by, under the name the goals have for it.
- First is read off the weigh-ins as they stand: one that was deleted or corrected away from the target counts no more, and a
  correction of one that was there already is no first.
- What is left never shows as 0 while the goal is not reached: its figures are then shown one step finer.

## 2026-12-28, later: a weight goal goes by the scale

The owner's word: "It's the actual data that we're conveying." It takes the place of the note above it.

- A weight goal is reached the day the scale first shows the target or past it. The reply to that weigh-in says so first: "75 kg:
  you reached your goal, set for Wed 31 Mar 2027." Until then it says what is left, from the latest weigh-in and no average.
- Reached stays reached for as long as the goal is open, also when the scale is back above it. Every later weigh-in says "You
  reached your goal of 75 kg on Thu 19 Nov."
- As before: first is since the goal was chosen, read off the weigh-ins as they stand; and what is left never shows as 0.
- A point about a figure the person never wants brought up is left out also when only what it is about names that figure.
