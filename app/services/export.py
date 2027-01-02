"""Export: everything the person owns, as CSV texts the web zips (decision 10).

export_data(user_id)
    A read. One CSV per table the person owns, plus account.csv and README.txt:
      account.csv, lift_sessions.csv, lift_sets.csv, bodyweight.csv, measurements.csv, goals.csv,
      saved_foods.csv, routines.csv, programs.csv, food_entries.csv, cardio_entries.csv, entry_versions.csv,
      feedback.csv
    - routines.csv: each routine the person saved (contracts routines.md and routines-and-programs.md), its
      items as the JSON stored: a lift's, a hold's, a carry's or a cardio item's shape.
    - programs.csv: the person's program (routines-and-programs.md), one row at most, its blocks as the JSON
      stored: each block's weeks and days, a day a weekday and a routine's name.
    - fitness_revisions.csv: what an entry held before each edit or undo still kept (contract
      edit-history.md): its kind, the entry's id, when, who, why, and the values as JSON (_before): as stored,
      without LEFT_OUT, and with names as the other files give them. A set is {exercise, set_number,
      weight_kg, reps, time_s, distance_m}, null where a version kept before time and distance holds none
      (exercise-list.md R15), and a cardio entry's exercise_id is exercise, as in cardio_entries.csv. A food entry's
      saved food stays an id: saved_foods.csv has it. An id that names no exercise is written as null. The
      person's own letters are written as they are, never as escapes.
    - feedback.csv: each note the person sent Spotter's maker that is still kept (contract feedback.md): its id,
      when, the topic, and the note and its three parts. Never its fingerprint or its request id.
    - Deleted rows are included, with deleted_at; source is included where the table has it.
    - Times are UTC, ISO 8601 with the offset (2026-11-10T08:00:00+00:00). Dates are the person's own.
    - Names, not ids, for what the shared lists hold: a set's exercise, a goal's exercise, a cardio
      entry's activity, a food entry's saved food (its id too). A blank cell is no value. A whole
      number is written without a decimal point (100, not 100.0).
    - Never the owner's id, a duplicate key or a casefolded name: those are Spotter's own bookkeeping.
      The call log is not exported: it holds no content, only that calls happened. Nor are the shapes of files the
      import page did not recognise (import_shape_seen, import_shape: Stage 9, P5): a hash and counts kept to learn
      which apps' exports people bring, not the person's record.
    Rows are in id order. The csv module writes them (RFC 4180: CRLF line ends, quotes where needed).
    - Each CSV starts with the UTF-8 byte-order mark (D16), so a spreadsheet reads it as UTF-8. The web
      writes the text as it gets it.
    - Every number is in kg and km, whatever units the account shows (contract units.md); account.csv names the
      units chosen, weight_unit and distance_unit, blank when none was. A set's time_s is seconds and distance_m
      metres, on every account (exercise-list.md R16); lift_sets.csv has them after reps (R15).
    - Headers are lower snake_case, a fixed-unit number column named with its unit (weight_kg,
      avg_hr_bpm). A text cell that starts with =, +, - or @ gets a leading apostrophe, so a
      spreadsheet shows it as text and never runs it as a formula. A text that starts with an apostrophe
      gets one too, so taking exactly one off gives it back.

Returns {files: {name: text}, rows: {name: count} (every CSV, README.txt aside), summary}.

measurements.csv carries one row a kind and day, the day's value from measure_store.Day, in id order;
measurement_events.csv carries every event, deleted ones included, and measurement_revisions.csv the prior versions
still kept.

context_climbs.csv (and athlete_context.json) carries the climbs. lift_session_metadata.csv, cardio_metadata.csv,
climb_metadata.csv, food_entry_metadata.csv, weight_metadata.csv, goal_metadata.csv, routine_metadata.csv,
program_metadata.csv and saved_food_metadata.csv carry what a row has beside its own file: its revision and, for an
entry, the zone its date was taken in and the time when it is known. fitness_revisions.csv has the prior versions still
kept of every kind but a weigh-in and a measurement, the person's own exercises and names among them, a goal's exercise
by name. entry_versions.csv, which had them before the move, has its header and no row (0038). plan_changes.csv has the dated
changes of a goal or the program
(fitness_store.PlanChange), which no sweep takes.

own_exercises.csv has the person's own exercises and names, import_batches.csv each import batch: its id, times, source,
state, the six counts and what they count (counted_in), then each item: which entry, of which kind, came from which
batch, written or updated; never a token, a code or a staged row. import_mappings.csv has each column mapping the person
saved on the import page, in id order: its fingerprint, shape, the stored JSON text and when it was saved and last used;
an import does not read it back. manifest.csv, written last, has the format version (FORMAT_VERSION, 2: the pilot's
export, with no manifest, counts as 1) and each other file of the archive with its rows (blank for README.txt and a JSON
file). README.txt names the four.

Each entry's note is there too, blank with none: notes is the last column of bodyweight.csv, food_entries.csv,
climb_metadata.csv and measurement_events.csv. measurements.csv gives none: it has one row a day, and a day
of water can hold several notes. README.txt says so (NOTES_COLUMNS).

An import written in parts (P6, app/services/import_parts.py): a batch with a run gives the run's state in
import_batches.csv while it is not done or stopped (RUN_SHOWN; done and stopped read as the batch does), read in the
same one_moment session, and README.txt's line for that file then names those states (BATCHES_FILE_RUNS).
import_unwritten.csv (import_parts.unwritten: batch_id, part, state, kind, date, values) carries what an accepted run
has not written, one row an entry (each food its own) of a part still to write (todo) or left for the person (review),
values as a person reads them (import_parts.public: no internal id or key), only when there is one, after
import_mappings.csv, with its README.txt line then. Nothing of import_parts is called for an account with no run.

No file carries a private note, its versions or the two choices, unless notes is True (the person ticked Include my
private notes on Settings): then context.json has them (memory.export: the choices, every note with its state and
revision, deleted ones included, the versions still kept and the person's order), and README.txt names it.

What a person said of a set, a workout, a cardio entry or a climb beside its numbers (app/details.py) is a column for each
detail, by its name in shapes.DETAILS, last in the file of its kind (DETAILED): blank where nobody said it, an amount in the
unit it is kept in, the words of a list with ; between them (_words). A file has these columns when any row of it has a detail,
and else is as it was before there were any; README.txt then names them. The column of JSON they are kept in is in no file. The
start of a workout is occurred_at in lift_session_metadata.csv and that of a cardio entry occurred_at in cardio_metadata.csv, by
the entry's id, with original_time as it was said, each there always.

What a person says of a day and the targets they had (migration 0036): day_facts.csv, deleted ones included, and
target_changes.csv, always, and questions_asked.csv only when Spotter asked them something. A day's prior versions are in
fitness_revisions.csv. account.csv's last column is suggest_questions. What they want of Spotter (migration 0039) is in
your_answers.csv, in the words of app/wants.py, only when they were asked. A look in their own words (migration 0045) is in own_look.csv,
as it was sent, with the one before it and the example last shown, only when they have one.

What a person takes or follows (migration 0044): things.csv, taken.csv, each time one was taken, and amounts.csv, how much of a
thing each food, saved food, thing and time held, all three only when the person has a thing. Things by name, never an id. A time
one was taken is not in day_facts.csv. goals.csv names the thing a target is of, and own_exercises.csv what an exercise works.

Streamed (security part 2, D11). With SINK set to a path (web.export_page sets it), the same files are written into
a zip at that path as their rows are read, and the answer is {rows, summary} with no files. Every table is read in
batches of BATCH_ROWS (a server-side cursor on Postgres), inside the one transaction of one_moment, and written as
read: nothing holds a whole table or a whole file in memory. _batched is the one reader of a table that grows with the
person's record. The bytes of each file are the same either way.
"""

import csv
import decimal
import io
import json
import math
import textwrap
import zipfile
from collections.abc import Iterable, Iterator
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from itertools import chain, groupby
from pathlib import Path

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import aliased

from app import details, fitness_store, import_store, measure_store, memory_store, shape_store, shapes, thing_store
from app import weight_store as store
from app import db, formatting, lifting, users
from app.models import Exercise, ExerciseAlias, Feedback, User
from app.services import goals, looks, own_looks, targets, wants as kept_wants
from app.services.common import VERSION_DAYS, no_account, version_sets
from app.thing_store import Amount, Tally, Thing, ThingName
from app.want_store import PersonWant
from migrations.things_v1 import MUSCLES

# D11: where export_data writes its zip when set (web.export_page), and how many rows each read fetches at once.
SINK: ContextVar[Path | None] = ContextVar("spotter_export_sink", default=None)
BATCH_ROWS = 1000

ACCOUNT_COLUMNS = ("account_id", "email", "name", "time_zone", "weight_unit", "distance_unit", "calorie_target_kcal",
                   "protein_target_g", "carbs_target_g", "fat_target_g",  # macros-and-asking.md, decision 2 A
                   "target_sessions_per_week", "target_cardio_minutes_per_week", "add_back_exercise_kcal",
                   "claude_can", "delete_in_chat", "created_at")
LEFT_OUT = ("user_id", "dedupe_key", "name_key")
NAMED = {"exercise_id": "exercise", "thing_id": "thing"}  # a column whose id a file gives as a name, and the names it is of
# file -> (model, {column: the name written in its place})
# Several files read one table: what a row has beside its own file goes in the file of its metadata (METADATA).
TABLES = {
    "lift_sessions.csv": (fitness_store.ActivitySession, {}),
    "lift_sets.csv": (fitness_store.ActivitySet, {}),
    "bodyweight.csv": (store.Weight, {}),
    "weight_metadata.csv": (store.Weight, {}),
    "weight_revisions.csv": (store.PriorWeight, {}),
    "measurement_events.csv": (measure_store.Event, {}),  # and measurements.csv, each day's value (_measured_days)
    "measurement_revisions.csv": (measure_store.PriorEvent, {}),
    "goals.csv": (fitness_store.PlanGoal, {"exercise_id": "exercise", "thing_id": "thing"}),
    "saved_foods.csv": (fitness_store.FoodSaved, {}),
    "routines.csv": (fitness_store.PlanRoutine, {}),
    "programs.csv": (fitness_store.PlanProgram, {}),
    "food_entries.csv": (fitness_store.FoodLog, {"saved_food_id": "saved_food"}),
    "cardio_entries.csv": (fitness_store.ActivityCardio, {"exercise_id": "exercise", "avg_hr": "avg_hr_bpm"}),
    "lift_session_metadata.csv": (fitness_store.ActivitySession, {}),
    "cardio_metadata.csv": (fitness_store.ActivityCardio, {}),
    "climb_metadata.csv": (fitness_store.ActivityClimb, {}),  # beside context_climbs.csv (CLIMB_COLUMNS)
    "food_entry_metadata.csv": (fitness_store.FoodLog, {}),
    "saved_food_metadata.csv": (fitness_store.FoodSaved, {}),
    "goal_metadata.csv": (fitness_store.PlanGoal, {}),
    "routine_metadata.csv": (fitness_store.PlanRoutine, {}),
    "program_metadata.csv": (fitness_store.PlanProgram, {}),
    "fitness_revisions.csv": (fitness_store.Revision, {}),
    "plan_changes.csv": (fitness_store.PlanChange, {}),
    # The memory store's four tables go in context.json, and only when the person ticks the box. Never in ORDER, so no
    # default export writes them.
    "context.json (notes)": (memory_store.MemoryNote, {}),
    "context.json (revisions)": (memory_store.MemoryRevision, {}),
    "context.json (choices)": (memory_store.MemoryChoice, {}),
    "context.json (order)": (memory_store.PersonOrder, {}),
}
# Beside each entry: its revision, the zone its date was taken in and the time when it is known.
TIMED = ("id", "occurred_at", "original_time", "zone", "revision")
SNAPSHOT_COLUMNS = ("entry_id", "revision", "at", "actor", "action", "snapshot")
# file -> its columns, as its table has them, for the files after ORDER's, in their order: what a row has beside its own
# file, a climb's with what context_climbs.csv does not carry, and what a weigh-in or a measurement held before.
METADATA = {
    "weight_metadata.csv": ("id", "occurred_at", "original_time", "zone", "original_value", "original_unit", "revision"),
    "weight_revisions.csv": SNAPSHOT_COLUMNS,
    "measurement_events.csv": tuple(c.name for c in measure_store.events.c if c.name not in LEFT_OUT),
    "measurement_revisions.csv": SNAPSHOT_COLUMNS,
    "lift_session_metadata.csv": TIMED,
    "cardio_metadata.csv": TIMED,
    "climb_metadata.csv": (*TIMED, "logged_by", "created_at", "updated_at", "deleted_at", "notes"),
    "food_entry_metadata.csv": TIMED,
    "saved_food_metadata.csv": ("id", "revision"),
    "goal_metadata.csv": ("id", "revision"),
    "routine_metadata.csv": ("id", "revision"),
    "program_metadata.csv": ("id", "revision"),
}
BESIDE = (*TIMED[1:], "original_value", "original_unit")  # so an entry's own file has none of these
SAID = "details"  # the column of what was said of an entry, which no file has as it is
CLIMBS_FILE_NAME = "context_climbs.csv"
# file -> what its rows are, of shapes.LEVELS: the file whose rows carry what was said of them, a column a detail.
DETAILED = {"lift_sets.csv": "set", "lift_session_metadata.csv": "lift_session", "cardio_entries.csv": "cardio_entry",
            CLIMBS_FILE_NAME: "climb", "goal_metadata.csv": "goal"}
BOM = "\ufeff"           # the byte-order mark each CSV starts with (D16)
FORMULA_START = "=+-@"   # what a spreadsheet would read as the start of a formula
SET_COLUMNS = ("session_id", "exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m")
VERSION_COLUMNS = ("kind", "entry_id", "created_at", "by", "why", "before")
CLIMB_COLUMNS = ("id", "on_date", "scale", "grade", "attempts", "completed")
DAY_COLUMNS = ("id", "date", "kind", "value", "unit", "logged_by", "created_at", "updated_at", "deleted_at")
PLAN_CHANGE_COLUMNS = ("kind", "entry_id", "on_date", "field", "old", "new", "created_at")
FEEDBACK_COLUMNS = ("id", "created_at", "topic", "text", "doing", "expected", "happened")
ORDER = ("account.csv", "lift_sessions.csv", "lift_sets.csv", "bodyweight.csv", "measurements.csv", "goals.csv",
         "saved_foods.csv", "routines.csv", "programs.csv", "food_entries.csv", "cardio_entries.csv",
         "entry_versions.csv", "feedback.csv")

README = """Spotter export

Your Spotter log, one CSV file per kind of record. Some records Spotter holds are not in this zip: the Privacy page lists them, and a copy is sent on request.

  account.csv         the account and its settings, one row; protein_target_g, carbs_target_g and
                      fat_target_g are the daily targets in grams; suggest_questions is true while
                      Spotter may suggest a question to ask you, and false once you turn that off
  lift_sessions.csv   each lift session
  lift_sets.csv       each set, by session_id (the id in lift_sessions.csv): reps, or a hold's
                      time_s in seconds, or a carry's distance_m in metres and its time_s
  bodyweight.csv      each weigh-in, in kg
  weight_metadata.csv each weigh-in's original_value and original_unit, which are what was sent, its
                      revision, which counts its versions, the zone its date was taken in, and
                      occurred_at, the time it was taken, if one was given
  weight_revisions.csv
                      what a weigh-in held before each change: entry_id is its id in bodyweight.csv,
                      action is what the change was, and snapshot holds the values as JSON. The
                      newest 10 from edits and undos are kept for a weigh-in, and the newest 10
                      from deletes and restores, all for 90 days
  measurements.csv    one row a kind and day, in its unit: the day's value. For water and steps
                      that is the day's events in their order: a total sets the value and an
                      increment adds to it
  measurement_events.csv
                      each measurement as logged, deleted ones included: mode is total or
                      increment, original_value and original_unit are what was sent, occurred_at
                      the time given with it, if one was, and revision counts its versions
  measurement_revisions.csv
                      what a measurement held before each change: entry_id is its id in
                      measurement_events.csv. The rest is as in weight_revisions.csv
  goals.csv           each goal, open or closed. target_date is blank for one with no date.
                      start_value is blank for one set before anything was logged for it: it
                      starts from the first entry that counts. One of the kind
                      amount is steps, sleep, water or a thing of your own to keep to each day or
                      each week. thing names it
  saved_foods.csv     each saved food; protein_g_per_serving, carbs_g_per_serving and
                      fat_g_per_serving are grams a serving, and items holds a saved meal's foods
                      as JSON, each with its numbers in the meal (blank for a plain food).
                      estimated is true when the kcal is your AI's estimate, or a part of a
                      meal's is, and macros_estimated the same of the protein, carbs and fat
  routines.csv        each routine: lifts holds its items as JSON, in the order done. A lift has
                      exercise, sets, reps and weight_kg (null when none was given); a hold has
                      time_s, a carry or a sled distance_m and time_s, in place of reps; a cardio
                      item has exercise, minutes, distance_km, incline_pct, speed_kmh, avg_hr and
                      machine_kcal. saved_on is the date it was last saved
  programs.csv        your program: blocks holds its weeks as JSON, each with weeks and days, a day
                      a weekday and a routine's name. start_on is the day week 1 starts
  food_entries.csv    each food entry; source says who supplied the number: you_said (the person),
                      saved_food (worked out from a saved food), usda (the USDA table) or
                      claude_estimate (your AI's estimate). estimated is true when the number is
                      an estimate, a saved food's too. protein_g, carbs_g and fat_g are
                      grams, blank when not logged; macros_estimated is true when they are
                      your AI's estimate; portion is how much was eaten, in the person's words
  cardio_entries.csv  each cardio session; estimated_kcal is the app's estimate, machine_kcal the
                      machine's own number
  entry_versions.csv  empty: fitness_revisions.csv has what it had. It stays for a program that opens
                      it by name
  feedback.csv        each note sent to Spotter's maker through your AI and still kept: text
                      is the note, doing, expected and happened its three parts, and topic what it
                      is about
  lift_session_metadata.csv
                      each lift session's revision, which counts its versions, the zone its date
                      was taken in, and occurred_at, the time it was done, if one was given
  cardio_metadata.csv the same for each cardio session
  climb_metadata.csv  the same for each climb in context_climbs.csv, with when it was logged,
                      changed and deleted
  food_entry_metadata.csv
                      the same for each food entry: its revision, zone and occurred_at
  saved_food_metadata.csv
                      each saved food's revision
  goal_metadata.csv   each goal's revision, which counts its versions
  routine_metadata.csv
                      each routine's revision
  program_metadata.csv
                      the program's revision
  fitness_revisions.csv
                      what a lift session, cardio session, climb, food entry, saved food, goal,
                      routine or the program held before each edit or undo, an exercise or a name
                      of your own, something you take or follow, and a time you took it: kind and
                      entry_id name it, by says who changed it (web or claude), why is edit or
                      undo, and before holds the values as JSON: an exercise
                      and an activity by name, a saved food by its id in saved_foods.csv. The newest
                      10 are kept for each, for 90 days
  plan_changes.csv    each change of a goal's target_value, its limits (low, high), target_date or
                      status, and of the program's name, start_on or weeks (all its weeks): kind
                      and entry_id name the goal or the program, on_date is the day of the change,
                      old and new the values before and after it. These are kept when the versions
                      are gone
"""
# After the files that README.txt names only when they are there (FILE_WORDS).
README_END = """
An entry's note is in the notes column of its file, blank when it has none: lift_sessions.csv,
cardio_entries.csv, bodyweight.csv, food_entries.csv, and climb_metadata.csv for a climb. A
measurement's note is in measurement_events.csv: measurements.csv has one row a day and gives none.
Deleted rows are included: deleted_at says when.
logged_by, in lift_sessions, bodyweight, measurements, food_entries and cardio_entries, says how a row
came in: web (on Spotter's own pages), claude (through your AI) or import (brought over from
another app's export with import_entries).
Times are UTC (ISO 8601, with +00:00). Dates are the account's own local dates.
Weights are in kg, distances in km and a lift set's distance_m in metres, in every file, whatever
units the account shows. account.csv names the units chosen: weight_unit and distance_unit, blank
when none was chosen.
A blank cell means no value. Exercises, activities and saved foods are given by name.
"""
# The person's own exercises and their own names for exercises.
OWN_FILE_NAME = "own_exercises.csv"
OWN_COLUMNS = ("row", "name", "kind", "records", "linked_to", "hidden", "alias_for", "revision", "created_at",
               "updated_at", *MUSCLES)
OWN_FILE = """  own_exercises.csv   your own exercises and your own names for exercises. row is exercise or
                      alias. An exercise row has its name, kind (lift or cardio), what a set of it
                      records, the exercise on Spotter's list it is a kind of (linked_to), and
                      whether it is hidden. An alias row has the words you use in name and the
                      exercise they stand for in alias_for. lift_sets.csv, cardio_entries.csv and
                      goals.csv name your own exercises as they name the others. primary_muscles
                      and secondary_muscles are what it works, and muscle_source says whether you
                      said it or your AI estimated it
"""
# The record of imports, and the archive's own list of its files.
BATCHES_FILE_NAME = "import_batches.csv"
BATCH_COLUMNS = ("row", "batch_id", "created_at", "published_at", "source", "state", "ready", "duplicate", "changed",
                 "held", "left_out", "invalid", "kind", "entry_id", "outcome", "counted_in")
MANIFEST_NAME = "manifest.csv"
MANIFEST_COLUMNS = ("format_version", "file", "rows")
FORMAT_VERSION = 2  # the pilot's export, which has no manifest, is 1. app/static/import.js reads up to this one
BATCHES_FILE = """  import_batches.csv  each import: a batch row has its batch_id, when it was created and published,
                      the app it came from (source), its state (published, undone, partly_undone
                      when an undo left some entries as they were, staged, cancelled or expired)
                      and its counts: ready, duplicate, changed, held, left_out and invalid.
                      counted_in says what they count: rows of the file (marked not exact where
                      Spotter cannot be sure), or rows as sent where the file's rows were not kept.
                      An import from chat has no file: its rows are the ones your AI sent.
                      left_out always counts the rows the import page left out. An item row names
                      one entry the batch wrote (outcome written), or replaced or filled in (outcome
                      updated): its kind and entry_id, the id in that kind's file
"""
# The column choices the person saved on the import page.
MAPPINGS_FILE_NAME = "import_mappings.csv"
MAPPING_COLUMNS = ("fingerprint", "shape", "mapping", "created_at", "used_at")
MAPPINGS_FILE = """  import_mappings.csv each set of column choices you saved on the import page, offered again for the
                      next file with the same columns: fingerprint (a SHA-256 of that file's column
                      names, in order), shape (the app's file it was read as, or mapped when you
                      chose the columns yourself), mapping (the choices, as JSON: the column names,
                      what each is, the date format, units and exercise names), when it was saved
                      and when it was last used. An import does not read this file back
"""
MANIFEST_FILE = """  manifest.csv        this archive's format_version, and each other file in it with its rows
"""
# An import written in parts (P6): a run's state in import_batches.csv, and what it has not written yet. Each is in
# README.txt only when the archive holds one.
RUN_SHOWN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")
BATCHES_FILE_RUNS = """  import_batches.csv  each import: a batch row has its batch_id, when it was created and published,
                      the app it came from (source), its state (published, undone, partly_undone
                      when an undo left some entries as they were, staged, cancelled or expired,
                      or, for an import Spotter writes in parts, checking, ready, queued,
                      writing, waiting, paused or undoing) and its counts: ready, duplicate,
                      changed, held, left_out and invalid. counted_in says what they count: rows of
                      the file (marked not exact where Spotter cannot be sure), or rows as sent where
                      the file's rows were not kept. An import from chat has no file: its rows are the
                      ones your AI sent. left_out always counts the rows the import page left
                      out. An item row names one entry the batch wrote (outcome written), or
                      replaced or filled in (outcome updated): its kind and entry_id, the id in that
                      kind's file
"""
UNWRITTEN_FILE_NAME = "import_unwritten.csv"
UNWRITTEN_COLUMNS = ("batch_id", "part", "state", "kind", "date", "values")
UNWRITTEN_FILE = """  import_unwritten.csv
                      what an import you said yes to, which Spotter writes in parts, has not
                      written yet, one row an entry (each food its own): its batch_id and part,
                      state todo (still to write) or review (a day left for you to look at), its
                      kind and date, and values, the entry as JSON, named as that kind's own
                      file names its columns: an exercise by its name, weights in kg,
                      distances in km
"""
# What the person said of a day and the targets they had (migration 0036); and what Spotter asked them, only when it asked
# something. Beside TABLES, as the files of imports and own exercises are.
SAID_FILES = {
    "day_facts.csv": (shape_store.DayFact, {"shape": "kind", "name": "about", "on_date": "date", "word": "state"}),
    "target_changes.csv": (shape_store.TargetChange, {"name": "target"})}
SAID_WORDS = """  day_facts.csv       what you said of a day, by its kind. day: about is the kind of day, state what
                      you said of it and date the day. event: about is what kind of thing it was, state
                      your words, date its first day and until its last (blank: none was said). number:
                      about is the score, or test with its name in state, then value, unit, moment and
                      method, how it was done
  target_changes.csv  each target you changed: target is its name, value what it became (blank for
                      no target) and from_date the first day it held. A row with no from_date is
                      what it was before the first change Spotter wrote down. direction is down for
                      at most, up for at least, blank when you did not say
"""
# What those files leave of a table: a time a thing was taken is in taken.csv.
SAID_ONLY = {"day_facts.csv": {"beside": ("thing_id",), "where": (shape_store.DayFact.shape != shapes.TALLY,)}}
# What the person takes and what holds it (migration 0044), only when they have a thing.
THINGS_FILE_NAME, TAKEN_FILE_NAME, AMOUNTS_FILE_NAME = "things.csv", "taken.csv", "amounts.csv"
THING_COLUMNS = ("name", "other_names", "unit", "sort", "followed", "joined_to", "deleted_at")
TAKEN_COLUMNS = ("date", "thing", "count", "form", "note", "deleted_at")
AMOUNT_COLUMNS = ("date", "of", "thing", "value", "unit", "source", "said_value", "said_unit", "said_per", "deleted_at")
THINGS_FILE = """  things.csv          what you take or follow: its name, the other names you use for it, its unit,
                      its sort, whether you follow it, and the thing it was joined to. sort is own
                      for what you take or do, and substance for what a food or a pill holds.
                      followed is no, taken for only what you take, or all for food too
"""
TAKEN_FILE = """  taken.csv           each time you took or did one: the day, what it was, how many, its form in
                      your own word, such as scoop, and your note
"""
AMOUNTS_FILE = """  amounts.csv         how much of a thing each food and each one you took held. source is said,
                      label, web, estimate or none. A blank value is not known, and is not 0
"""
ASKED_FILE_NAME = "questions_asked.csv"
ASKED_FILE = """  questions_asked.csv
                      each question Spotter offered to ask you: which one (question), about which
                      day, when, and whether you answered (blank: not yet)
"""
# What the person wants of Spotter (migration 0039), only when they were asked.
ANSWERS_FILE_NAME = "your_answers.csv"
ANSWERS_COLUMNS = ("question", "answer", "date")
ANSWERS_FILE = """  your_answers.csv    what you want of Spotter: each question you were asked, your answer (blank when
                      you skipped it) and the day you gave it
"""
# A look in the person's own words (migration 0045), only when they have one.
OWN_LOOK_FILE_NAME = "own_look.csv"
OWN_LOOK_COLUMNS = ("which", "look")
OWN_LOOK_FILE = """  own_look.csv        the look your AI made for you: the one you have now, the one before it, and
                      the example last shown, each as it was sent. {} is Spotter's own look
"""
# README.txt's words for the files after README's own, in their order: a file's are there when the archive holds it.
FILE_WORDS = {OWN_FILE_NAME: OWN_FILE, BATCHES_FILE_NAME: BATCHES_FILE, MAPPINGS_FILE_NAME: MAPPINGS_FILE,
              UNWRITTEN_FILE_NAME: UNWRITTEN_FILE, "day_facts.csv": SAID_WORDS, THINGS_FILE_NAME: THINGS_FILE,
              TAKEN_FILE_NAME: TAKEN_FILE, AMOUNTS_FILE_NAME: AMOUNTS_FILE, ASKED_FILE_NAME: ASKED_FILE,
              ANSWERS_FILE_NAME: ANSWERS_FILE, OWN_LOOK_FILE_NAME: OWN_LOOK_FILE, MANIFEST_NAME: MANIFEST_FILE}
# context.json, when the person ticked Include my private notes.
NOTES_FILE = """  context.json        your private notes, here because you ticked Include my private notes: choices
                      holds keep, share and their revision; notes each note, deleted ones included,
                      with its kind, what it is about, how long it lasts, its state and revision;
                      revisions what a note held before each change, as JSON, kept for 90 days;
                      order the order you gave your goals and notes
"""


def _readme(words: dict, held) -> str:
    """README.txt for this export. words: FILE_WORDS as this export has them, and the columns of what was said of entries
    (_with_details). held: the archive's files."""
    return README + "".join(text for name, text in words.items() if name in held) + README_END


SIGNIFICANT = 15  # the digits a stored number is written with: every decimal of 15 digits or fewer reads back from a
# double as written, and the 16th and 17th digits of a double are only its binary rounding
TIDY = decimal.Context(prec=SIGNIFICANT, rounding=decimal.ROUND_HALF_EVEN)


def _tidy(value: float) -> float:
    """A stored float as its shortest decimal of at most SIGNIFICANT digits, as a float that prints as that decimal:
    176 lb stored as 79.83225712000001 kg is written 79.83225712. A number the person sent with 15 digits or fewer is
    written exactly as stored. Nothing stored changes: this is how the export writes it."""
    if not math.isfinite(value):
        return value
    return float(TIDY.create_decimal(value))  # the stored double rounded once, half to even, to SIGNIFICANT digits


def _tidied(value):
    """A JSON value with each float in it tidied (_tidy), at any depth."""
    if isinstance(value, float):
        return _tidy(value)
    if isinstance(value, dict):
        return {k: _tidied(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_tidied(v) for v in value]
    return value


def _tidy_text(text):
    """A stored JSON text (a weigh-in's or a measurement's earlier version) with each float written as _tidy writes
    it, the rest of its text as stored. A text that is not JSON, holds no float to tidy, or is laid out otherwise
    than json.dumps lays it out, is written as stored."""
    if not isinstance(text, str):
        return text
    floats = []
    try:
        values = json.loads(text, parse_float=lambda literal: floats.append(literal) or float(literal))
    except ValueError:
        return text
    if all(repr(_tidy(float(f))) == f for f in floats):
        return text
    for separators in ((",", ":"), (", ", ": ")):
        for ascii_only in (False, True):
            if json.dumps(values, ensure_ascii=ascii_only, separators=separators) == text:
                return json.dumps(_tidied(values), ensure_ascii=ascii_only, separators=separators)
    return text


def _cell(value) -> str:
    """One CSV cell. A text that starts with an apostrophe gets one more before it, as one a spreadsheet would run as a
    formula does, so a reader takes exactly one off any text that starts with one, and =x, '=x and 'x each come back as
    written (the owner's ruling, 2026-12-20). A float is written tidied (_tidy), with no binary rounding noise."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        value = _tidy(value)
        if value.is_integer():
            return str(int(value))  # 100.0 kcal is written 100
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str) and value and value[0] in FORMULA_START + "'":
        return "'" + value  # text, never a formula
    return str(value)


def _csv(header: list[str], rows: list[list]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows)
    return BOM + out.getvalue()


def _batched(s, statement):
    """The rows of a statement, fetched BATCH_ROWS at a time (D11)."""
    return s.execute(statement.execution_options(yield_per=BATCH_ROWS))


class _Read(list):
    """The rows of a statement as dicts, for what takes a list and only walks it (json, a CSV): read in batches
    each time they are walked, and never held."""

    def __init__(self, s, statement) -> None:
        super().__init__()
        self.s, self.statement = s, statement

    def __bool__(self) -> bool:
        return _batched(self.s, self.statement.limit(1)).first() is not None

    def __iter__(self):
        return (dict(row) for row in _batched(self.s, self.statement).mappings())


def _some(rows):
    """The rows, or None when there is none: for a file written only when it holds something."""
    rows = iter(rows)
    first = next(rows, None)
    return None if first is None else chain([first], rows)


def _words(words: list) -> str:
    """The words of a list with ; between them, read back as a line of a CSV whose mark is ;: a word that holds one, or a
    quote, stands in quotes."""
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator="").writerow(words)
    return out.getvalue()


def _with_details(s, name: str, model, user_id: int, words: dict, header: list[str], rows) -> tuple[str, list[str], object]:
    """A file of DETAILED, from rows whose last item is the text their details are kept in: that item as a column for each
    detail of its level and, after them, for each that the table of details no longer has. None where no row has any."""
    kept, whose = model.__table__.c[SAID], model.__table__.c.user_id
    every = select(kept).where(whose == user_id, kept.is_not(None)).distinct()
    held = {key for (text,) in _batched(s, every) for key in details.load(text)}
    if not held:
        return name, header, (row[:-1] for row in rows)
    level = DETAILED[name]
    listed = [row.name for row in shapes.details_of(level)]
    listed += sorted(held.difference(listed))
    head = f"  {name}".ljust(22) if len(name) < 20 else f"  {name}\n{' ' * 22}"
    words[name] = head + textwrap.fill(
        f"{', '.join(listed)}: what you said of {shapes.LEVELS[level]}, blank where you said nothing. Several words in one "
        "cell have ; between them, and a word that holds one is in quotes.", width=78).replace("\n", "\n" + " " * 22) + "\n"

    def cells(text) -> list:
        said = details.load(text)
        return [_words(value) if isinstance(value, list) else value for value in map(said.get, listed)]
    return name, [*header, *listed], ([*row[:-1], *cells(row[-1])] for row in rows)


def _table(s, model, renamed: dict, user_id: int, names: dict, beside: tuple = (),
           last: tuple = (), where: tuple = ()) -> tuple[list[str], object]:
    """(the header, the rows as lists), the rows read in batches as they are taken. beside: the columns another file has.
    last: those that go last in each row and are not in the header (_with_details). where: which rows of the person's."""
    columns = [c for c in model.__table__.columns if c.name not in (*LEFT_OUT, *beside, SAID)]
    header = [renamed.get(c.name, c.name) for c in columns]
    statement = select(model)
    eaten = model is fitness_store.FoodLog
    if eaten:  # the saved food by name, and its id beside it: joined, never a map of every saved food
        saved = fitness_store.FoodSaved
        header.insert(header.index("saved_food"), "saved_food_id")
        statement = select(model, saved.name).outerjoin(
            saved, (saved.id == model.saved_food_id) & (saved.user_id == user_id))
    statement = statement.where(model.user_id == user_id, *where).order_by(model.id)

    def rows():
        for found in _batched(s, statement):
            row, food = found[0], (found[1] if eaten else None)
            unsaid = goals.start_unsaid(row.kind, details.load(row.details)) if model is fitness_store.PlanGoal else {}
            values = []
            for c in columns:
                value = unsaid.get(c.key, getattr(row, c.key))
                if c.name in NAMED:
                    value = names[NAMED[c.name]].get(value)
                elif c.name == "saved_food_id":
                    values.append(value)
                    value = food
                values.append(value)
            yield values + [getattr(row, name) for name in last]

    return header, rows()


def _loaded(said) -> dict:
    """A version's details, kept in it as the column has them or as the dict of them."""
    return details.load(said) if said is None or isinstance(said, str) else said


def _numbered(rows: Iterable) -> Iterator[tuple]:
    """(a row of lift_sets.csv as it is stored, the number of its set): a drop is a row with its set's number."""
    for _, session in groupby(rows, key=lambda x: x[0]):
        held = list(session)
        yield from zip(held, lifting.numbers((x[1], x[2], details.load(x[7])) for x in held))


def _before(version, exercises: dict, things: dict | None = None) -> str:
    """A version's values as a revisions file gives them. See the module notes."""
    values = {k: x for k, x in json.loads(version.before).items() if k not in LEFT_OUT}
    if "sets" in values:
        sets = version_sets(values["sets"])
        numbers = lifting.numbers((e, n, _loaded(said[0]) if said else {}) for e, n, *_, said in ((*x[:6], x[6:]) for x in sets))
        values["sets"] = [{"exercise": exercises.get(e), "set_number": n, "weight_kg": w, "reps": r, "time_s": t,
                           "distance_m": d, **(_loaded(said[0]) if said else {})}
                          for (e, _, w, r, t, d, *said), n in zip(sets, numbers)]
    values |= _loaded(values.pop(SAID, None))  # by their names, as the files have them; with none, nothing
    named = things or {}
    for key, name in (("thing_id", "thing"), ("same_as", "joined_to")):  # a thing by its name, for the id
        values = {name if k == key else k: named.get(x) if k == key else x for k, x in values.items()}
    if "amounts" in values:
        values["amounts"] = [{"thing" if k == "thing_id" else k: named.get(x) if k == "thing_id" else x for k, x in one.items()}
                             for one in values["amounts"]]
    if version.kind == "goal":
        values |= goals.start_unsaid(values["kind"], values)
    if version.kind in ("cardio_entry", "goal"):  # the activity or a goal's exercise by name, for the id
        values = {"exercise" if k == "exercise_id" else k: exercises.get(x) if k == "exercise_id" else x
                  for k, x in values.items()}
    if version.kind in OWN_VERSION_NAMES:  # an own exercise or a name of the person's: no stored key, scope or raw id
        renamed = OWN_VERSION_NAMES[version.kind]
        values = {renamed.get(k, k): exercises.get(x) if k in renamed else x
                  for k, x in values.items() if k not in OWN_VERSION_LEFT_OUT}
    return json.dumps(_tidied(values), ensure_ascii=False)


# The versions of a person's own exercise and of their own names (Stage 9): the stored key, the words' key and the
# scope (the account's id) are left out, and each exercise id is given as its name.
OWN_VERSION_LEFT_OUT = ("scope", "key", "words_key")
OWN_VERSION_NAMES = {"exercise": {"linked_id": "linked_to", "merged_into": "merged_into"},
                     "exercise_alias": {"exercise_id": "exercise"}}


def one_moment(s) -> None:
    """On Postgres, the session's reads from here on are one REPEATABLE READ, READ ONLY transaction (hardening D2):
    every file reads the database as it stood at the first read, so a session's sets are never read after an edit
    its row was read before. Set through the connection's execution options before the first read. SQLite as before:
    the tests and a laptop."""
    if s.get_bind().dialect.name == "postgresql":
        s.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})


def _files(s, user: User, names: dict, climbs, words: dict):
    """(name, header, rows) for each CSV in its order, the rows read in batches as they are taken (D11). climbs:
    _climbs'. words: _readme's, for _batch_rows."""
    from app.services import asks  # here, not above: it reads day_facts, a writer
    account = [user.id, user.email, user.name, user.time_zone, user.weight_unit, user.distance_unit,
               *targets.settings(user).values(), user.add_back_exercise_kcal,
               user.claude_can, user.delete_in_chat, user.created_at, asks.choice(s, user.id)[0]]
    exercises = names["exercise"]
    for name in ORDER:
        if name == "account.csv":
            yield name, [*ACCOUNT_COLUMNS, "suggest_questions"], iter([account])
        elif name == "lift_sets.csv":
            sessions, parts = fitness_store.ActivitySession, fitness_store.ActivitySet
            sets = (select(parts.session_id, parts.exercise_id, parts.set_number, parts.weight_kg, parts.reps,
                           parts.time_s, parts.distance_m, parts.details).join(sessions, sessions.id == parts.session_id)
                    .where(sessions.user_id == user.id).order_by(parts.session_id, parts.id))
            yield _with_details(s, name, parts, user.id, words, list(SET_COLUMNS),
                                ([x[0], exercises.get(x[1]), n, *x[3:]] for x, n in _numbered(_batched(s, sets))))
        elif name == "entry_versions.csv":  # fitness_revisions.csv has every version: this file keeps its place, empty
            yield name, list(VERSION_COLUMNS), iter(())
        elif name == "feedback.csv":
            notes = select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.id)
            yield name, list(FEEDBACK_COLUMNS), ([getattr(n, c) for c in FEEDBACK_COLUMNS]
                                                 for (n,) in _batched(s, notes))
        elif name == "measurements.csv":  # one row a kind and day, the one fold's value
            yield name, list(DAY_COLUMNS), ([getattr(d, c) for c in DAY_COLUMNS] for d in _measured_days(s, user.id))
        elif name in DETAILED:
            yield _with_details(s, name, TABLES[name][0], user.id, words,
                                *_table(s, *TABLES[name], user.id, names, BESIDE, (SAID,)))
        else:
            yield (name, *_table(s, *TABLES[name], user.id, names, BESIDE))
    for name, columns in METADATA.items():
        read, model = _snapshots if columns is SNAPSHOT_COLUMNS else _columns, TABLES[name][0]
        if name in DETAILED:
            _, rows = read(s, model, (*columns, SAID), user.id)
            yield _with_details(s, name, model, user.id, words, list(columns), rows)
        else:
            yield (name, *read(s, model, columns, user.id))
    kept = fitness_store.Revision
    versions = select(kept).where(kept.user_id == user.id, kept.created_at >= _oldest_version()).order_by(kept.id)
    yield "fitness_revisions.csv", list(VERSION_COLUMNS), _versions(s, versions, names)
    # the dated changes of a goal or the program, every one: no sweep takes them
    yield ("plan_changes.csv", *_columns(s, fitness_store.PlanChange, PLAN_CHANGE_COLUMNS, user.id))
    yield OWN_FILE_NAME, list(OWN_COLUMNS), _own_rows(s, user.id)
    yield BATCHES_FILE_NAME, list(BATCH_COLUMNS), _batch_rows(s, user.id, words)
    yield (MAPPINGS_FILE_NAME, *_columns(s, import_store.Mapping, MAPPING_COLUMNS, user.id))
    unwritten = _unwritten_rows(s, user.id)
    if unwritten is not None:
        yield UNWRITTEN_FILE_NAME, list(UNWRITTEN_COLUMNS), unwritten
    for name in SAID_FILES:
        yield (name, *_table(s, *SAID_FILES[name], user.id, names, **SAID_ONLY.get(name, {})))
    if names["thing"]:
        yield THINGS_FILE_NAME, list(THING_COLUMNS), _thing_rows(s, user.id, names["thing"])
        yield TAKEN_FILE_NAME, list(TAKEN_COLUMNS), _taken_rows(s, user.id, names["thing"])
        yield AMOUNTS_FILE_NAME, list(AMOUNT_COLUMNS), _amount_rows(s, user.id, names["thing"])
    asked = shape_store.QuestionAsked
    if s.scalar(select(asked.id).where(asked.user_id == user.id).limit(1)) is not None:
        yield (ASKED_FILE_NAME, *_table(s, asked, {"name": "question"}, user.id, names))
    if answers := list(s.scalars(select(PersonWant).where(PersonWant.user_id == user.id, kept_wants.ANSWERS).order_by(PersonWant.id))):
        yield ANSWERS_FILE_NAME, list(ANSWERS_COLUMNS), _answer_rows(s, user, answers, names["thing"])
    if kept := own_looks.kept(s, user.id):
        yield OWN_LOOK_FILE_NAME, list(OWN_LOOK_COLUMNS), map(list, kept)
    if climbs:
        c = fitness_store.climbs.c
        yield _with_details(s, CLIMBS_FILE_NAME, fitness_store.ActivityClimb, user.id, words, list(CLIMB_COLUMNS),
                            _batched(s, _climbs_select(user.id, c[SAID])))


def _answer_rows(s, user: User, rows: list[PersonWant], things: dict) -> Iterator[list]:
    """The rows of your_answers.csv, in the words a person reads (app/services/wants.py), and the choices of their look (app/services/looks.py),
    a thing by its name though it is followed no more."""
    follows = {f"{Thing.public_kind}:{id_}": name[:1].upper() + name[1:] for id_, name in things.items()} | looks.follows(s, user.id)
    for row in rows:
        yield [*(looks.as_read(row, follows) if looks.is_of_look(row) else kept_wants.as_read(row)), users.today_for(user, row.at)]


def _thing_rows(s, user_id: int, things: dict) -> Iterator[list]:
    """The rows of things.csv: each thing in the order they were made, with the names it goes by beside its own."""
    others: dict[int, list] = {}
    for thing_id, name in _batched(s, select(ThingName.thing_id, ThingName.name).where(ThingName.user_id == user_id)
                                   .order_by(ThingName.id)):
        if name != things[thing_id]:
            others.setdefault(thing_id, []).append(name)
    for (thing,) in _batched(s, select(Thing).where(Thing.user_id == user_id).order_by(Thing.id)):
        yield [thing.name, _words(others.get(thing.id, [])), thing.unit, thing.sort, thing.followed,
               things.get(thing.same_as), thing.deleted_at]


def _taken_rows(s, user_id: int, things: dict) -> Iterator[list]:
    """The rows of taken.csv: each time a thing was taken, in the order they were logged."""
    for (row,) in _batched(s, select(Tally).where(Tally.user_id == user_id).order_by(Tally.id)):
        yield [row.on_date, things[row.thing_id], row.value, row.word, row.notes, row.deleted_at]


def _amount_rows(s, user_id: int, things: dict) -> Iterator[list]:
    """The rows of amounts.csv, in the order they were written: the day and the words of a food, or what was taken, and with no
    day what a saved food or a thing holds."""
    holders = (fitness_store.FoodLog, fitness_store.FoodSaved, Tally, Thing)
    food, saved, taken, thing = alike = tuple(map(aliased, holders))
    statement = select(Amount, func.coalesce(food.date, taken.on_date), func.coalesce(food.description, saved.name),
                       func.coalesce(taken.thing_id, thing.id),
                       func.coalesce(food.deleted_at, saved.deleted_at, taken.deleted_at, thing.deleted_at)).select_from(Amount)
    for holder, row in zip(holders, alike):
        on = getattr(Amount, thing_store.link(holder))
        statement = statement.outerjoin(row, (row.user_id == Amount.user_id) & (row.id == on))
    units = {i: unit for i, unit in _batched(s, select(Thing.id, Thing.unit).where(Thing.user_id == user_id))}
    for amount, on, words, of, gone in _batched(s, statement.where(Amount.user_id == user_id).order_by(Amount.id)):
        yield [on, words if of is None else things[of], things[amount.thing_id], amount.value, units[amount.thing_id],
               amount.source, amount.said_value, amount.said_unit, amount.said_per, gone]


def _columns(s, model, columns, user_id: int) -> tuple[list[str], object]:
    """(the header, the rows) of a file that is these columns of a table as they are, in id order."""
    c = model.__table__.c
    query = select(*(c[column] for column in columns)).where(c.user_id == user_id).order_by(c.id)
    return list(columns), _batched(s, query)


def _oldest_version():
    """A version of before this is no longer kept: the sweep may not have come to it yet."""
    return db.utcnow() - timedelta(days=VERSION_DAYS)


def _versions(s, statement, names: dict):
    """The rows of entry_versions.csv and fitness_revisions.csv: the versions a statement selects."""
    return ([v.kind, v.entry_id, v.created_at, v.by, v.why, _before(v, names["exercise"], names["thing"])]
            for (v,) in _batched(s, statement))


def _snapshots(s, model, columns, user_id: int) -> tuple[list[str], object]:
    """(the header, the rows) of a weigh-in's or a measurement's prior versions, the last column (snapshot, a stored JSON
    text) tidied (_tidy_text)."""
    c = model.__table__.c
    query = select(*(c[column] for column in columns)).where(
        c.user_id == user_id, c.at >= _oldest_version()).order_by(c.entry_id, c.revision)
    return list(columns), ([*row[:-1], _tidy_text(row[-1])] for row in _batched(s, query))


def _climbs(s, user_id: int):
    """The person's climbs, deleted ones too, by day: athlete_context.json's rows and, with what was said of each,
    context_climbs.csv's."""
    return _Read(s, _climbs_select(user_id))


def _climbs_select(user_id: int, *more):
    c = fitness_store.climbs.c
    return select(c.id, c.date.label("on_date"), c.scale, c.grade, c.attempts, c.completed, *more).where(
        c.user_id == user_id).order_by(c.date, c.id)


def _measured_days(s, user_id: int):
    """The person's measure_store.Days in id order, as measure_store.days gives them, one held at a time. A day's id
    is its deciding event's, the last in measure_store.order, so the database hands each day's events over together
    under it."""
    event = measure_store.Event
    decides = func.first_value(event.id).over(
        partition_by=(event.kind, event.date),
        order_by=(event.occurred_at.is_not(None), event.occurred_at.desc(), event.id.desc())).label("decides")
    live = select(event, decides).where(event.user_id == user_id, event.deleted_at.is_(None)).order_by(decides, event.id)
    for _, found in groupby(_batched(s, live), key=lambda row: row[1]):
        yield measure_store.Day([row[0] for row in found])


def _unwritten_rows(s, user_id: int):
    """import_unwritten.csv's rows (import_parts.unwritten), or None when there is none: no todo or review part of
    the account, or none that gives a row. An account with no part never reaches import_parts."""
    part = import_store.Part
    if s.scalar(select(part.id).where(part.user_id == user_id, part.state.in_(("todo", "review"))).limit(1)) is None:
        return None
    from app.services import import_parts  # here, not above: at load time it would import imports, a writer
    return _some(import_parts.unwritten(s, user_id))


def _batch_rows(s, user_id: int, words: dict):
    """import_batches.csv's rows: each batch in id order, then each item in its batch's order. A batch undone with
    any member kept or expired (import_undo's record) is partly_undone. A batch whose run is in RUN_SHOWN gives the
    run's state, and the file's words in README.txt then name those. Its counts, and what they count (counted_in, blank
    on an item), are the import page's own (import_file.counts_said)."""
    from app.services import import_file  # here, not above: at load time it would import imports, a writer
    b, i, u, r = import_store.Batch, import_store.Item, import_store.Undo, import_store.Run
    partly = exists().where(u.user_id == user_id, u.batch_id == b.id, or_(u.kept > 0, u.expired > 0))
    batches = select(b, partly, r.state).outerjoin(
        r, (r.user_id == b.user_id) & (r.batch_id == b.id) & r.state.in_(RUN_SHOWN))
    for batch, left, run in _batched(s, batches.where(b.user_id == user_id).order_by(b.id)):
        state = "partly_undone" if batch.status == "undone" and left else batch.status
        if run is not None:
            state, words[BATCHES_FILE_NAME] = run, BATCHES_FILE_RUNS
        counts, counted_in = import_file.counts_said(batch)
        yield ["batch", batch.id, batch.created_at, batch.published_at, batch.namespace, state,
               *(counts[name] for name in ("ready", "duplicate", "changed", "held", "left_out", "invalid")),
               None, None, None, counted_in]
    for (item,) in _batched(s, select(i).where(i.user_id == user_id).order_by(i.batch_id, i.id)):
        yield ["item", item.batch_id, None, None, None, None, None, None, None, None, None, None, item.kind,
               item.entry_id, item.outcome, None]


def _manifest(names: list[str], rows: dict) -> list[list]:
    """manifest.csv's rows: each file of the archive but the manifest, in the order written, with its rows."""
    return [[FORMAT_VERSION, name, rows.get(name)] for name in names]


def _own_rows(s, user_id: int):
    """own_exercises.csv's rows: each of the person's own exercises, hidden ones too, in the order they were made,
    then each of their own names for an exercise, the exercise by name (Spotter's or their own)."""
    linked = aliased(Exercise)
    for e, link in _batched(s, select(Exercise, linked.name).outerjoin(linked, linked.id == Exercise.linked_id)
                            .where(Exercise.user_id == user_id).order_by(Exercise.id)):
        yield ["exercise", e.name, e.kind, e.records, link, bool(e.retired), None, e.revision,
               e.created_at, e.updated_at, *(getattr(e, name) for name in MUSCLES)]
    for a, name in _batched(s, select(ExerciseAlias, Exercise.name)
                            .join(Exercise, Exercise.id == ExerciseAlias.exercise_id)
                            .where(ExerciseAlias.user_id == user_id).order_by(ExerciseAlias.id)):
        yield ["alias", a.words, None, None, None, None, name, a.revision, a.created_at, a.updated_at,
               *(None for _ in MUSCLES)]


def _write(archive: zipfile.ZipFile, name: str, header: list[str], rows) -> int:
    """One CSV written into the zip as its rows come, the same bytes _csv makes (D11). Returns its row count."""
    with archive.open(name, "w", force_zip64=True) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
        text.write(BOM)
        writer = csv.writer(text)
        writer.writerow(header)
        count = 0
        for row in rows:
            writer.writerow([_cell(v) for v in row])
            count += 1
        text.flush()
        text.detach()
    return count


def _climbs_json(climbs):
    """athlete_context.json's text a piece at a time. The file held the notes of a trial too, so those keys are there,
    empty, for what reads it."""
    return json.JSONEncoder(ensure_ascii=False, default=str, indent=2).iterencode({
        "permissions": {"retain": False, "share": False}, "records": [], "versions": [], "climbing": climbs})


def export_data(user_id: int, *, notes=False) -> dict:
    """Every row this person owns, deleted rows included. See the module notes: with SINK set, written there. notes:
    context.json too."""
    sink = SINK.get()
    with db.new_session() as s:
        one_moment(s)
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        # The exercise list is Spotter's shared list, not the person's rows: its names are held as a map, with the
        # person's own exercises (0031), never another person's.
        names = {"exercise": {i: n for i, n in s.execute(select(Exercise.id, Exercise.name).where(
            or_(Exercise.user_id.is_(None), Exercise.user_id == user_id)))},
                 "thing": {i: n for i, n in _batched(s, select(Thing.id, Thing.name).where(Thing.user_id == user_id))}}
        climbs, rows, files, words, kept = _climbs(s, user_id), {}, None, dict(FILE_WORDS), None
        if notes:
            from app.services import memory
            kept = json.dumps(memory.export(s, user_id), ensure_ascii=False, indent=2).encode("utf-8")

        def about() -> str:  # README.txt, once the files it names are written
            readme = _readme(words, (*rows, MANIFEST_NAME))
            return readme if kept is None else readme.replace(
                "\nDeleted rows are included", NOTES_FILE + "\nDeleted rows are included", 1)

        if sink is None:
            files = {}
            for name, header, lines in _files(s, user, names, climbs, words):
                lines = list(lines)
                files[name], rows[name] = _csv(header, lines), len(lines)
            files["README.txt"] = about()
            if climbs:
                files["athlete_context.json"] = "".join(_climbs_json(climbs)).encode("utf-8")
            if kept is not None:
                files["context.json"] = kept
            listed = _manifest(list(files), rows)
            files[MANIFEST_NAME], rows[MANIFEST_NAME] = _csv(list(MANIFEST_COLUMNS), listed), len(listed)
        else:
            with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, header, lines in _files(s, user, names, climbs, words):
                    rows[name] = _write(archive, name, header, lines)
                archive.writestr("README.txt", about())
                if climbs:
                    with archive.open("athlete_context.json", "w", force_zip64=True) as raw:
                        raw.writelines(piece.encode("utf-8") for piece in _climbs_json(climbs))
                if kept is not None:
                    archive.writestr("context.json", kept)
                rows[MANIFEST_NAME] = _write(archive, MANIFEST_NAME, list(MANIFEST_COLUMNS),
                                             _manifest(archive.namelist(), rows))
    total = sum(rows.values())
    out = {"rows": rows,
           "summary": (f"{formatting.show(total, 'count')} rows in {formatting.show(len(rows), 'count')} CSV "
                       "files, deleted rows included, times in UTC.")}
    return out if files is None else {"files": files, **out}
