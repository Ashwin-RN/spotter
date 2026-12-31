# A log, as it works today

Written 28 December 2026, from the code. If you change how a log is read, kept, answered or undone, update this page in the same commit.

## What is running

- One function logs everything a person did, ate or measured: `write_log`. One message is one call, with up to 20 entries.
- What was sent under another name or in the wrong place is put right where only one reading fits. Else the call is refused, and the answer says what to send.
- One wrong entry refuses the whole call. An entry that only lacks something, such as a walk with no minutes, waits, and the rest is written.
- Two things wait for the person's yes: a set over 1.5 times their heaviest of that lift in the last 365 days, and a weigh-in more than 3% from the average of the last 7 days.
- Sets logged on one day go into that day's workout. "Dropped to 60 for 6" is a part of the set before it, so it is 1 set.
- An estimate of a food needs its portion. A food with no figure for a macro the person has a daily target of: the assistant is asked for its estimate.
- The same entry sent twice within 10 minutes is written once, and the answer says so. Sets are written every time, because 3 equal sets are 3 sets.
- The answer says what was logged, then 1 or 2 things worth saying, such as a new best or what is left of today's calories. With nothing worth saying, it says nothing more.
- At most one question a day goes with it, and nothing waits for the answer.
- "Undo that" takes back what an assistant logged in the last hour, in the chat. What it had replaced stands again.

## How it works

| Step | Where |
|---|---|
| 1. The call is read: other names, units, words such as yesterday | `tidy` and `fill`, `app/reading.py` |
| 2. Each entry goes to its kind, and its fields to that kind's names | `route`, `app/log_shape.py` |
| 3. The list is checked whole, so one refusal names every fault | `shape`, `app/items.py` |
| 4. The person's row is locked and every entry is written in one transaction. What waits is held back | `write` and `run`, `app/items.py` |
| 5. One service writes each kind: `lifts`, `food`, `cardio`, `weight`, `measure`, `happened`, `day_facts`, `memory` for a note | `LOG_STEPS` and `STEPS`, `app/mcp_server.py`; `app/services/` |
| 6. What makes a drop a part of its set, and how sets are counted | `whole` and `counted`, `app/lifting.py` |
| 7. A set or a weigh-in that waits: kept as it was said, asked about once, then written by a yes or let go by a no | `app/services/slips.py`; `hold`, `app/services/weight.py` |
| 8. What the log means, in 1 or 2 sentences | `points` and `beside`, `app/services/meaning.py` |
| 9. The one question of the day, with the daily target offered and what they work towards | `app/services/asks.py`, `target_offer.py`, `follow_up.py` |
| 10. The card, for an app that draws one | `docs/card.md` |
| 11. A correction, a delete, and the hour in which a delete needs no page | `edit_entry` and `JUST_LOGGED`, `app/services/entries.py` |

## Why

| Decision | Turned down |
|---|---|
| One function for every kind (the owner's yes, 20 November 2026) | One for each kind. Over 288 test runs a model, one function was right as often on 2 models and more often on the third |
| An entry with something left out waits alone (28 December 2026) | Refusing the rest with it |
| A far weight is asked about | Taking it: 171 kg typed for 71 was a new best and reached a goal |
| A drop is a part of its set (28 December 2026) | A set of its own: 3 sets read as 5 |
| "Undo that" works at once for 1 hour (the owner's yes, 28 December 2026) | A link and a page for something logged a moment ago |
| What a log means is worked out once, for the chat and the card | The assistant's own reading of the figures |

## To add or take away

- **A kind of entry:** a row in `app/shapes.py` when it has the form of a day, an event or a number. Else its fields in `app/log_shape.py` and its step in `STEPS`.
- **A thing worth saying:** a function and its row in `READERS`, `app/services/meaning.py`. The ranks at the top of that file set what comes first.
- **A question:** a row in `QUESTIONS`, `app/services/asks.py`.
- **What an assistant is told:** `WRITE_LOG` in `app/short_list.py`, and the kind's page in `app/guide.py`. Its size is held by a test.
- **The tests:** `tests/test_calls_items.py`, `tests/test_log_and_guide.py`, `tests/test_gym_logging.py`, `tests/test_slips.py`, `tests/test_undo_that.py`, `tests/test_replies.py`, `tests/test_asks.py`.
- **The contracts:** `docs/contracts/log-and-guide.md`, `gym-logging.md`, `macros-and-asking.md` and `switch.md` beside it.
