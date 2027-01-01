# The rebuild

Built on branch `rebuild/spotter-rebirth`, in `main` and on at the live site since 2026-12-24. Spotter's records are on new
tables. This note says what they are. Written 2026-12-19.

**Note, 2026-12-26.** The move is done, and what made it is gone from the code: the mover, the settings that chose a writer, the
old models and, with migration 0038, the 16 old tables. The last commit that has them is `4e4ba23`. Where a section below says
"switched" or "folded", it is about every database there is now. What it says of any other database is how things were.

**Note, 2026-12-28. What to read here.** Code and tests name this file's sections, so they stand as they were built.

| Still how it works | Overtaken |
|---|---|
| How a database stands. What a switched entry has. The bound import, the import page, own exercises, undo, what an import keeps, an import written in parts. What a round trip does not bring back. The import's leftovers. Fewer calls. The page a link opens | "What is built" stops at migration 0035: the last is 0040. What a note holds, in "What a switched entry has" and "Stage 10, notes": `docs/contracts/notebook.md`. The functions' names in "The switched surface": `app/short_list.py`. In package PX-B, that a name new to Spotter is refused in a chat until the person says to keep it: it is kept in the same call, `docs/exercises.md`. In "Stage 10, fewer calls", that a list is written whole or not at all: an entry with something left out waits, and the rest is written, `docs/logging.md`. The table of gaps under package P5. What "Taking the file's" does to a day: the note at the end of this file. Stage 11: 20 functions are offered now, and no site is partly moved |

## What is built

| Stage | Area | Migration | New tables | Setting |
|---|---|---|---|---|
| 2 | Weight | 0023 | fitness_writer, weight_reading, weight_revision, fitness_receipt, weight_proposal | SPOTTER_WEIGHT_WRITER |
| 3 | Measurements, water, steps | 0024 | measurement_event, measurement_revision | SPOTTER_MEASURE_WRITER |
| 4 | Sessions, sets, cardio, climbs | 0025 | activity_session, activity_set, activity_cardio, activity_climb, fitness_revision | SPOTTER_ACTIVITY_WRITER |
| 5 | Food and saved foods | 0026 | food_saved, food_log | SPOTTER_FOOD_WRITER |
| 6 | Goals, routines, the program | 0027 | plan_goal, plan_routine, plan_program, plan_change | SPOTTER_PLAN_WRITER |
| 7 | Private notes | 0028 | memory_note, memory_revision, memory_choice | SPOTTER_MEMORY_WRITER |
| 9 | The record of imports | 0029 | import_batch, import_item, import_stage | none: used once every store has switched |
| 9 | The import page's saved mappings and held-day choices | 0030 | import_mapping, import_choice | none: used once every store has switched |
| 9 | A person's own exercises | 0031 | exercise_alias, and new columns on exercise | none: used once every store has switched |
| 9 | Unknown file shapes, the undo record | 0032 | import_shape_seen, import_shape, import_undo | none: used once every store has switched |
| 9 | One id sequence per switched kind, on PostgreSQL only | 0033 | none | none: a switched process on PostgreSQL needs it |
| 9 | An import written in parts | 0034 | import_run, import_rows, import_part, import_run_exercise, and new columns on import_batch and import_item | none: used once every store has switched |
| 10 | A note on every entry, and private notes with no kind or subject | 0035 | none: a notes column on weight_reading, measurement_event, food_log and activity_climb, and memory_note's kind and subject may be empty | none: used once every store has switched |

## How a database stands

- A database at the last migration has every store and a counter for each kind of entry (`fitness_writer`; on
  PostgreSQL a sequence for each kind gives the numbers). A process starts only at that migration.
- 0038 counts rows before dropping the old tables. If any old row is missing from the new stores, 0038 stops and changes nothing.
  No row was ever copied by the move, so a database moved with entries in it is stopped too. The live one moved empty.
- A new database needs no step of its own: the migrations make its counters.
- The variables in the column Setting above are read by nothing. One left on a server is ignored.
- A counter goes on after the old table's last number, so an old number never names a new entry.
- When the database role may not read what the start checks, the process still starts, and answers `/ready` with `rights`. A process whose database can
  not be reached starts too, says so once in the log, and answers `/ready` with `database`.

## What a switched entry has

- A revision. Every edit, delete and restore moves it on. A caller that sends one is refused when it is stale;
  every page sends one.
- Water and steps are kept as events in a day: a total replaces the running value, an amount adds to it. Events
  with a time go in time order, then those without one in the order they were logged.
- A set can carry its number in the session, so the same set sent twice is written once.
- A keyed write that is sent again returns the first answer.
- A goal, a routine and the program keep each change as a version, so the last one can be undone. A change of a
  goal's target, date or status, or of the program's name, start or weeks, is also kept as a dated row in
  plan_change, which stays after the versions are gone. Targets stay on the account: they are settings.
- A note keeps its versions in memory_revision, never in fitness_revision, for 90 days. Two choices, keep and share,
  follow the boxes ticked when joining until the person chooses. Keep off erases nothing. The person's own notes page needs keep only; the assistant reads notes only
  with share on too. The export carries notes only when the person ticks Include my private notes.
- Every change of the two choices empties the answers kept for the person's write keys. The health purge turns both
  choices off and moves their revision on; it never deletes the row, so a Settings form from before stays stale.
- An edit corrects a note: its text, kind, subject, lift, part of the body, date, an intention's day, until or
  state. A note that changed is a new note that replaces the old one.
  Note, 2026-12-31: a new note from an assistant replaces no other. The old one is ended with `edit_entry`.

## The switched surface (Stage 8)

With every store switched, the six areas and notes, an assistant reads a surface of its own. Every other surface,
nothing switched or some areas only, keeps the old one byte for byte.

- Every write answers in one shape: the entry, its `id`, its `revision` and a `summary`. `edit_entry`,
  `delete_entry` and `restore_entry` need the revision the last answer or read gave, and nothing changes without
  it. With none the answer is `missing_field` with the entry as it stands and its revision, to send again, after
  the same checks the call makes (a note's two choices, the delete switch, another account's id); with an old one,
  `stale_revision`.
- New inputs: `get_data` takes up to 5 `queries` in one call, and area `context` reads the person's notes;
  `get_progress` takes `plan` (a lift's plateau review), `recovery_gap`, and the climbs by `from_date`, `to_date`
  and `scale`; `get_progress`, `get_trends` and `get_goals` take `context` true, which adds the notes that fit when
  the person shares them and nothing otherwise; `find_food` takes `repeat`; `get_log` takes `before`.
- The words: the server's instructions, every function's description, `guide`'s bodyweight and context topics and the
  can-and-cant file (`docs/can-and-cant-switched.md`) are written as one whole in `app/agent_text.py`. The
  instructions stay under 4,096 characters.
- `SPOTTER_DIAGNOSTICS=1` adds a few allowlisted labels to a call's row on this surface (the guide topic asked,
  whether notes were asked for, the number of queries, a cursor). Off until their wording and how long they are kept
  are reviewed.
- Every eval run is on a database with every store switched, as the live site is. `python -m evals.run --switched` runs
  the rebuild's own cases (`evals/switched_cases.json`) there, on Claude or on Codex. What was measured is in `BUILD_LOG.md` at `56d7812c`, stages 9 and 10.

## Stage 9, package P1: the bound import (2026-12-20)

Live only on the switched surface, every store switched. Every other surface imports as before, byte for byte:
the same answers and the same rows.

- A preview gives a `token`, bound to the account and to the rows as Spotter decided them, for 5 minutes. A write
  with that token writes exactly those rows, or nothing with `proposal_expired` when anything they rest on has
  changed. A write with no token writes nothing: it answers `missing_field` with a fresh preview and its token. A
  token sent again answers `already_done` with its batch. The token is stage 2's weigh-in proposal, made general
  (`weight.pend`, `weight.take`). It rests on each row's outcome, which weigh-ins need a review, the person's today,
  and, with cardio to write, the weigh-ins its calorie estimate reads. Only `import_entries` takes it (and
  `imports.cancel`, for a later page): `log`'s confirm and cancel answer it as expired and change nothing.
- A preview records a batch (`import_batch`, staged). Its write publishes it in the same transaction, with one item
  for each entry written (`import_item`): its kind, id and revision, and the row's source id and occurrence.
  `import_stage` holds the rows of a file sent from the import page (package P4a).
- A row may carry `source`, the export's own id and the app's name, or the call names the app. A source id imported
  before is already there with the same content, and holds the entry it wrote, no other. With other content (a time,
  an unrounded number and notes count too) it is `changed`: listed, never written.
- Two same rows on one day are two entries, told apart by their occurrence. Sent again, both are already there.
- A bound import of any kind may carry any date from 1 January 1900 to today. The person's yes to the preview covers
  old weigh-ins. Ordinary writes, and an import off this surface, keep
  their 2 years. `get_log` and `get_data` reach back to the
  oldest live entry of any store.
- The import limit counts a batch's rows when it is written, never at the preview.
- `app/services/import_undo.py` undoes a batch, from the import page (package P5): entries unchanged since are deleted through the
  delete's own path, and a later edit is kept. A batch older than 90 days is reported as expired and left. Its
  preview gives a code that binds the confirm to that batch; a batch's number is never given again. A confirm that
  reverts nothing leaves the batch published. There is no assistant function for it.
- The purge and the account delete remove every batch, item and staged row. The sweep removes staged rows and
  unwritten batches once they end. Erasure wins over undo.

## Stage 9, package P4a: the import page reads the file (2026-12-20)

Live only on the switched surface. With the rebuild off there is no import page, and on a mixed surface
`/settings/import` is the old upload, as before.

- `app/static/import.js` reads a dropped or picked file in the browser: CSV, JSON (a list, or an object holding one
  list) or a zip of CSV files. The zip is opened in the browser: at most 40 files, 50 MB opened in all, no password,
  no zip inside a zip, and a file that opens to more than it says is refused. A file of at most 20 MB, 200 columns,
  1,000,000 rows, 4,096 characters a cell and 20,000,000 cells in all. Each bound is said when it is hit. The page has
  no `fetch` and no XHR; the file never leaves the device.
- Columns are kept by name and place, so a repeated header (Strava's) is two columns. Hevy (workouts,
  measurements), MyFitnessPal (nutrition, exercise, measurement), Cronometer (daily summary, servings,
  biometrics, exercises) and Spotter's own export are recognised from their headers; Strava's activities are
  recognised and marked to check. Any other file is guessed from its column names. The person sees each column with
  3 values and picks its field or leaves it out, the date format, the time zone and each unit. A unit in a header
  only fills the choice. Exercise names and meals Spotter does not know are asked, never refused on the page.
- Rules: a Hevy set with no weight or reps but a distance or a time is cardio, and its workout stays; a set with
  reps and no weight goes as weight 0, and the page says so; warm-ups are left out unless the person keeps them.
  MyFitnessPal's calorie adjustment rows are left out unless the person keeps them, and its weight file asks its
  unit. Cronometer's `Total` rows and servings file are left out; food comes from the daily summary. Rows left out
  are counted with their reasons in the preview.
- Only mapped columns are sent, as the rows `import_entries` takes, in a hidden field of a normal form post. A
  send takes 1 to 200,000 rows, 500,000 sets and food entries, and 8 MiB of rows, about 150,000 entries; the 200 rows
  of a call do not apply, and every other page keeps the site's 1 MiB request limit. A send past one of these is refused
  with its numbers. One past 2,000 rows or entries, or 10,000 sets, is written in parts (P6, below).
  Measured: a 412-workout Hevy file of 412 sets posts 49,266 bytes; one of 3,708 sets posts 279,574 bytes.
- The server stages the rows (`import_stage`, under a staged `import_batch`) outside the account lock and binds a
  preview for 30 minutes (the assistant's stays 5). The preview counts ready, already there, changed, held, left
  out and invalid rows with reasons and samples, the units, weigh-ins beside the person's own (more than 3% off,
  or more than 2 years old), and each lift's heaviest set beside the person's heaviest of the last 365 days, marked
  past 1.5 times or under half. One yes publishes exactly the staged set, or decides again when anything changed.
  A second yes or a reload shows the batch's status. The rows are kept for 24 hours, so a
  preview that ended can be made again; the write, a cancel and the end of the 24 hours clear them. Nothing is held in the process: a restart loses nothing.
- When the file and Spotter have different entries of the same kind on one day, Spotter's are kept. The preview says how many days and
  links to them side by side; the person may take the file's for a day or every day, or, for weigh-ins, sessions
  and cardio, keep both. Food and measurements are totals and are never added. Taking the file's deletes the
  person's entries of that day and kind through the delete's own path, recorded on the batch, so the batch's undo
  puts them back. When more than a third of the file's days clash, the page says so above the yes.
- With scripts off, the paste box posts its text and the server reads it, with Spotter's own column names.
  (2027-01-01: no more. With scripts off the page says to turn them on, and the server reads no pasted text.)
- Migration 0030 adds `import_mapping` (a person's saved mappings, by a SHA-256 of the headers in order; headers and
  choices only, never a value; at most 50 a person) and `import_choice` (a batch's clash choices). The purge and the
  account delete remove both; a batch's choices go with it.

## Stage 9, package PX-B: own exercises on the import page, in chat and on a page (2026-12-20)

Live only on the folded surface (the rebuild on and every store switched). Anywhere else each answer, page and
function list is as before. Package PX-A made the person's own exercises and their own names for exercises
(`app/services/exercises_own.py`, migration 0031); this package puts them where the person meets a name.

- The import page: a name not on Spotter's list starts on "Keep as my own exercise", with what a set of it records
  (weight and reps, a time, or a distance and a time), guessed from the mapped columns and changeable, and an
  optional "a kind of" link. The other choices are "It is this Spotter exercise", the closest names first and
  never chosen for the person, and "Leave these rows out". A name read for sure, such as Hevy's `Bench Press
  (Barbell)`, is Spotter's as before; `Squat (Machine)` is kept as the person's own. The own exercises are made
  when the person asks for the preview, which lists them, and are taken away again if they cancel or it ends. A name chosen as a Spotter
  exercise is kept as the person's own name for it, so the next file and the chat read it the same way. A plain
  word log would pick for is not kept.
- A column with no Spotter field (Hevy's `exercise_notes`, `rpe` and `superset_id`, or any column the person
  picks) can be kept as a note on the entry, labelled with the column's name and the exercise as the file writes
  it, a value every set shares said once. A Hevy `set_type` other than normal is kept the same way. The note keeps
  its 2,000 characters; past that the end is cut, and the preview says how many entries and characters. Since
  2026-12-22 this is so for every kind: a weigh-in, a body size and a food can keep a column too. Their comment
  column starts on "Leave out" and stays on the device until the person picks "Keep as a note on the entry". Only a
  note the page made is cut, of columns kept or of a day's notes joined; one cell sent as it stands is refused past
  the 2,000, with the reason.
- A Spotter export's `own_exercises.csv` is read back: each own exercise comes back as "Keep as my own exercise"
  with its kind, records and link, each own name under Exercise names, and its sets under it. Only the name, kind,
  records, link and hidden mark are read; never an id, a revision, a time or an account.
- Chat: a name Spotter does not know, on a log of lifts or cardio or on `import_entries`, is refused as before, and
  the fix adds one choice: keep it as the person's own, only when they say so. `log` takes it as `details.own` (a
  name or a list), `import_entries` as `own`. Spotter makes it first, then writes; a name Spotter's list already
  holds is used as Spotter's, and said. A plain word and a name too long to keep get no such choice. A field on two
  functions, not a new function: fewer model-read words.
- `/settings/exercises`, linked from Settings: the person's own exercises with what each records and its link,
  made, renamed, linked, hidden and shown again; their own names, each taken off. A personal lift has its page at
  its own slug, for its person alone; a slug Spotter's list holds stays Spotter's lift.
- An import's heaviest set counts only a weight above 0 kg: a bodyweight-only import says no heaviest set.

## Stage 9, package P5: undo on the page, unknown shapes, the model slot, the export's manifest (2026-12-20)

Live only on the folded surface. Anywhere else the import page, the export, the owner's page and the purge's answer
are as before, byte for byte.

- The import page lists the person's imports, the newest 50: when, the app, what each wrote by kind, and its state
  (Imported, Undone, Partly undone). An import's own address says what it wrote and offers Undo. Undo is two steps:
  the first draws what would happen (what goes, what comes back where the import took the place of the person's
  entries, what stays because the person changed it since, what is past 90 days) with a yes bound by the service's
  code; the yes is a normal form post. After it the page says what happened in counts, from `import_undo`, and a
  batch with any entry kept reads as partly undone. An import is undone once. Another account's import answers the
  same 404 as a missing one.
- Unknown file shapes: when the person maps and previews a file no known signature recognised (CSV or JSON, never
  pasted rows), Spotter counts its shape: a SHA-256 of the file kind and the normalised, sorted column names, one
  row per account with a count and first and last seen (`import_shape_seen`). The names and the mapping confirmed
  are kept readable (`import_shape`) only once 3 different accounts bring the same shape
  (`import_shapes.THRESHOLD`). Never a cell value, a file name or a row. Erasure removes the account's part, and the
  readable names go when the accounts left fall under 3. The export carries none of it. The owner's Accounts page
  lists the readable shapes with their counts.
- Note, 2027-01-01: the model slot below was taken out, with its setting. Nothing called it.
- The model slot (`app/services/import_guess.py`) is built and off. One seam, `propose`, takes each column's name and
  how many of its values look like a date, a number, text or are empty, never a value; its one implementation
  answers not available. `config.Settings.import_model` is off and read from no variable. The page has no button
  for it. The order stays: known signatures, then the code's guesses from names and value shapes, then the person.
  Switching it on would need: the owner's word; Claude API credits and a daily cap, with who pays said; a sentence
  on the privacy page saying column names and value shapes are sent to the model provider on the person's press;
  the key, read in `app/config.py` only; an eval of proposed mappings against the known shapes; and the code
  checking every proposal before the person confirms it.
- The export, on the folded surface: `manifest.csv` (format version 2, the pilot's export counting as 1, and each
  file with its rows) and `import_batches.csv` (each batch: id, times, source, state, the six counts; each item:
  kind, entry id, outcome; never a token, a code or a staged row). README.txt names both. The import page reads
  the manifest for the version and refuses a newer one in plain words; `import_batches.csv` is shown as "Not
  imported: a record of earlier imports", never replayed.
- Added 2026-12-21, on the owner's word: the export on the folded surface also carries `import_mappings.csv`, the
  column choices the person saved on the import page (`import_mapping`, migration 0030): one row a saved mapping,
  in id order, with its fingerprint, shape, the mapping as the JSON stored, and when it was saved and last used.
  README.txt names it and the manifest counts it. The import page shows it as "Not imported: the column choices
  saved on the import page": an import never reads it back, as the importing account keeps its own and saves new
  ones as it reads each file. Off the folded surface, and in the legacy export, there is no such file.
- Migration 0032 adds the three tables.

| Gap | Stage |
|---|---|
| `edit_entry` takes no unit for a body size: one logged in inches is corrected in cm; the whole eval set not run on the switched surface | 8 |
| Import: off the switched surface, a confirm can write a row its preview skipped; the model slot is built and off | 9 |
| Pages: no pictures taken of the stage 3 to 5 changes; no length display setting; cards | 10 |
| The final clean-up: take out the old path once the new one is proven, merge functions that do one job twice, drop steps that do nothing, count the code | after the live move |
| Real assistant hosts; an audit of stages 1 to 9 | after 11 |

Note, 2026-12-31: `edit_entry` takes `unit` in for a body size, so one said in inches is corrected in inches.

Tests owed with them: isolation for the stage 3 to 5 tables as deep as weight's;
a held and then confirmed mixed import on switched measurements; page pictures.

## Stage 9, fix job F: an import keeps what it reads (2026-12-20)

Live only on the folded surface, on the page and in a chat alike. Anywhere else an import is as before, byte for
byte.

- Food: an entry keeps its protein, carbs and fat in grams and its portion, each as the file gives it. Nothing is
  estimated or worked out on import. A macro the file leaves blank stays unknown, never 0. Another app's macros are
  its own numbers, so they are not marked as estimates. A MyFitnessPal or Cronometer meal total keeps its macros
  beside its calories. The page offers the macro columns and picks them where the name is plain, such as Protein,
  Carbs or Fat (g), and a portion with its unit, such as Lose It's Quantity and Units.
- Who gave a number: a Spotter export's entry comes back with its own source (`you_said`, `claude_estimate`,
  `saved_food` with its servings, `usda` with its grams and USDA id) and its macros' mark. Another app's file is
  stored as `you_said`, as an import always was: the model has no value that says "from a file", and the entry's
  `logged_by` of `import` says where it came from. Another app's row cannot send a source, so it can never claim an
  estimate or a saved food. A saved food's id is not kept: saved foods are not imported, so it would name nothing.
- A chat import takes what the page takes: a set of reps, a time or a distance, as `log` does, in the call's units.
  A set's distance needs `distance_unit`. An own lift kept with `own` records what its sets show: reps, a time, or
  a distance and a time. Only the page's sets name their own units. A Spotter export's cardio estimate is kept in a
  chat as on the page.
- A Spotter export's weigh-ins come back with the number and unit each was logged with, read from
  `weight_metadata.csv`, so one logged in lb is in lb again. Water, sleep and resting heart rate in
  `measurements.csv` are read back too.

### What a round trip does not bring back

A Spotter export read into a fresh account and exported again matches, every column of every file, except what is
listed here. `tests/round_trip.py` holds the same list, and the browser round trip and step 7 of the PostgreSQL
rig compare by it.

Not restored yet:

- An entry's earlier versions, kept for its undo: `entry_versions.csv`, `fitness_revisions.csv`,
  `weight_revisions.csv`, `measurement_revisions.csv`. So an entry's `revision`, the count of its changes, starts
  again at 1.
- A measurement's events, `measurement_events.csv`: each day comes back as one event, the day's value in Spotter's
  unit. Water or steps added in parts come back as the day's total, and a size logged in inches comes back in cm.
  Added 2026-12-22: a day comes back as one entry, and the notes of its entries come back on it, a line each, in the
  day's order. `measurements.csv` has one row a day and gives no note: a measurement's note is in
  `measurement_events.csv`, which the import page reads beside it.
- Climbs, with their names and styles: `context_climbs.csv`, `climb_metadata.csv` and `athlete_context.json`.
- The time of day a weigh-in or a food entry happened, `occurred_at` and `original_time` in `weight_metadata.csv` and
  `food_entry_metadata.csv`: they come back with their dates only. A workout and a cardio entry come back with the time
  they began.
- The time zone an entry's day was taken in, `zone`: an imported entry takes the importing account's zone.

Not brought back, by design:

- The account and its settings, `account.csv`: the new account keeps its own identity and rights.
- Goals, routines and the program (`goals.csv`, `goal_metadata.csv`, `routines.csv`, `routine_metadata.csv`,
  `programs.csv`, `program_metadata.csv`, `plan_changes.csv`), saved foods (`saved_foods.csv`,
  `saved_food_metadata.csv`) and private notes (`context.json`, `context_notes.csv`, `context_versions.csv`,
  `context_permissions.csv`, `context_actions.csv`): an import brings entries only.
- `feedback.csv`: notes sent to Spotter's maker, not the person's entries.
- `import_batches.csv`: the record of earlier imports is never replayed, and the new account holds the record of
  this import.
- `import_mappings.csv` (added 2026-12-21): the column choices saved on the import page are never read back; the new
  account saves its own as the import page reads each file.
- `import_unwritten.csv` (added 2026-12-21): the parts of an import not yet written are a record and are never
  replayed.
- What a person said of a day, what happened (an illness, a race) and numbers of their own (energy, a grip test), all in
  `day_facts.csv`, the targets they had, `target_changes.csv`, and what Spotter asked them, `questions_asked.csv`
  (added 2026-12-25): the import page names the first two and says they are not imported. Any other file the export's
  `manifest.csv` names is shown as Spotter's own, never as one to map.
- Added 2026-12-26: the import page says of each of these files, in its own words, that it is not imported: the account,
  goals, saved foods, routines and the program, private notes, earlier versions, climbs, days, events and numbers, and
  targets. Whether climbs, goals, events and numbers are to come back is the owner's choice, not made yet.
- In every file, `id`, `created_at`, `updated_at`, `logged_by` (every imported entry is logged by `import`) and
  deleted entries, `deleted_at`: a deleted entry is never imported.
- `session_id` in `lift_sets.csv`: an id, so each set is compared beside its session.
- `saved_food_id` and `saved_food` in `food_entries.csv`: the saved food an entry came from, which is not imported.
- `rows` in `manifest.csv`: each file's count of rows counts deleted ones too.

## Stage 9, P6 package C: what reads an import written in parts, and its words (2026-12-21)

Live only on the folded surface. Anywhere else nothing below is read or said, and every answer, page and export is
as before, byte for byte. An account with no import written in parts is as before too: nothing of
`app/services/import_parts.py` is called for it.

- The import page's list and an import's own page read its run: the list names a run still being written
  (Accepted, Writing, Waiting, Paused, Undoing) and a finished one with days left for the person ("Imported, 3 days
  to look at"); both carry `progress`, which the page draws. Undo of such an import shows what it wrote and replaced
  so far, in counts, and its yes stops the run: nothing more is written, and what was written is taken back in
  parts. The promise on the page: the whole import can be undone while it is written and for 90 days after, as an
  undo counts entries more than 90 days old as past it.
- The export: `import_batches.csv` gives such an import's state while it is checked or written (checking, ready,
  queued, writing, waiting, paused, undoing), and README.txt then names those states. `import_unwritten.csv`
  (batch_id, part, state, kind, date, values) holds each entry not written yet, still to write (todo) or on a day
  left for the person (review), only when there is one, with its README.txt line then. It is a record, never
  replayed: a round trip leaves it out by design, as it does `import_batches.csv`.
- `get_log`, its older pages and the day page carry `import_note` while an import is still being written for a day
  they show ("An import is still being written for 3 Jan 2016 to 20 Dec 2026: these totals may grow."), and
  `get_trends` while one is written for any day, as its trend and weeks read every weigh-in and workout.
- `import_entries`: up to 50,000 imported rows are written in any 24 hours. A yes past that, or while an earlier
  import is still being written, is accepted whole: nothing is written in the call, the answer has `accepted` true
  and says when Spotter starts, and Spotter writes the rows itself, in parts, after it. `within_import_limit` false
  in a preview means exactly that, no longer a refusal.
- If the person has not chosen after 30 days, Spotter keeps their existing entries for that day. `IMPORT_RUNNER=0` keeps a process from
  writing parts; it is on when the variable is left out.

## Stage 10, the import's leftovers: counts of the file's own rows, and stones on the page (2026-12-22)

Live only on the folded surface. Anywhere else nothing below is read or said. No migration.

- Beside `row_lines` the import page sends `row_files`, the file each sent row came from, when its rows come from
  several (two files share line numbers), and `line_sets`, how many sets each line of a session made, where that is not
  one a line or the session is on more than 50 separate runs of lines. Any other shape of either refuses the send.
- `import_file.file_rows` counts the file's rows from the three, each line of each file once. The preview, a published
  import's page, an import written in parts and the export all read that one count (`import_file.counts_said`).
- A count that cannot be known is never guessed. Where the page did not say what each line made (a page still open
  from before this, a row with no lines), or a day of food was decided in parts, the page says "These counts are not
  exact: some rows of the file may be counted twice or missed." An import from before this says so too.
- A name Spotter does not know is counted by the lines whose sets hold it. Where nothing says which lines those are,
  the page says "in entries made from" the rows of its entries.
- `import_batches.csv` has a last column, `counted_in`: rows of the file, rows of the file, not exact, or rows as sent.
  `FORMAT_VERSION` stays 2: a column is added and none moves.
- The page takes weights in stones: a column in stones, a cell such as 12 st 4 lb, or a column of stones with the
  pounds in a column beside it, sent as one weight. It sends each as written, in `st` or `st_lb`, and never converts
  one: `imports.read_stones` is the one reader. It refuses a number with a part (12.4) sent as `st_lb`, a weight with
  no stones, and 14 pounds or more. A decimal in a column of stones is stones, and the page says so.

## Stage 10, notes (2026-12-22)

Live only on the folded surface. Migration 0035.

- A note on an entry is the entry's own text, up to 2,000 characters, on every kind: a session, a cardio entry, a
  weigh-in, a measurement, a food and a climb. It is edited, deleted, restored, imported and exported with the entry,
  and goes to the assistant with it, private notes on or off.
- A private note is up to 1,024 characters, and may have no kind or subject. Such a note rides with advice for 14 days, then a word or a date finds
  it. A new note from an assistant says what it is about, or is refused with words that say to ask the person.
- `whoami`'s `notes_note` says what to do when the person asks for something to be remembered, by whether they keep
  notes. The Private notes page gives the rule to save in an AI app's own instructions.

## Stage 10, fewer calls (2026-12-22 and 2026-12-23)

Live only on the folded surface.

- `log` works on the first call: no `whoami` and no `guide` before it. Its schema names every field of every kind, a
  note's too. With no time zone set, a log is refused until it is set.
- `app/reading.py` is the one reader of what an assistant sent: other names of a field, a field in the wrong place,
  a unit beside a number, stones, "yesterday" or a weekday. A value is read only when it can mean one thing, nothing
  said is lost, no number is made up and the places agree. A number with no unit is in the person's own unit. A plain
  word for an activity is read when it can be one alone (walk, run, swim, row); bike and treadmill are asked about.
- `app/items.py`: `log`, `edit_entry` and `restore_entry` take `items`, 1 to 20 entries, all of them written or none.
  A kind or a day said once beside them is every item's; an item that says another is refused.
- `get_log` with today in it says where targets and goals stand. A change sent with an old revision changes
  nothing and is answered with the entry as it stands.
- A client may cut a function's schema that is too long: Codex drops the words of one over 5,000 bytes. So names and
  types alone say enough, and a test keeps each function's under that size without its words.
- `evals/jobs.py` counts the calls a job takes. The judge reads a call as the server read it.

## Stage 10, the page a link opens (2026-12-23)

Live only on the folded surface.

- `get_figures` takes `show`, a few words for one thing or several, and a period. It answers in sentences to quote and
  gives one link. `/view` draws the same reads: one page, with no fixed sections. Neither holds a figure of its own:
  both are `app/services/page_reads.py`, over the services that own the numbers.
- What can be asked for is one list, `app/pieces.py`. A row in it adds a thing: its name is then read, linked, compared
  and joined with nothing else changed. A link holds Spotter's own names, days and ids, never a word the person made
  up and never a figure, so it shows the record as it stands whenever it is opened.
- "X by Y" compares two things over the same days, with the number of days on each side.
- A link opened while signed out comes back to its page after the sign-in. An edit or a delete made from the page goes
  back to it. Nothing is logged there.
- `/view` with nothing named is the day: food, lifts, cardio and what else was logged, and the open goal nearest to being reached.

## Stage 11, the pilot's three functions leave the moved site (2026-12-24)

- With every store switched, `review_context`, `query_context` and `record_precision` are no longer offered: the main
  functions have done their work since Stage 8. An assistant is offered 23 functions there, `get_figures` with the 22,
  and the home page counts them. A site with some stores switched still offers the three, until the old path goes.
- The privacy page and the health data policy name what the new stores keep (`docs/contracts/consent-and-policy.md`,
  the note of 2026-12-24).

## Working rule

Function first. Plain code that does the job. No machinery for a case nobody has seen.

**Note, 2026-12-26 (the figures rebuild).** "Taking the file's" for a day now writes the file's changed rows of that day too, which were only shown before: the day is what the file says, and the review shows the number that will be there. The file replaces every live entry of that kind on that day, including entries it matched and entries edited since. The undo brings all of it back.
