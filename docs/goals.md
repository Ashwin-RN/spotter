# Goals, as they work today

Written 28 December 2026, from the code. If you change how a goal is kept, worked out or said, update this page in the same commit.

## What is running

- A person says what they want, in one place, and Spotter files it. Nobody chooses a kind, and nothing is refused for having no number.
- A figure to reach, by a date or with none: 8 kinds, such as a lift, a body weight, a waist or a time over a distance.
- A figure to keep: one limit not to pass, or a range.
- An amount for each day or week: calories, protein, carbs, fat, steps, sleep, water, workouts and cardio minutes. Each target is so much or less, or so much or more, as the person said. With nothing said, calories are so much or less, and so much or more while a goal to gain weight is open. All the others are so much or more.
- An amount for each day or week of anything else a person counts, such as a mineral, alcohol or a sauna: "400 mg", "14 units a week", "3 times a week". They always say at least or at most. A target on something new starts tracking it, and it is tracked while the target is open. What is trained, and what does not add up, such as mood, takes none.
- A day or a week with something not known is in no count of days or weeks met. What is left is then said with "about".
- Words with no number, such as "get abs": a note, while the person has notes on. With notes off nothing is kept, and the answer says so.
- A person's weight is the latest weigh-in, everywhere it is said. A smoothed line is used only inside sums, such as the calories that keep a weight, and is never shown as a weight.
- A body weight or measurement goal is reached the day one entry shows the target, and stays reached.
- Nobody is told that they are behind. They hear how far ahead they are, that they are on the line, or what is left and by when.

## How it works

| Step | Where |
|---|---|
| 1. What was sent decides the place: an amount, words, or a goal by its kind | `app/services/filing.py` |
| 2. A goal is a row of `plan_goal`, and each change of it a row of `plan_change` | `app/services/goals.py` |
| 3. The 9 amounts are the rows of `OF`: the name, whether it is so much or less, or so much or more, when the person said neither, the kind of goal that turns this, and whether it is for a day or a week. Only calories have one: a goal to gain weight. `Aims.side` says which side holds on a day. Each past day is judged by the amount and the side it had | `app/services/targets.py` |
| 3b. An amount of a thing of their own is a row of `plan_goal` with a `thing_id`. `targets.every` gives it beside the 9, and every reader asks that. `stretches` gives what it came to by the day or the week, and what of that is known. What counts, food or not, is dated as a `plan_change` with the field `counts`, so that a later change moves no day before | `app/services/targets.py`, `app/services/amounts.py` |
| 4. Where a goal stands: `goal_numbers` for one to reach, `limit_numbers` for one to keep. Each kind is a row of `KINDS` | `app/services/goals.py` |
| 5. When a goal may be reached, and whether by its date | `app/finish.py` |
| 6. The words: `plan_line`, `progress_line`, `headline` and `told` | `app/services/goals.py` |
| 7. What was missed, and how this person wants to hear it | `app/services/review.py` |

## Why

| Decision | Turned down |
|---|---|
| One way in, and Spotter files it (the owner's word, 28 December 2026) | A function for each kind of wish: people and assistants had to know the difference |
| A goal needs no date (the owner's word, 28 December 2026). With none, its progress shows and nothing says "on track" | Refusing it until a date is given |
| A weight is what the scale said (the owner's word, 28 December 2026) | A 7-day average: it showed a weight that no scale had shown |
| Reached stays reached | Going by today alone: a heavier morning took a reached goal back |
| No word for behind (the owner's word, 28 December 2026). A goal that is not likely to come is never called on track: it says where the pace so far leads | Saying behind, or saying nothing |
| An amount is no goal: it has no start, no date and no pace, and is not among the open goals | A goal with a day that never comes |

## To add or take away

- **An amount:** a row in `OF`, its line in `docs/can-and-cant-switched.md`, a test. This holds only for a figure that Spotter keeps already as a measurement (`MEASUREMENTS`, `app/rules.py`). Anything else a person counts needs no row: it is a thing of their own.
- **A kind of goal:** a row in `KINDS`, and its line in `library/goals.md` and in the can-and-cant file.
- **The words:** the 4 functions of step 6, and nowhere else. The card and the pages take them from there.
- **The tests:** `tests/test_one_way_in.py`, `tests/test_what_is_left.py`, `tests/test_weight_goal_reached.py`, `tests/test_goals.py`.
- **The contract:** `docs/contracts/one-way-in.md`, with what was left for later.
