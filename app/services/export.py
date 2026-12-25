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
    - entry_versions.csv: what an entry held before each edit or undo still kept (contract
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
      spreadsheet shows it as text and never runs it as a formula. On the folded surface (not the legacy
      export) a text that starts with an apostrophe gets one too, so taking exactly one off gives it back.

Returns {files: {name: text}, rows: {name: count} (every CSV, README.txt aside), summary}.

With the new measurement store active (app.measure_store), and legacy False: measurements.csv keeps its header and
carries one row a kind and day, the day's value from measure_store.Day, in id order; measurement_events.csv carries
every event, deleted ones included, and measurement_revisions.csv the prior versions still kept; entry_versions.csv
leaves out the old table's measurement versions; README.txt is MEASURED. legacy True reads the old table, as before.

With the new activity or food store active (app.fitness_store), and legacy False: lift_sessions.csv, lift_sets.csv,
cardio_entries.csv, saved_foods.csv and food_entries.csv keep their headers and carry the new store's rows, and
context_climbs.csv (and athlete_context.json) its climbs; lift_session_metadata.csv, cardio_metadata.csv,
climb_metadata.csv, food_entry_metadata.csv and saved_food_metadata.csv carry what is new beside each row (TIMED), and
fitness_revisions.csv the prior versions still kept; entry_versions.csv leaves out the old tables' versions of a
switched kind; README.txt names the added files. legacy True reads the old tables, as before.

With the plan store active (fitness_store.active("plan"), Stage 6), and legacy False: goals.csv, routines.csv and
programs.csv keep their headers and carry the new store's rows; fitness_revisions.csv carries a goal's, a routine's and
the program's prior versions too, a goal's exercise by name; goal_metadata.csv, routine_metadata.csv and
program_metadata.csv each row's revision; plan_changes.csv the dated changes of a goal or the program
(fitness_store.PlanChange), which no sweep takes; README.txt names them. legacy True reads the old tables.

On the folded surface (import_store.folded: every store switched, Stage 9), and legacy False: own_exercises.csv (the
person's own exercises and names), import_batches.csv (each import batch: its id, times, source, state, the six
counts and what they count (counted_in), then each item: which entry, of which kind, came from which batch, written
or updated; never a token, a code or a staged row), import_mappings.csv (each column mapping the person saved on the
import page, in id order: its fingerprint, shape, the stored JSON text and when it was saved and last used; an import does not read it back), and
manifest.csv, written last: the format version (FORMAT_VERSION, 2: the pilot's export, with no manifest, counts as 1)
and each other file of the archive with its rows (blank for README.txt and a JSON file). README.txt names the four.
Each entry's note (migration 0035) is there too, on every such export, blank with none: notes is the last column of
bodyweight.csv, food_entries.csv, climb_metadata.csv (NOTED_FILES) and measurement_events.csv. measurements.csv gives
none: it has one row a day, and a day of water can hold several notes. README.txt says so (NOTES_COLUMNS).
Anywhere else none of them is written, and every file is as before.

An import written in parts (P6, app/services/import_parts.py), on the folded surface: a batch with a run gives the
run's state in import_batches.csv while it is not done or stopped (RUN_SHOWN; done and stopped read as the batch
does), read in the same one_moment session, and README.txt's line for that file then names those states
(BATCHES_FILE_RUNS). import_unwritten.csv (import_parts.unwritten: batch_id, part, state, kind, date, values) carries
what an accepted run has not written, one row an entry (each food its own) of a part still to write (todo) or left
for the person (review), values as a person reads them (import_parts.public: no internal id or key), only when there
is one, after import_mappings.csv, with its README.txt line then. An account with no run exports every byte as
before, and nothing of import_parts is called for it.

With the memory store active (fitness_store.active("memory"), Stage 7), and legacy False: no file carries a private
note, its versions or the two choices, and the pilot's note files (athlete_context.json's records, versions and
permissions, context_notes.csv, context_versions.csv, context_permissions.csv, context_actions.csv) are left out too:
rows from before the switch are read only by the legacy export, which keeps them. athlete_context.json still carries
the climbs. notes True (the person ticked Include my private notes on Settings) adds context.json (memory.export: the
choices, every note with its state and revision, deleted ones included, and the versions still kept), and README.txt
names it. legacy True never takes it.

What a person says of a day and the targets they had (migration 0036), on the folded surface: day_facts.csv, deleted ones
included, and target_changes.csv, always, and questions_asked.csv only when Spotter asked them something. A day's prior
versions are in fitness_revisions.csv. account.csv has a last column more, suggest_questions.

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
import zipfile
from contextvars import ContextVar
from datetime import date, datetime
from itertools import chain, groupby
from pathlib import Path

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import aliased

from app import fitness_store, import_store, measure_store, memory_store, shape_store
from app import weight_store as store
from app import db, formatting
from app.context_models import ContextClimb, ContextPermission, ContextReceipt, ContextRecord, ContextVersion
from app.models import (
    Bodyweight, CardioEntry, EntryVersion, Exercise, ExerciseAlias, Feedback, FoodEntry, Goal, LiftSession, LiftSet,
    Measurement, Program, Routine, SavedFood, User,
)
from app.services.common import no_account, version_sets

# D11: where export_data writes its zip when set (web.export_page), and how many rows each read fetches at once.
SINK: ContextVar[Path | None] = ContextVar("spotter_export_sink", default=None)
BATCH_ROWS = 1000

ACCOUNT_COLUMNS = ("account_id", "email", "name", "time_zone", "weight_unit", "distance_unit", "calorie_target_kcal",
                   "protein_target_g", "carbs_target_g", "fat_target_g",  # macros-and-asking.md, decision 2 A
                   "target_sessions_per_week", "target_cardio_minutes_per_week", "add_back_exercise_kcal",
                   "claude_can", "delete_in_chat", "created_at")
LEFT_OUT = ("user_id", "dedupe_key", "name_key")
# file -> (model, {column: the name written in its place})
TABLES = {
    "lift_sessions.csv": (LiftSession, {}),
    "bodyweight.csv": (Bodyweight, {}),
    "weight_metadata.csv": (store.Weight, {}),
    "weight_revisions.csv": (store.PriorWeight, {}),
    "measurements.csv": (Measurement, {}),
    "measurement_events.csv": (measure_store.Event, {}),
    "measurement_revisions.csv": (measure_store.PriorEvent, {}),
    "goals.csv": (Goal, {"exercise_id": "exercise"}),
    "saved_foods.csv": (SavedFood, {}),
    "routines.csv": (Routine, {}),
    "programs.csv": (Program, {}),
    "food_entries.csv": (FoodEntry, {"saved_food_id": "saved_food"}),
    "cardio_entries.csv": (CardioEntry, {"exercise_id": "exercise", "avg_hr": "avg_hr_bpm"}),
    "context_climbs.csv": (ContextClimb, {}),
    "context_permissions.csv": (ContextPermission, {}),
    "context_notes.csv": (ContextRecord, {}),
    "context_versions.csv": (ContextVersion, {}),
    "context_actions.csv": (ContextReceipt, {}),
    # The activity and food stores (app.fitness_store). lift_sets.csv carries the sets of either store.
    "lift_sets.csv": (fitness_store.ActivitySet, {}),
    "lift_session_metadata.csv": (fitness_store.ActivitySession, {}),
    "cardio_metadata.csv": (fitness_store.ActivityCardio, {}),
    "climb_metadata.csv": (fitness_store.ActivityClimb, {}),
    "food_entry_metadata.csv": (fitness_store.FoodLog, {}),
    "saved_food_metadata.csv": (fitness_store.FoodSaved, {}),
    "fitness_revisions.csv": (fitness_store.Revision, {}),
    # The plan store (Stage 6): each goal's, routine's and the program's revision beside goals.csv, routines.csv and
    # programs.csv, as saved_food_metadata.csv is beside saved_foods.csv, and the dated changes.
    "goal_metadata.csv": (fitness_store.PlanGoal, {}),
    "routine_metadata.csv": (fitness_store.PlanRoutine, {}),
    "program_metadata.csv": (fitness_store.PlanProgram, {}),
    "plan_changes.csv": (fitness_store.PlanChange, {}),
    # The memory store (Stage 7): its three tables go in context.json, and only when the person ticks the box. Never in
    # ORDER, so no default export writes them.
    "context.json (notes)": (memory_store.MemoryNote, {}),
    "context.json (revisions)": (memory_store.MemoryRevision, {}),
    "context.json (choices)": (memory_store.MemoryChoice, {}),
}
# The old table each switched model writes its current file in, under the old header.
SHAPES = {store.Weight: Bodyweight, fitness_store.ActivitySession: LiftSession, fitness_store.ActivityCardio: CardioEntry,
          fitness_store.FoodLog: FoodEntry, fitness_store.FoodSaved: SavedFood,
          fitness_store.PlanGoal: Goal, fitness_store.PlanRoutine: Routine, fitness_store.PlanProgram: Program}
# Beside each switched entry: its revision, the zone its date was taken in and the time when it is known.
TIMED = ("id", "occurred_at", "original_time", "zone", "revision")
# The kinds whose versions each domain keeps in fitness_revisions.csv, not in entry_versions.csv.
KEPT_APART = {"activity": ("lift_session", "cardio_entry"), "food": ("saved_food", "food_entry"),
              "plan": ("goal", "routine", "program")}
BOM = "\ufeff"           # the byte-order mark each CSV starts with (D16)
FORMULA_START = "=+-@"   # what a spreadsheet would read as the start of a formula
SET_COLUMNS = ("session_id", "exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m")
VERSION_COLUMNS = ("kind", "entry_id", "created_at", "by", "why", "before")
PLAN_CHANGE_COLUMNS = ("kind", "entry_id", "on_date", "field", "old", "new", "created_at")
FEEDBACK_COLUMNS = ("id", "created_at", "topic", "text", "doing", "expected", "happened")
ORDER = ("account.csv", "lift_sessions.csv", "lift_sets.csv", "bodyweight.csv", "measurements.csv", "goals.csv",
         "saved_foods.csv", "routines.csv", "programs.csv", "food_entries.csv", "cardio_entries.csv",
         "entry_versions.csv", "feedback.csv")

README = """Spotter export

Your Spotter log, one CSV file per kind of record. Some records Spotter holds are not in this zip: the Privacy page lists them, and a copy is sent on request.

  account.csv         the account and its settings, one row; protein_target_g, carbs_target_g and
                      fat_target_g are the daily goals in grams
  lift_sessions.csv   each lift session
  lift_sets.csv       each set, by session_id (the id in lift_sessions.csv): reps, or a hold's
                      time_s in seconds, or a carry's distance_m in metres and its time_s
  bodyweight.csv      each weigh-in, in kg
  measurements.csv    each measurement, in its unit
  goals.csv           each goal, open or closed
  saved_foods.csv     each saved food; protein_g_per_serving, carbs_g_per_serving and
                      fat_g_per_serving are grams a serving, and items holds a saved meal's foods
                      as JSON, each with its numbers in the meal (blank for a plain food)
  routines.csv        each routine: lifts holds its items as JSON, in the order done. A lift has
                      exercise, sets, reps and weight_kg (null when none was given); a hold has
                      time_s, a carry or a sled distance_m and time_s, in place of reps; a cardio
                      item has exercise, minutes, distance_km, incline_pct, speed_kmh, avg_hr and
                      machine_kcal. saved_on is the date it was last saved
  programs.csv        your program: blocks holds its weeks as JSON, each with weeks and days, a day
                      a weekday and a routine's name. start_on is the day week 1 starts
  food_entries.csv    each food entry; source says who supplied the number: you_said (the person),
                      saved_food (worked out from a saved food), usda (the USDA table) or
                      claude_estimate (Claude's estimate). protein_g, carbs_g and fat_g are
                      grams, blank when not logged; macros_estimated is true when they are
                      Claude's estimate; portion is how much was eaten, in the person's words
  cardio_entries.csv  each cardio session; estimated_kcal is the app's estimate, machine_kcal the
                      machine's own number
  entry_versions.csv  what an entry held before each edit or undo: kind and entry_id name the entry,
                      by says who changed it (web or claude), why is edit or undo, and before holds
                      the values as JSON: a set's exercise and a cardio activity by name, a saved
                      food by its id in saved_foods.csv. The newest 10 are kept for an entry, for
                      90 days
  feedback.csv        each note sent to Spotter's maker through the assistant and still kept: text
                      is the note, doing, expected and happened its three parts, and topic what it
                      is about

Deleted rows are included: deleted_at says when.
logged_by, in lift_sessions, bodyweight, measurements, food_entries and cardio_entries, says how a row
came in: web (on Spotter's own pages), claude (through the assistant) or import (brought over from
another app's export with import_entries).
Times are UTC (ISO 8601, with +00:00). Dates are the account's own local dates.
Weights are in kg, distances in km and a lift set's distance_m in metres, in every file, whatever
units the account shows. account.csv names the units chosen: weight_unit and distance_unit, blank
when none was chosen.
A blank cell means no value. Exercises, activities and saved foods are given by name.
"""
# With the new measurement store (app.measure_store), measurements.csv carries the day's value, and two files
# carry the events behind it. Before the switch, and in the legacy export, README stays as it is.
MEASURED = README.replace("""  measurements.csv    each measurement, in its unit
""", """  measurements.csv    one row a kind and day, in its unit: the day's value. For water and steps
                      that is the day's events in their order: a total sets the value and an
                      increment adds to it
  measurement_events.csv
                      each measurement as logged, deleted ones included: mode is total or
                      increment, original_value and original_unit are what was sent, occurred_at
                      the time given with it, if one was, and revision counts its versions
  measurement_revisions.csv
                      what a measurement held before each change: entry_id is its id in
                      measurement_events.csv, and snapshot holds the values as JSON. The newest
                      10 are kept for a measurement, for 90 days
""")


# With the activity and food stores (app.fitness_store), the files they add. Before the switch, and in the legacy
# export, README stays as it is.
ACTIVITY_FILES = """  lift_session_metadata.csv
                      each lift session's revision, which counts its versions, the zone its date
                      was taken in, and occurred_at, the time it was done, if one was given
  cardio_metadata.csv the same for each cardio session
  climb_metadata.csv  the same for each climb in context_climbs.csv, with when it was logged,
                      changed and deleted
"""
FOOD_FILES = """  food_entry_metadata.csv
                      the same for each food entry: its revision, zone and occurred_at
  saved_food_metadata.csv
                      each saved food's revision
"""
FITNESS_REVISIONS = """  fitness_revisions.csv
                      what a lift session, cardio session, climb, food entry or saved food held
                      before each edit or undo, as entry_versions.csv gives it. The newest 10 are
                      kept for an entry, for 90 days
"""
# With the plan store (Stage 6): each plan row's revision, fitness_revisions.csv names a goal, a routine and the
# program too, and the dated changes follow it.
PLAN_FILES = """  goal_metadata.csv   each goal's revision, which counts its versions
  routine_metadata.csv
                      each routine's revision
  program_metadata.csv
                      the program's revision
"""
PLAN_REVISIONS = """  fitness_revisions.csv
                      what a lift session, cardio session, climb, food entry, saved food, goal,
                      routine or the program held before each edit or undo, as entry_versions.csv
                      gives it, a goal's exercise by name. The newest 10 are kept for each, for
                      90 days
  plan_changes.csv    each change of a goal's target_value, target_date or status, and of the
                      program's name, start_on or weeks (all its weeks): kind and entry_id name
                      the goal or the program, on_date is the day of the change, old and new the
                      values before and after it. These are kept when the versions are gone
"""
# On the folded surface (Stage 9): the person's own exercises and their own names for exercises.
OWN_FILE_NAME = "own_exercises.csv"
OWN_COLUMNS = ("row", "name", "kind", "records", "linked_to", "hidden", "alias_for", "revision", "created_at",
               "updated_at")
OWN_FILE = """  own_exercises.csv   your own exercises and your own names for exercises. row is exercise or
                      alias. An exercise row has its name, kind (lift or cardio), what a set of it
                      records, the exercise on Spotter's list it is a kind of (linked_to), and
                      whether it is hidden. An alias row has the words you use in name and the
                      exercise they stand for in alias_for. lift_sets.csv, cardio_entries.csv and
                      goals.csv name your own exercises as they name the others
"""
# On the folded surface (Stage 9, P5): the record of imports, and the archive's own list of its files.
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
                      An import from chat has no file: its rows are the ones your assistant sent.
                      left_out always counts the rows the import page left out. An item row names
                      one entry the batch wrote (outcome written) or replaced (outcome updated):
                      its kind and entry_id, the id in that kind's file
"""
# On the folded surface (Stage 9): the column choices the person saved on the import page.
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
# On the folded surface (migration 0035): the files whose header is not their table's own, given a last column with
# the entry's note. measurement_events.csv takes its table's columns, so it has it by itself.
NOTED_FILES = ("bodyweight.csv", "food_entries.csv", "climb_metadata.csv")
NOTES_COLUMNS = """An entry's note is in the notes column of its file, blank when it has none: lift_sessions.csv,
cardio_entries.csv, bodyweight.csv, food_entries.csv, and climb_metadata.csv for a climb. A
measurement's note is in measurement_events.csv: measurements.csv has one row a day and gives none.
"""
# An import written in parts (P6): a run's state in import_batches.csv, and what it has not written yet. Each is in
# README.txt only when the archive holds one, so an export with no run is as before.
RUN_SHOWN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")
BATCHES_FILE_RUNS = """  import_batches.csv  each import: a batch row has its batch_id, when it was created and published,
                      the app it came from (source), its state (published, undone, partly_undone
                      when an undo left some entries as they were, staged, cancelled or expired,
                      or, for an import Spotter writes in parts, checking, ready, queued,
                      writing, waiting, paused or undoing) and its counts: ready, duplicate,
                      changed, held, left_out and invalid. counted_in says what they count: rows of
                      the file (marked not exact where Spotter cannot be sure), or rows as sent where
                      the file's rows were not kept. An import from chat has no file: its rows are the
                      ones your assistant sent. left_out always counts the rows the import page left
                      out. An item row names one entry the batch wrote (outcome written) or replaced
                      (outcome updated): its kind and entry_id, the id in that kind's file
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
# What the person said of a day and the targets they had (migration 0036), on the folded surface; and what Spotter asked
# them, only when it asked something. Beside TABLES, as the files of imports and own exercises are.
SAID_FILES = {
    "day_facts.csv": (shape_store.DayFact, {"shape": "kind", "name": "about", "on_date": "date", "word": "state"}),
    "target_changes.csv": (shape_store.TargetChange, {"name": "target"})}
SAID_WORDS = """  day_facts.csv       what you said of a day: about is the kind of day, state what you said of it
                      and date the day
  target_changes.csv  each target you changed: target is its name, value what it became (blank for
                      no target) and from_date the first day it held. A row with no from_date is
                      what it was before the first change Spotter wrote down
"""
ASKED_FILE_NAME = "questions_asked.csv"
ASKED_FILE = """  questions_asked.csv
                      each question Spotter offered to ask you: which one (question), about which
                      day, when, and whether you answered (blank: not yet)
"""
# README.txt's words for the files of the folded surface, in their order: a file's are there when the archive holds it.
FOLDED_WORDS = {OWN_FILE_NAME: OWN_FILE, BATCHES_FILE_NAME: BATCHES_FILE, MAPPINGS_FILE_NAME: MAPPINGS_FILE,
                UNWRITTEN_FILE_NAME: UNWRITTEN_FILE, "day_facts.csv": SAID_WORDS, ASKED_FILE_NAME: ASKED_FILE,
                MANIFEST_NAME: MANIFEST_FILE}
# What account.csv's words end with, and what they go on with on the folded surface.
ACCOUNT_END = "fat_target_g are the daily goals in grams"
ACCOUNT_ASKS = """; suggest_questions is true while
                      Spotter may suggest a question to ask you, and false once you turn that off"""
# context.json, when the person ticked Include my private notes (Stage 7).
NOTES_FILE = """  context.json        your private notes, here because you ticked Include my private notes: choices
                      holds keep, share and their revision; notes each note, deleted ones included,
                      with its kind, subject, state and revision; revisions what a note held before
                      each change, as JSON, kept for 90 days
"""


def _readme(legacy: bool, words: dict, held) -> str:
    """README.txt for this export: MEASURED once measurements have switched, and the activity, food and plan stores'
    files once any has. words: FOLDED_WORDS as this export has them. held: the archive's files. legacy: README as it was."""
    if legacy:
        return README
    readme = MEASURED if measure_store.active() else README
    plans = fitness_store.active("plan")
    added = (ACTIVITY_FILES if fitness_store.active("activity") else "") + (
        FOOD_FILES if fitness_store.active("food") else "") + (PLAN_FILES if plans else "")
    if not added and not plans:
        return readme
    kept = PLAN_REVISIONS if plans else FITNESS_REVISIONS
    own = notes = ""
    if import_store.folded():
        own, notes = "".join(text for name, text in words.items() if name in held), NOTES_COLUMNS
        readme = readme.replace(ACCOUNT_END, ACCOUNT_END + ACCOUNT_ASKS, 1)
    return readme.replace("\nDeleted rows are included",
                          added + kept + own + "\n" + notes + "Deleted rows are included", 1)


SIGNIFICANT = 15  # the digits a stored number is written with on the folded surface: every decimal of 15 digits or
# fewer reads back from a double as written, and the 16th and 17th digits of a double are only its binary rounding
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


def _cell(value, quoted: bool = False) -> str:
    """One CSV cell. quoted (the folded surface's export, never the legacy one): a text that starts with an
    apostrophe gets one more before it too, so a reader takes exactly one off any text that starts with one, and
    =x, '=x and 'x each come back as written (the owner's ruling, 2026-12-20); and a float is written tidied
    (_tidy), with no binary rounding noise."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if quoted and isinstance(value, float):
        value = _tidy(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # 100.0 kcal is written 100
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str) and value and (value[0] in FORMULA_START or (quoted and value[0] == "'")):
        return "'" + value  # text, never a formula
    return str(value)


def _csv(header: list[str], rows: list[list], quoted: bool = False) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([_cell(v, quoted) for v in row] for row in rows)
    return BOM + out.getvalue()


def _batched(s, statement):
    """The rows of a statement, fetched BATCH_ROWS at a time (D11)."""
    return s.execute(statement.execution_options(yield_per=BATCH_ROWS))


class _Read(list):
    """The rows of a statement as dicts, for what takes a list and only walks it (json, _rebuild_csv): read in batches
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


def _table(s, model, renamed: dict, user_id: int, names: dict, noted: bool = False) -> tuple[list[str], object]:
    """(the header, the rows as lists), the rows read in batches as they are taken. noted: each entry's note last."""
    shape = SHAPES.get(model, model)
    columns = [c for c in shape.__table__.columns if c.name not in LEFT_OUT]
    header = [renamed.get(c.name, c.name) for c in columns]
    statement = select(model)
    eaten = shape is FoodEntry
    if eaten:  # the saved food by name, and its id beside it: joined, never a map of every saved food
        saved = fitness_store.FoodSaved if model is fitness_store.FoodLog else SavedFood
        header.insert(header.index("saved_food"), "saved_food_id")
        statement = select(model, saved.name).outerjoin(
            saved, (saved.id == model.saved_food_id) & (saved.user_id == user_id))
    if noted:
        header.append("notes")
    statement = statement.where(model.user_id == user_id).order_by(model.id)

    def rows():
        for found in _batched(s, statement):
            row, food = found[0], (found[1] if eaten else None)
            values = []
            for c in columns:
                value = getattr(row, c.key)
                if c.name == "exercise_id":
                    value = names["exercise"].get(value)
                elif c.name == "saved_food_id":
                    values.append(value)
                    value = food
                values.append(value)
            yield [*values, row.notes] if noted else values

    return header, rows()


def _before(version: EntryVersion, exercises: dict, tidy: bool = False) -> str:
    """A version's values for entry_versions.csv. See the module notes. tidy (the folded surface's export): each float
    written as _tidy writes it."""
    values = {k: x for k, x in json.loads(version.before).items() if k not in LEFT_OUT}
    if "sets" in values:
        values["sets"] = [{"exercise": exercises.get(e), "set_number": n, "weight_kg": w, "reps": r, "time_s": t,
                           "distance_m": d} for e, n, w, r, t, d in version_sets(values["sets"])]
    if version.kind in (CardioEntry.__tablename__, "goal"):  # the activity or a goal's exercise by name, for the id
        values = {"exercise" if k == "exercise_id" else k: exercises.get(x) if k == "exercise_id" else x
                  for k, x in values.items()}
    if version.kind in OWN_VERSION_NAMES:  # an own exercise or a name of the person's: no stored key, scope or raw id
        renamed = OWN_VERSION_NAMES[version.kind]
        values = {renamed.get(k, k): exercises.get(x) if k in renamed else x
                  for k, x in values.items() if k not in OWN_VERSION_LEFT_OUT}
    return json.dumps(_tidied(values) if tidy else values, ensure_ascii=False)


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


def _files(s, user: User, names: dict, legacy: bool, words: dict):
    """(name, header, rows) for each CSV in ORDER, the rows read in batches as they are taken (D11). words: _readme's, for
    _batch_rows."""
    account = [user.id, user.email, user.name, user.time_zone, user.weight_unit, user.distance_unit,
               user.calorie_target_kcal, user.protein_target_g, user.carbs_target_g, user.fat_target_g,
               user.target_sessions_per_week, user.target_cardio_minutes_per_week, user.add_back_exercise_kcal,
               user.claude_can, user.delete_in_chat, user.created_at]
    exercises = names["exercise"]
    switched = store.active() and not legacy
    measured = measure_store.active() and not legacy
    domains = [domain for domain in KEPT_APART if fitness_store.active(domain) and not legacy]
    from app.services import asks  # here, not above: it reads day_facts, a writer
    tidy = import_store.folded() and not legacy  # the folded surface: each float tidied (_tidy), JSON ones too
    for name in ORDER:
        if name == "account.csv":
            more = {"suggest_questions": asks.choice(s, user.id)[0]} if tidy else {}
            yield name, [*ACCOUNT_COLUMNS, *more], iter([[*account, *more.values()]])
        elif name == "lift_sets.csv":
            sessions, parts = fitness_store.lifts() if "activity" in domains else (LiftSession, LiftSet)
            sets = (select(parts.session_id, parts.exercise_id, parts.set_number, parts.weight_kg, parts.reps,
                           parts.time_s, parts.distance_m).join(sessions, sessions.id == parts.session_id)
                    .where(sessions.user_id == user.id).order_by(parts.session_id, parts.id))
            yield name, list(SET_COLUMNS), ([x[0], exercises.get(x[1]), *x[2:]] for x in _batched(s, sets))
        elif name == "entry_versions.csv":
            versions = select(EntryVersion).where(EntryVersion.user_id == user.id).order_by(EntryVersion.id)
            if switched:
                versions = versions.where(EntryVersion.kind != "bodyweight")
            if measured:  # the old table's versions: measurement_revisions.csv holds the new store's
                versions = versions.where(EntryVersion.kind != "measurement")
            for domain in domains:  # the old tables' versions: fitness_revisions.csv holds the new stores'
                versions = versions.where(EntryVersion.kind.not_in(KEPT_APART[domain]))
            yield name, list(VERSION_COLUMNS), ([v.kind, v.entry_id, v.created_at, v.by, v.why,
                                                 _before(v, exercises, tidy)] for (v,) in _batched(s, versions))
        elif name == "feedback.csv":
            notes = select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.id)
            yield name, list(FEEDBACK_COLUMNS), ([getattr(n, c) for c in FEEDBACK_COLUMNS]
                                                 for (n,) in _batched(s, notes))
        elif name == "measurements.csv" and measured:  # one row a kind and day, the one fold's value
            header, columns = _daily()
            yield name, header, ([getattr(d, c) for c in columns] for d in _measured_days(s, user.id))
        else:
            model, renamed = TABLES[name]
            if model is Bodyweight and switched:
                model = store.Weight
            elif not legacy:  # the new activity or food store, once its domain is active
                model = fitness_store.pick(model)
            yield (name, *_table(s, model, renamed, user.id, names, tidy and name in NOTED_FILES))
    if switched:
        from datetime import timedelta
        from app.services.common import VERSION_DAYS
        w = TABLES["weight_metadata.csv"][0].__table__.c
        h = TABLES["weight_revisions.csv"][0].__table__.c
        meta = select(w.id, w.occurred_at, w.original_time, w.zone, w.original_value, w.original_unit, w.revision).where(
            w.user_id == user.id).order_by(w.id)
        prior = select(h.entry_id, h.revision, h.at, h.actor, h.action, h.snapshot).where(
            h.user_id == user.id, h.at >= db.utcnow() - timedelta(days=VERSION_DAYS)).order_by(h.entry_id, h.revision)
        for name, query in (("weight_metadata.csv", meta), ("weight_revisions.csv", prior)):
            yield name, list(query.selected_columns.keys()), _snapshots(_batched(s, query),
                                                                        tidy and name.endswith("_revisions.csv"))
    if measured:
        from datetime import timedelta
        from app.services.common import VERSION_DAYS
        e, h = measure_store.events.c, measure_store.history.c
        hidden = LEFT_OUT if import_store.folded() else (*LEFT_OUT, "notes")  # a note is written only when folded
        logged = select(*(c for c in e if c.name not in hidden)).where(e.user_id == user.id).order_by(e.id)
        prior = select(h.entry_id, h.revision, h.at, h.actor, h.action, h.snapshot).where(
            h.user_id == user.id, h.at >= db.utcnow() - timedelta(days=VERSION_DAYS)).order_by(h.entry_id, h.revision)
        for name, query in (("measurement_events.csv", logged), ("measurement_revisions.csv", prior)):
            yield name, list(query.selected_columns.keys()), _snapshots(_batched(s, query),
                                                                        tidy and name.endswith("_revisions.csv"))
    if domains:
        yield from _fitness_files(s, user.id, exercises, domains, tidy)
    if import_store.folded() and not legacy:
        yield OWN_FILE_NAME, list(OWN_COLUMNS), _own_rows(s, user.id)
        yield BATCHES_FILE_NAME, list(BATCH_COLUMNS), _batch_rows(s, user.id, words)
        yield MAPPINGS_FILE_NAME, list(MAPPING_COLUMNS), _mapping_rows(s, user.id)
        unwritten = _unwritten_rows(s, user.id)
        if unwritten is not None:
            yield UNWRITTEN_FILE_NAME, list(UNWRITTEN_COLUMNS), unwritten
        for name in SAID_FILES:
            yield (name, *_table(s, *SAID_FILES[name], user.id, names))
        asked = shape_store.QuestionAsked
        if s.scalar(select(asked.id).where(asked.user_id == user.id).limit(1)) is not None:
            yield (ASKED_FILE_NAME, *_table(s, shape_store.QuestionAsked, {"name": "question"}, user.id, names))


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


def _mapping_rows(s, user_id: int):
    """import_mappings.csv's rows: each mapping the person saved, in id order, its mapping the JSON text stored."""
    c = import_store.mappings.c
    query = select(*(c[column] for column in MAPPING_COLUMNS)).where(c.user_id == user_id).order_by(c.id)
    return _batched(s, query)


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
               e.created_at, e.updated_at]
    for a, name in _batched(s, select(ExerciseAlias, Exercise.name)
                            .join(Exercise, Exercise.id == ExerciseAlias.exercise_id)
                            .where(ExerciseAlias.user_id == user_id).order_by(ExerciseAlias.id)):
        yield ["alias", a.words, None, None, None, None, name, a.revision, a.created_at, a.updated_at]


def _snapshots(rows, tidy: bool):
    """A revisions file's rows, its last column (snapshot, a stored JSON text) tidied (_tidy_text) when tidy."""
    for row in rows:
        yield [*row[:-1], _tidy_text(row[-1])] if tidy else row


def _fitness_files(s, user_id: int, exercises: dict, domains: list, tidy: bool = False):
    """(name, header, rows) of the files the activity and food stores add: each entry's TIMED columns (a climb's with
    when it was logged, changed and deleted, which context_climbs.csv does not carry), each saved food's revision,
    and each plan row's revision, and the prior versions still kept, as entry_versions.csv gives them; once plans
    have switched, their dated changes after those (plan_changes.csv). tidy (the folded surface, not the legacy
    export): a file of NOTED_FILES gives each entry's note last."""
    from datetime import timedelta
    from app.services.common import VERSION_DAYS
    files = {"activity": (("lift_session_metadata.csv", TIMED), ("cardio_metadata.csv", TIMED),
                          ("climb_metadata.csv", (*TIMED, "logged_by", "created_at", "updated_at", "deleted_at"))),
             "food": (("food_entry_metadata.csv", TIMED), ("saved_food_metadata.csv", ("id", "revision"))),
             "plan": (("goal_metadata.csv", ("id", "revision")), ("routine_metadata.csv", ("id", "revision")),
                      ("program_metadata.csv", ("id", "revision")))}
    for domain in domains:
        for name, columns in files[domain]:
            if tidy and name in NOTED_FILES:
                columns = (*columns, "notes")
            c = TABLES[name][0].__table__.c
            query = select(*(c[column] for column in columns)).where(c.user_id == user_id).order_by(c.id)
            yield name, list(columns), _batched(s, query)
    kept = fitness_store.Revision
    versions = select(kept).where(kept.user_id == user_id, kept.created_at >= db.utcnow() - timedelta(days=VERSION_DAYS)
                                  ).order_by(kept.id)
    yield "fitness_revisions.csv", list(VERSION_COLUMNS), (
        [v.kind, v.entry_id, v.created_at, v.by, v.why, _before(v, exercises, tidy)] for (v,) in _batched(s, versions))
    if "plan" in domains:  # the dated changes of a goal or the program, every one: no sweep takes them
        c = TABLES["plan_changes.csv"][0].__table__.c
        changed = select(*(c[column] for column in PLAN_CHANGE_COLUMNS)).where(c.user_id == user_id).order_by(c.id)
        yield "plan_changes.csv", list(PLAN_CHANGE_COLUMNS), _batched(s, changed)


def _daily() -> tuple[list[str], list[str]]:
    """measurements.csv's header, as the old table gives it, and the attribute of a measure_store.Day for each."""
    columns = [c for c in Measurement.__table__.columns if c.name not in LEFT_OUT]
    return [c.name for c in columns], [c.key for c in columns]


def _write(archive: zipfile.ZipFile, name: str, header: list[str], rows, quoted: bool = False) -> int:
    """One CSV written into the zip as its rows come, the same bytes _csv makes (D11). Returns its row count."""
    with archive.open(name, "w", force_zip64=True) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
        text.write(BOM)
        writer = csv.writer(text)
        writer.writerow(header)
        count = 0
        for row in rows:
            writer.writerow([_cell(v, quoted) for v in row])
            count += 1
        text.flush()
        text.detach()
    return count


def _private_json(private):
    """athlete_context.json's text a piece at a time, or None when it would hold nothing."""
    if not any((private["records"], private["versions"], private["climbing"], private["permissions"]["retain"])):
        return None
    return json.JSONEncoder(ensure_ascii=False, default=str, indent=2).iterencode(private)


def _rebuild_csv(s, user, private, switched=False):
    """The pilot's CSV files. switched (notes on the memory store, not the legacy export): its tables are not read."""
    if private["permissions"]["retain"]:
        yield "context_permissions.csv", ("retain", "share"), [tuple(private["permissions"].values())]
    for key, name, fields in (
        ("records", "context_notes.csv", ("id", "revision", "kind", "scope", "text", "source_domain", "confirmed_at", "expires_at")),
        ("versions", "context_versions.csv", ("id", "revision", "kind", "scope", "text", "source_domain", "confirmed_at", "expires_at")),
        ("climbing", "context_climbs.csv", ("id", "on_date", "scale", "grade", "attempts", "completed")),
    ):
        held = _some(private[key])
        if held is not None:
            yield name, fields, (tuple(row.get(field) for field in fields) for row in held)
    if switched:
        return
    actions = _some(_batched(s, select(ContextReceipt.record_id, ContextReceipt.operation, ContextReceipt.revision)
                             .where(ContextReceipt.user_id == user.id, ContextReceipt.fingerprint.is_not(None),
                                    ContextReceipt.operation != "erase")
                             .order_by(ContextReceipt.record_id, ContextReceipt.revision)))
    if actions is not None:
        yield "context_actions.csv", ("record_id", "operation", "revision"), actions


def export_data(user_id: int, *, legacy=False, notes=False) -> dict:
    """Every row this person owns, deleted rows included. See the module notes: with SINK set, written there. notes:
    context.json too, with the memory store active and legacy False."""
    sink = SINK.get()
    with db.new_session() as s:
        one_moment(s)
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        # The exercise list is Spotter's shared list, not the person's rows: its names are held as a map, with the
        # person's own exercises (0031), never another person's.
        names = {"exercise": {i: n for i, n in s.execute(select(Exercise.id, Exercise.name).where(
            or_(Exercise.user_id.is_(None), Exercise.user_id == user_id)))}}
        from app.context_models import climbs
        from app.services.athlete_context import export as context_export

        switched = fitness_store.active("memory") and not legacy  # the pilot's notes are the legacy export's alone
        # Switched, the pilot's retired tables are not read at all: what the file would hold of them is empty.
        private = (dict(permissions={"retain": False, "share": False}, records=[], versions=[]) if switched
                   else context_export(s, user_id))
        c = fitness_store.climbs.c if fitness_store.active("activity") and not legacy else climbs.c
        day = c.date.label("on_date") if "date" in c else c.on_date  # the new store's climbs, under the file's names
        climb_columns = (c.id, day, c.scale, c.grade, c.attempts, c.completed)
        private["climbing"] = _Read(s, select(*climb_columns).where(c.user_id == user_id).order_by(day, c.id))
        extra = _private_json(private)
        rows, files, words = {}, None, dict(FOLDED_WORDS)
        kept = None
        if switched and notes:
            from app.services import memory
            kept = json.dumps(memory.export(s, user_id), ensure_ascii=False, indent=2).encode("utf-8")

        def about() -> str:  # README.txt, once the files it names are written
            readme = _readme(legacy, words, (*rows, MANIFEST_NAME))
            return readme if kept is None else readme.replace(
                "\nDeleted rows are included", NOTES_FILE + "\nDeleted rows are included", 1)

        manifest = import_store.folded() and not legacy  # Stage 9, P5: the archive's list of its files, last
        quoted = manifest  # the same surface: a leading apostrophe doubled (_cell)
        if sink is None:
            files = {}
            for name, header, lines in _files(s, user, names, legacy, words):
                lines = list(lines)
                files[name], rows[name] = _csv(header, lines, quoted), len(lines)
            for name, header, lines in _rebuild_csv(s, user, private, switched):
                lines = list(lines)
                files[name], rows[name] = _csv(header, lines, quoted), len(lines)
            files["README.txt"] = about()
            if extra is not None:
                files["athlete_context.json"] = "".join(extra).encode("utf-8")
            if kept is not None:
                files["context.json"] = kept
            if manifest:
                listed = _manifest(list(files), rows)
                files[MANIFEST_NAME], rows[MANIFEST_NAME] = _csv(list(MANIFEST_COLUMNS), listed, quoted), len(listed)
        else:
            with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, header, lines in _files(s, user, names, legacy, words):
                    rows[name] = _write(archive, name, header, lines, quoted)
                for name, header, lines in _rebuild_csv(s, user, private, switched):
                    rows[name] = _write(archive, name, header, lines, quoted)
                archive.writestr("README.txt", about())
                if extra is not None:
                    with archive.open("athlete_context.json", "w", force_zip64=True) as raw:
                        raw.writelines(piece.encode("utf-8") for piece in extra)
                if kept is not None:
                    archive.writestr("context.json", kept)
                if manifest:
                    listed = _manifest(archive.namelist(), rows)
                    rows[MANIFEST_NAME] = _write(archive, MANIFEST_NAME, list(MANIFEST_COLUMNS), listed, quoted)
    total = sum(rows.values())
    out = {"rows": rows,
           "summary": (f"{formatting.show(total, 'count')} rows in {formatting.show(len(rows), 'count')} CSV "
                       "files, deleted rows included, times in UTC.")}
    return out if files is None else {"files": files, **out}
