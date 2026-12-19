# The rebuild

Branch `rebuild/spotter-rebirth`. Spotter's records are being moved onto new tables, one area at a time, with the
old tables left in place until the end. This note says where that stands. Written 2026-12-19.

## What is built

| Stage | Area | Migration | New tables | Setting |
|---|---|---|---|---|
| 2 | Weight | 0023 | fitness_writer, weight_reading, weight_revision, fitness_receipt, weight_proposal | SPOTTER_WEIGHT_WRITER |
| 3 | Measurements, water, steps | 0024 | measurement_event, measurement_revision | SPOTTER_MEASURE_WRITER |
| 4 | Sessions, sets, cardio, climbs | 0025 | activity_session, activity_set, activity_cardio, activity_climb, fitness_revision | SPOTTER_ACTIVITY_WRITER |
| 5 | Food and saved foods | 0026 | food_saved, food_log | SPOTTER_FOOD_WRITER |
| 6 | Goals, routines, the program | 0027 | plan_goal, plan_routine, plan_program, plan_change | SPOTTER_PLAN_WRITER |
| 7 | Private notes | 0028 | memory_note, memory_revision, memory_choice | SPOTTER_MEMORY_WRITER |

## How an area switches

- With no setting, every area runs on the old tables, as before.
- An area is switched by `SPOTTER_REBUILD=1`, its setting, and one activation of its store on that database
  (`app/weight_store.py`, `app/measure_store.py`, `app/fitness_store.py`). Weight switches first; every area uses
  the same writer.
- Activation is one way. It records a floor above every old id, so a new entry's id is never an old one, and it
  retires the old table: any insert or update on it is refused. In the same transaction it empties every answer kept
  for a write key, so a write sent again after the switch answers "already done", never with an old id.
- A switch is a deploy: every process is stopped before the activation and started after it. A process started
  before it can still read the old tables over a connection it already holds; its writes to them are refused. A
  weigh-in held for a yes when any store switches has to be sent again.
- Nothing is copied. Rows from before a switch are read only by the legacy export.
- A switched process starts only at migration 0028.
- No area is switched on the live site.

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
  start off. Keep off erases every note. The person's own notes page needs keep only; the assistant reads notes only
  with share on too. The export carries notes only when the person ticks Include my private notes.
- Every change of the two choices empties the answers kept for the person's write keys. The health purge turns both
  choices off and moves their revision on; it never deletes the row, so a Settings form from before stays stale.
- An edit corrects a note: its text, kind, subject, lift, part of the body, date, an intention's day, until or
  state. A note that changed is a new note that replaces the old one.

## Owed to later stages

| Gap | Stage |
|---|---|
| `record_precision` is still its own function; read shapes and descriptions are not merged; a revision is optional over MCP; `edit_entry` takes no unit | 8 |
| Import: vendor mapping, batch undo, a full round trip; a confirm can write a row its preview skipped | 9 |
| Pages: no pictures taken of the stage 3 to 5 changes; no length display setting; cards | 10 |
| The old path is still in the code beside the new one; the old tables; the legacy export | 11 |
| The final clean-up: take out the old path once the new one is proven, merge functions that do one job twice, drop steps that do nothing, count the code | 11 |
| The whole suite on Postgres; deleting an account that holds rows from before a switch, on Postgres; draining old processes before a switch | 11 |
| Real assistant hosts; a cutover and recovery rehearsal; an independent release review | 11 |

Tests owed with them: the whole suite on Postgres; isolation for the stage 3 to 5 tables as deep as weight's;
a held and then confirmed mixed import on switched measurements; page pictures.

## Working rule

Function first. Plain code that does the job. No machinery for a case nobody has seen.
