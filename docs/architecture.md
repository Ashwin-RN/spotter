# How Spotter is laid out for an assistant, and why

Agreed by the owner 2026-12-27. What is marked "agreed" is not built yet: this note changes as each part goes in.

A person talks to their own assistant. Spotter keeps the record, works out the numbers, and hands over only what the job in hand
needs. It runs no assistant of its own. So the assistant's words get better without a change here, and the numbers never depend on it.

## Five layers

| Layer | What is in it | Why it is apart | State |
|---|---|---|---|
| 1. Read at the start | The everyday functions in full, every other as one line | An app reads it in every chat, so each word costs every time | agreed |
| 2. Opened when needed | One page a function and one a kind of entry, from `guide` | A rare job pays for its own words, and only then | built for kinds of entry; agreed for functions |
| 3. Worked out | Every figure, in `app/services/`. Beside a read, a short brief: limits, goals, what the person said lately | Advice fits the person only when what they said travels with the answer | figures built; the brief agreed |
| 4. Kept | The log, dated. The person's own words, dated. How they like to be answered | A new fact ends an old one and does not erase it | log built; one place for their words agreed |
| 5. Traces | Which function, whether it worked, how long, which app. Never what was said or logged | They say what to build next | built; the app's name agreed |

A new sport is a page in layer 2 and rows in layer 4, as climbs are: `log` takes one, and `guide` alone gives its fields. A new job is a line in layer 1. Neither makes the start much longer.

## The functions, by what a person wants

| Category | Functions |
|---|---|
| Write it down | `write_log` |
| Read it back | `read_log`, `get_data`, `what_is_logged` |
| How it's going | `get_figures` |
| Plan | `set_goal`, `save_routine`, `save_program`, `get_routines` |
| Food and names | `find_food`, `save_food`, `list_exercises` |
| Put it right | `edit_entry`, `delete_entry`, `restore_entry`, `import_entries` |
| The person and Spotter | `whoami`, `update_settings`, `guide`, `send_feedback` |

- **In full at the start:** `write_log`, `read_log`, `get_figures`, `guide`. They are the everyday ones, and an extra step there is felt.
  The other 16 are one line each. `log` is to become `write_log` and `get_log` is to become `read_log`: the name says which writes.
- **One parent for how it's going.** `get_figures` takes in `get_trends`, `get_progress` and `get_goals`. They were apart by age, not by job.
  Built: it answers for all three, and `tests/test_one_parent.py` holds each field they give to it, or gives the reason it is left
  out. Agreed: the three come off the list. Until then they stay, with the same numbers.
- **Writing, reading and deleting are never one function.** An app asks a person before a write, and must not ask before a look.
- **One `guide`.** Its topic is any function or kind of entry; with none, it gives the table above as an index.
- **An old name still answers.** An open chat keeps the list it started with.
- **Before a function leaves the list, two tests pass:** each field it gave is given by its new home, and each rule and input it told an
  assistant is told somewhere.

## What never bends

1. Spotter does the maths, never the assistant.
2. Nothing is saved or deleted without the person's say.
3. History is never overwritten: a change keeps the version before it.
4. A person's data is theirs alone.

What a person may bend: tone, how much detail, what an answer starts with, what is never brought up.

## How to add to it

Start with the least, and see what an assistant does with it. Add a line, a page or a function only where a test shows it goes wrong
on a capable model. Prefer a page to a line, and a line to a function.
