# The notebook

Note, 2026-12-28: in a call of `write_log` with several `items`, one that only has something left out, such as a walk with no minutes or
an estimate with no portion, no longer refuses the message. It waits, the rest is written, and its row says what to ask. It is sent
alone once the person has said it. Any other fault in an item refuses the message, a note's too, and so does a call in which no item
can be written.

Note, 2026-12-28: the PostgreSQL run that waits in this file was made on 28 December 2026, before the code went live: 64 checks, 0 failed. Notes are on from the day of joining: see `first-chat.md`, A10.

Written 2026-12-27, from the design the owner agreed that day.

**Goal: what a person says about themselves is kept as they said it, with what it is about and how long it holds, in the same message as their workout, and taken back in one step.**

Package 1 is this file. What a read hands over with a question is a later package and is not built here.

## A. Rules over all

1. A note is the person's own sentence. Spotter concludes nothing from it, and no sum is changed by it.
2. A note is found by what it is about, never by its wording. The one exception is the text search a person or an assistant asks for by name (`query`).
3. A message is saved whole or not at all.
4. Nothing is erased but by the person, on their own page. What is dropped in a chat is hidden and can be brought back.
5. A rule is true of every note, in one place. A special case is not built: it goes back to the owner.

## B. What a note holds

| Field, as an assistant sends it | Values | Must |
|---|---|---|
| `text` | The person's words, 1 to 1,024 characters | yes |
| `about` | A list of names, at most 12, each at most 64 characters (caps, not measured). One string is split at its commas | yes |
| `lasts` | `until changed`, `passing`, or a last day as YYYY-MM-DD | yes |
| `kind` | `limit`, `aim`, `trying`, `fact` | no |
| `date` | The day it became true. Today when left out | no |
| `supersedes` | The id of the note it takes the place of | no |

Note, 2026-12-31: `supersedes` is refused. The new note is saved, and the old one ended with `edit_entry`.

**`about`.** A name Spotter knows (a lift or a family of lifts, a part of the body, kit, a figure such as sleep or food, a sort of activity such as run) is stored as that thing. **Any other name is stored as the person's own word,** folded for case and spaces. It is counted, listed and searched like the rest, and the answer never calls it unknown.

**One function says whether two lists of names meet.** Everything that finds a note uses it: a read, the older notes a save names, a drop, and later the read with a question. A lift meets its family and the parts it works; a part meets the lifts that work it, as today; a figure and a sort meet themselves; an own word meets the same word, a last "s" apart.

**`lasts` is stored as it was said.** `passing` goes along 14 days, its first day counted (`LOOSE_DAYS`). A day is its last. `until changed` has no end. One function gives a note's end. After it a note is no longer live, and is still found by subject, by dates and in history.

**Old names still work.** `exercise`, `subject` and `body_region` sent on a save, an edit or a filter are read into `about`. The kinds `constraint`, `intention` and `preference` are read as `limit`, `aim` and `fact`. A refusal names the new ones only.

## C. The database: one migration, 0040, for this package and the two after it

| Table | Change |
|---|---|
| `memory_note` | Gains `about` (text, not null) and `lasts` (`until changed`, `until day`, `passing`, not null). `kind` takes `limit`, `aim`, `trying`, `fact` or null. `exercise`, `family`, `body_region` and `subject` go, with their indexes |
| `memory_revision` | A kept version is read in the new form, whichever form it was kept in |
| `person_order` | New and empty: `user_id`, `place`, `kind` (`goal` or `note`), `ref_id`; one row a person and thing; goes with the account. A later package writes it |
| `activity_climb` | `attempts` may be null. A later package lets one be logged so |

Old rows: the four columns are folded into `about` by the rule in B; a row with none of them gets `general`. Kinds are mapped as in B. `lasts` is `until day` where `until` is set, `passing` where the row was on nothing, else `until changed`.

The frozen part is `migrations/notebook_v1.py`. It imports no app code: the names it needs are written into it. Up and down over written rows of each sort, on SQLite; foreign keys stay off while a table is rebuilt, as in 0035, so no kept version is lost. The way down refuses, with counts and no text, while a row holds what the older form cannot: an own word, more than one name of a sort, `trying`, a row in `person_order`, a climb with no tries.

PostgreSQL is not run in this package. Its run waits for the owner's yes, and the hand-over says so.

## D. Saving

1. **Notes go in `items` with entries.** All of it is one transaction, in `items.run`, under its savepoint. A fault in one item, a note's too, refuses the message and nothing is written; the refusal names each item at fault. One key covers it.
2. **Notes turned off is a choice, not a fault,** and so is a note that could not have been read: with notes off, nothing of a note is judged. The entries are saved, and that item's result says notes are off, on Settings. The same for a save with sharing off: the item answers as `saved_privately` does today, the same bytes whatever is stored.
3. A note alone is sent and answered as today.
4. **The answer to a saved note** says what it will do and until when, that the assistant tells the person in a few words that it is kept and can be dropped, and to ask nothing more about it.
5. **It names what the person said before about the same thing:** up to 5, the nearest subject first, then the newest; live notes and passing remarks both, each with its id, its revision, its day and its words. For an aim, their other live aims too. It says how to end one that is over.
6. A note never goes unasked for what is not theirs or not lasting: a joke, a mood, somebody else's business, or the assistant's own guess. This stands in the guide's page. Nothing tells an assistant to leave out a medicine or a condition the person names, and nothing tells it to ask about one.

## E. Taking back

1. `delete_entry` takes `about` in place of `entry_id`, with kind `context` or no kind. It looks at the person's live notes and at their events (a trip, an illness, a race) that are not over. One that is over is part of the record of its days: it goes by its id.
2. **A match for a drop is the same thing for every name sent,** never something near it: a shoulder is not the lift that works it, and Dubai is not every trip. One match: it is dropped by that call, on any setting for deletes, with no page and no code. The answer says what was dropped, its kind and id, and that `restore_entry` brings it back.
3. More than one, or only near ones: nothing is dropped. Each is listed with its kind, id, revision, day and words.
4. None: said so, with the names their live notes are about.
5. By `entry_id`, a note or an event is dropped at once too, with its revision. Every other kind of entry is deleted as today, on the page.
6. An event has no `about`. It is met by the name of its kind, that kind's other names (`shapes.KINDS`, `finds`) and the words said of it.
7. The delete function stays marked as one that deletes.

## F. Settings

1. Turning notes off saves nothing more and sends nothing more. **It erases nothing.** The person still sees every note on their page. Turned on again, the notes go along again.
2. **Erase all my notes** is a button of its own on that page, with a page to confirm. It does what turning off did (`purge_notes`), and it works with notes on or off.
3. The page, its form and the download show and take `about` and `lasts`. The ticked download also holds the person's order (`person_order`), as it holds every table a person owns. No import reads a note back in, before this package or after it.

## G. What does not change

`context: true` on the reads that have it, `get_data` with area `context` and its cursor, the versions kept (10, 90 days), the write limit, idempotency, the private save's fixed bytes, the health data purge and the account's deletion. The functions stay 20, their names and the 4 that are open in full.

**The size of the list** is held to the one that was tried. The list tried with this notebook on 27 December 2026, with 5 assistants, was 9,873 characters by the measure of `tests/test_short_list.py`; the one before it, 7,873. So `TRIED` there becomes 9,873, and the 500 above it stays.

1 January 2027: the list may be at most 21,000 characters, the owner's limit. It has grown with the look, what a person takes and the corrections. A list this long is not tried with assistants yet.

## H. Files

Free to edit: `app/services/memory.py`, `app/memory_store.py`, `app/items.py`, `app/log_shape.py`, `app/reading.py`, `app/guide.py`, `app/short_list.py`, `app/agent_text.py`, `app/mcp_schemas.py`, `app/mcp_server.py`, `app/context_web.py` and its templates, `app/services/entries.py`, `app/services/happened.py`, `app/services/spells.py`, `app/services/export.py`, `app/services/import_history.py` and the import files that read a note, `app/weight_store.py` (the revision), `app/models.py` or the store of climbs for `attempts` alone.

New: `app/services/subjects.py` (the names a note is about, and whether two lists meet), `migrations/notebook_v1.py`, `migrations/versions/0040_notebook.py`, `tests/test_notebook.py`, `tests/test_notebook_schema.py`.

Another file the change needs: say which and why in the hand-over.

## I. Proof

1. The 18 messages of the 6-week trial, by hand through the functions: each kept as in B, and "The wedding's been called off so forget about that" and "Dubai's off, forget I said it" each take 1 call.
2. "Bench 3 by 5 at 70, left shoulder pinched": one call, two rows. The same with a fault in the note: no rows. The same with notes off: the workout, and the note said to be off.
3. `about` as "bench, shoulder", as a list, and as "travel, Dubai": each finds its note again by each of its names.
4. Notes off and on again: every note is there. Erase all: none, and no version.
5. Up, down and up again over rows of every old sort.
6. Each new test is seen to fail with its rule taken out.
7. Old tests that go red are listed with the reason, by group. None is edited in the build.
