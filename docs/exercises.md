# Exercises, as they work today

Written 28 December 2026, from the code. If you change how a name is read, kept or joined, update this page in the same commit.

## What is running

- The list holds 469 lifts and 25 activities, with 1,240 other names. 44 of the lifts are done with a band.
- A name is found in any word order, with short forms, makers, plurals and dictation slips: "reverse curl on an easy bar" is EZ Bar Reverse Curl.
- A lift or an activity that is new to Spotter is kept in the same call, under the person's words: a log, a routine or a goal. It is answered like any other, and has a history, bests, goals and figures like any other. Only that person has it. A refused call keeps no name.
- A new activity has its minutes and distance, and no calorie estimate. The assistant says so only when asked.
- A name that may be a misspelling, of a listed lift or of the person's own, is asked about. A wrong lift is worse than a question.
- A band stores 0 kg. Its colour or strength is the set's `setup`.

## How it works

| Step | Where |
|---|---|
| 1. The list: each lift's name, other names, equipment, muscles, and how its weight counts | `ROWS` and `WORDS`, `app/exercise_rows.py` |
| 2. What a word means in any name: `SAID_AS`, `HEARD_AS` (dictation), `DONE_WITH` (equipment) | `app/exercises.py` |
| 3. A name is read: the person's own first, then the list exactly, then the list by its words, then the person's own by its words | `find_exercise`, `app/rules.py` |
| 4. None fits. Is it new, or must it be asked about? It is asked about in 4 cases: it looks misspelled; it is too short to tell which lift is meant; it is a listed lift with a word on how it was done; or it has a listed activity in it (morning run), because the activity decides the calories | `new_name`, `app/rules.py` |
| 5. A word for another thing Spotter keeps, such as sleep or waist, is no exercise | `new_names`, `app/services/exercises_own.py` |
| 6. It is saved in the table `exercise`, with the person's id on the row, in one transaction with the call | `create`, and `keeping` for a routine or a goal, `app/services/exercises_own.py`; `with_new_names` for a log, `app/mcp_server.py` |
| 7. It may be a kind of a listed lift: the one its name ends in. An axle deadlift is a kind of deadlift, a chin tuck is no chin-up. Your exercises shows the pick, and the person changes it there | `kind_of`, `app/rules.py` |
| 8. What it works is read when it is asked, and kept on no set, so a correction puts every past set right. First what the person said, then the listed lift it is a kind of, then what their assistant estimated. With none of the 3, no muscle is counted, and the figures say so. A sum that rests on an estimate says that too | `works`, `app/rules.py` |
| 9. The assistant is asked for the muscles once, in the answer of the log that made the lift, and only when nobody knows them. It sends them with `write_log`, kind `exercise`, changes them with `edit_entry` and takes the last change back with `restore_entry`. A lift that a routine, a goal or an import made is not asked about | `app/services/own_works.py`; `give_muscles`, `app/services/exercises_own.py` |
| 10. Its volume is the weight said times the reps, never doubled for a pair of dumbbells. What a set records (reps, time, or distance and time) is read from the first sets | `volume`, `app/services/fields.py`; `records_of`, `app/services/exercises_own.py` |
| 11. The person says it is another lift: every set, goal, routine and note moves there, and the name goes on reaching it. If the sets would not mean the same there, nothing moves and the answer says why | `merge_into`, `app/services/exercises_own.py` |

## Why

| Decision | Turned down |
|---|---|
| A new lift is kept with no question, and nothing says Spotter lacks it (the owner, 28 December 2026) | Asking first, or saying "kept as your own": both sounded like a fault |
| Words, not letters, decide. Two lifts that share the same words answer for neither | The nearest spelling: "incline" and "decline" are near |
| A name gives muscles by a rule, and none when in doubt. Then the assistant is asked. Bests never come from either. Of 272 real names, 72 got muscles and 1 was wrong | A lift anywhere in the name: about 1 in 8 was wrong |
| An estimate that a link would outweigh is refused | Keeping it: it would come back by itself the day the link is taken off |
| The person's own name wins when the list gains the same lift, until they merge the two | Moving sets with no word to them |
| No stretches on the list, and no broad jump | A stretch would count as a set for its muscles. A jump is measured by how far, which a number of their own keeps |

## To add or take away

- **A lift:** a row in `ROWS`, after the lifts that are there, and its key in `migrations/notebook_v1.py`, in the part for lifts added later (`_ALONE_LATER` or `_FAMILIES_LATER`). The rest of that file is frozen, as its first lines say. The deploy's `python -m app.exercises` adds it: no migration. Taken out, it is retired and its sets stay.
- **Another name:** a word true of every lift goes in step 2's tables. One true of 1 lift goes in that row's `aliases`.
- **A name people say:** add it to `tests/said_names.py` with the lift it means. A name that is no listed lift goes in `UNLISTED`.
- **The tests:** `tests/test_said_names.py`, `tests/test_new_exercises.py`, `tests/test_matcher.py`, `tests/test_exercise_list.py` (the counts), and `tests/test_own_muscles.py`, `tests/test_own_muscles_sums.py` and `tests/test_own_muscles_calls.py` (the muscles).
- Every rule and older decision: `docs/contracts/exercise-list.md`.
