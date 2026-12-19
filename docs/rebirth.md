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

## How an area switches

- With no setting, every area runs on the old tables, as before.
- An area is switched by `SPOTTER_REBUILD=1`, its setting, and one activation of its store on that database
  (`app/weight_store.py`, `app/measure_store.py`, `app/fitness_store.py`). Weight switches first; every area uses
  the same writer.
- Activation is one way. It records a floor above every old id, so a new entry's id is never an old one, and it
  retires the old table: any insert or update on it is refused.
- Nothing is copied. Rows from before a switch are read only by the legacy export.
- A switched process starts only at migration 0026.
- No area is switched on the live site.

## What a switched entry has

- A revision. Every edit, delete and restore moves it on. A caller that sends one is refused when it is stale;
  every page sends one.
- Water and steps are kept as events in a day: a total replaces the running value, an amount adds to it. Events
  with a time go in time order, then those without one in the order they were logged.
- A set can carry its number in the session, so the same set sent twice is written once.
- A keyed write that is sent again returns the first answer.

## Owed to later stages

| Gap | Stage |
|---|---|
| Goals, routines, programs and targets are still on the old tables | 6 |
| Notes and their permissions are as the pilot left them | 7 |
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
