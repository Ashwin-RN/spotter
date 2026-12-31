# How Spotter is laid out for an assistant, and why

Agreed by the owner 2026-12-27, and built. This note changes with the code.

A person talks to their own assistant. Spotter keeps the record, works out the numbers, and hands over only what the job in hand
needs. It runs no assistant of its own. So the assistant's words get better without a change here, and the numbers never depend on it.

## Five layers

| Layer | What is in it | Why it is apart |
|---|---|---|
| 1. Read at the start | The everyday functions in full, every other as one line | An app reads it in every chat, so each word costs every time |
| 2. Opened when needed | One page for each function and one for each kind of entry, from `guide` | The assistant reads about a rare job only when it needs to |
| 3. Worked out | Every figure, in `app/services/`. Beside a read, a short brief: limits, goals, what the person said lately | Advice fits the person only when what they said travels with the answer |
| 4. Kept | The log, dated. The person's own words, dated. How they like to be answered | A new fact ends an old one and does not erase it |
| 5. Traces | Which function, whether it worked, how long, which app. Never what was said or logged | They say what to build next |

A new sport is a page in layer 2 and rows in layer 4, as climbs are: `write_log` takes one, and the climb's page in `guide` gives every field. A new job is a line in layer 1, in `app/short_list.py`, and its page is made from the function itself. Neither makes the start much longer.

## The functions, by what a person wants

| Category | Functions |
|---|---|
| Write it down | `write_log` |
| Read it back | `read_log`, `get_data`, `what_is_logged` |
| How it's going | `get_figures` |
| Plan | `set_goal`, `save_routine`, `save_program`, `get_routines` |
| Food and names | `find_food`, `save_food`, `list_exercises` |
| Put it right | `edit_entry`, `delete_entry`, `restore_entry`, `import_entries` |
| The person and Spotter | `whoami`, `update_settings`, `set_look`, `guide`, `send_feedback` |

- **In full at the start:** `write_log`, `read_log`, `get_figures`, `guide`. They are the everyday ones, and an extra step there is felt.
  Every other one is a line, and its page in `guide` has its words and inputs in full. `log` is now `write_log` and `get_log` is now
  `read_log`: the name says which writes.
- **One parent for how it's going.** `get_figures` took the place of `get_trends`, `get_progress` and `get_goals`. They had been separate because each was built at a different time, not because they did different jobs.
  `tests/test_one_parent.py` checks that it still gives each field they gave, or names the reason one is left out.
- **Writing, reading and deleting are never one function.** An app asks a person before a write, and must not ask before a look.
- **One `guide`.** Its topic is any function or kind of entry; with none, it gives the table above as an index. A call that is refused
  for what it sent names the page to open.
- **An old name still answers.** An open chat keeps the list it started with. Limits and the call log go by the name a function was
  first given, so both names count as one.
- **Before a function leaves the list, two tests pass:** each field it gave is given by its new home, and each rule and input it told an
  assistant is told somewhere.

## One message, from the assistant to the record and back

| Step | What happens | Where |
|---|---|---|
| 1 | The app's token says whose account it is. Consent and limits are checked, the call is counted | `main.py`, `auth.py`, `mcp_server.py`, `calllog.py` |
| 2 | What the assistant sent is read: a field under another name, or in the wrong place, is put right | `reading.py` |
| 3 | An entry goes to its kind; a question goes to the answers that fit it | `log_shape.py` and `items.py`; `pieces.py` |
| 4 | Every value passes the same checks, from a chat or from a page | `rules.py`, `details.py`, `shapes.py` |
| 5 | One service does the work: it writes, or it reads and works out | `services/` |
| 6 | The sums. They touch no database | `metrics.py`, `lifting.py`, `worked.py`, `usual.py`, `chance.py`, `finish.py`, `around.py` |
| 7 | The figures become sentences, the same ones on a page and in a chat | `services/page_reads.py`, `formatting.py` |
| 8 | For an app that can draw one, a card's figures go beside the answer. The words are the same without it | `services/cards.py`, `services/question_card.py`, `cards/` |

The pages behind sign-in (`web.py`, `view_web.py`, `context_web.py`, `signed_in_web.py`, `charts.py`, `drawn.py`) join at step 4, so a page and a chat can not disagree.

## How one part works today

A short page each: what is running, how it works step by step, why, and how to add to it.

| To change | Read |
|---|---|
| How a log is read, kept, answered or undone | `docs/logging.md` |
| Goals, daily and weekly amounts, body weight, the words on where somebody stands | `docs/goals.md` |
| The list of exercises, how a name is found, a name that is new | `docs/exercises.md` |
| The card after a log, the card of an answer | `docs/card.md` |
| Today, Progress, Goals, Settings and the rest behind sign-in | `docs/pages.md` |
| The public pages | `docs/website.md` |

## What lets the functions work together

- **An id and a revision.** Every write and every read of an entry gives both. Changing, deleting and bringing back need them, so an old
  copy never overwrites a newer one.
- **One name for a thing.** A key such as `lift:back-squat~sleep`, the back squat set against sleep, is what a link opens, what a page draws and what `get_figures` answers. All of them come from
  one list, `pieces.py`: a thing added there is known everywhere.
- **One place for each word an assistant reads:** `agent_text.py`, with the fields' own words in `mcp_schemas.py`.
- **What travels with a read:** where targets and goals stand, what comes next in training, and how the person likes to be answered.
- **What travels with a log:** the 1 or 2 things worth saying about it, the next step if they want one, a limit of theirs that it meets, and at most
  one question a day.

| First | Gives | Then |
|---|---|---|
| read the log, or the write's own answer | an entry's id and revision | edit, delete, restore |
| `find_food` | a food's id | write it in the log, or save it as part of a meal |
| `find_food`, or `get_data` with a word of its name | an earlier entry's id | write it again with `like`, and `times` for more or less of it |
| `get_figures`, goals | a goal's id and revision | `set_goal`, to change it |
| `get_routines` | a workout's or a program's revision | `save_routine`, `save_program` |
| `save_routine` | a saved name | `save_program` puts it on a day |
| `what_is_logged` | the areas and fields that hold something | `get_data` |
| `import_entries`, a dry run | what would be written | the person's yes, then the same rows with the preview's `token` and `dry_run` false, which writes them |
| `delete_entry`, the first call | what would go, and a link. A note, an event, or an entry the assistant logged in the last hour goes at once | the person deletes it on the page |

## Where things are

| Folder or file | Holds |
|---|---|
| `app/short_list.py` | The list an app reads at the start, one line a function, and the names a function had before |
| `app/services/` | One file a subject: `lifts`, `cardio`, `food`, `weight`, `measure`, `happened`, `goals`, `routines`, `programs`, `memory` (notes), `imports`, `data`, `review`; `bears_on` (what goes along with the answer to a question: limits first, then the goals, notes and figures that fit it), `towards` (what a person works towards, in their order), `subjects` (what a note, a goal or a question is about); `filing` (where a wish is kept), `targets` (the 9 amounts of a day or a week), `exercises_own` (names that are new), `meaning` (what a log means), `asks` (the one question a day), `things` (what a person takes, by the names they use), `amounts` (how much of a thing a food or a pill holds, and what a day of it comes to) |
| `app/*_store.py`, `app/models.py` | The tables, one file a store. `migrations/` changes them |
| `app/exercise_rows.py`, `app/services/fields.py`, `app/shapes.py`, `app/pieces.py` | Lists as data: lifts, fields, kinds of day, things that can be asked. Growing Spotter is mostly a row here |
| `app/cards/`, `tools/question_card/` | The pages of the 2 cards, and what the second is built from: `docs/card.md` |
| `app/templates/`, `app/static/` | The pages behind sign-in: `docs/pages.md` |
| `app/site.py`, `app/site_apps.py`, `app/templates/site/`, `app/static/site/` | The public pages: `docs/website.md` |
| `library/` | The rules for answers and pictures. `library/CONTEXT.md` says which file to read |
| `docs/contracts/` | What was agreed for each piece, and what changed since. `docs/contracts/README.md` sorts them |
| `evals/` | Test chats with real assistants. `tests/` is the suite, with no network |

## What a person takes, and what holds it

`write_log` takes it as kind `taken`, a time something was taken, and kind `thing`, something to track. `read_log` and its card give it by the day,
and `get_data` in 3 areas: `taken`, `amounts` and `things`. The rules are in `app/services/`: `taken.py`, `tracked.py`, `things.py` and `amounts.py`. `tracking.py` says what a person tracks, with the figures of the last 7 days.

| Table | A row is |
|---|---|
| `thing` | What a person takes or follows. `sort` is `substance`, what a food or a pill holds, or `own`, what is taken or done. `same_as` is the thing it was joined to |
| `thing_name` | One name of a thing, its own name too. A name is one thing's, for a person and a sort |
| `amount` | How much of a thing 1 holder has: a food, a saved food, a time something was taken, or a thing that is taken. The value is for the whole entry, or for 1 of a saved food or a thing. `source` is `none` where nobody knows, and then there is no value |
| `day_fact`, shape `tally` | One time a thing was taken: which, and how many |

- **No list of vitamins, units or forms.** A name nobody has used works from the first write to the sum. Only mg, mcg and g turn into each other. For any other 2 units Spotter asks
  the assistant what 1 of the new unit is, does the sum itself, and keeps the figure as it was printed.
- **One reader.** `amounts.load` gives the rows of some days and `amounts.totals` what they come to: the total, how much of it is estimated, and how many entries have no figure. An empty sum is empty, never 0.
- **What 1 holds is copied, times how many.** A time something was taken gets it from the thing, and a food from its saved food, or from the
  earlier entry it is `like`. An amount said
  with that entry stands in its place, for that entry alone. A later change of what 1 holds counts from then on, and moves no earlier entry.
- **An earlier entry is filled only where it has no figure,** when what 1 holds becomes known by a label, a join or an undo (`amounts.fill`).
  Each one keeps the version before, and the answer names the days.
- **Adding never writes over a figure. Changing does,** and keeps the version before, with every amount the entry held.
- **A join changes how a thing is read,** and fills what had no figure. Undone, the 2 are read apart again, and what was filled keeps its figure.
  An undo is refused where what it would bring back can no longer stand, such as 2 names that 1 entry now holds both of.
- `plan_goal.thing_id` names the thing of the person's own that a target is on, such as a mineral or a sauna. The 3 columns of `exercise` on muscles are what a lift of the person's own works, and whether they said so or their assistant estimated it: `works`, `app/rules.py`.

## What never bends

1. Spotter does the maths, never the assistant.
2. Nothing is deleted without the person's say. Nothing is saved behind their back: what is saved unasked is said in the same reply, with how to drop it.
3. History is never overwritten: a change keeps the version before it.
4. A person's data is theirs alone.

What a person may bend: tone, how much detail, what an answer starts with, what is never brought up.

## How to add to it

Start with the least, and see what an assistant does with it. Add a line, a page or a function only where a test shows it goes wrong
on a capable model. Prefer a page to a line, and a line to a function.
