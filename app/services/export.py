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
      The call log is not exported: it holds no content, only that calls happened.
    Rows are in id order. The csv module writes them (RFC 4180: CRLF line ends, quotes where needed).
    - Each CSV starts with the UTF-8 byte-order mark (D16), so a spreadsheet reads it as UTF-8. The web
      writes the text as it gets it.
    - Every number is in kg and km, whatever units the account shows (contract units.md); account.csv names the
      units chosen, weight_unit and distance_unit, blank when none was. A set's time_s is seconds and distance_m
      metres, on every account (exercise-list.md R16); lift_sets.csv has them after reps (R15).
    - Headers are lower snake_case, a fixed-unit number column named with its unit (weight_kg,
      avg_hr_bpm). A text cell that starts with =, +, - or @ gets a leading apostrophe, so a
      spreadsheet shows it as text and never runs it as a formula.

Returns {files: {name: text}, rows: {name: count} (every CSV, README.txt aside), summary}.

Streamed (security part 2, D11). With SINK set to a path (web.export_page sets it), the same files are written into
a zip at that path as their rows are read, and the answer is {rows, summary} with no files. Every table is read in
batches of BATCH_ROWS (a server-side cursor on Postgres), inside the one transaction of one_moment, and written as
read: nothing holds a whole table or a whole file in memory. The bytes of each file are the same either way.
"""

import csv
import io
import json
import zipfile
from contextvars import ContextVar
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select

from app import db, formatting
from app.models import (
    Bodyweight, CardioEntry, EntryVersion, Exercise, Feedback, FoodEntry, Goal, LiftSession, LiftSet, Measurement,
    Program, Routine, SavedFood, User,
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
    "measurements.csv": (Measurement, {}),
    "goals.csv": (Goal, {"exercise_id": "exercise"}),
    "saved_foods.csv": (SavedFood, {}),
    "routines.csv": (Routine, {}),
    "programs.csv": (Program, {}),
    "food_entries.csv": (FoodEntry, {"saved_food_id": "saved_food"}),
    "cardio_entries.csv": (CardioEntry, {"exercise_id": "exercise", "avg_hr": "avg_hr_bpm"}),
}
BOM = "\ufeff"           # the byte-order mark each CSV starts with (D16)
FORMULA_START = "=+-@"   # what a spreadsheet would read as the start of a formula
SET_COLUMNS = ("session_id", "exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m")
VERSION_COLUMNS = ("kind", "entry_id", "created_at", "by", "why", "before")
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


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # 100.0 kcal is written 100
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str) and value and value[0] in FORMULA_START:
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


def _table(s, model, renamed: dict, user_id: int, names: dict) -> tuple[list[str], object]:
    """(the header, the rows as lists), the rows read in batches as they are taken."""
    columns = [c for c in model.__table__.columns if c.name not in LEFT_OUT]
    header = [renamed.get(c.name, c.name) for c in columns]
    statement = select(model)
    if model is FoodEntry:  # the saved food by name, and its id beside it: joined, never a map of every saved food
        header.insert(header.index("saved_food"), "saved_food_id")
        statement = select(model, SavedFood.name).outerjoin(
            SavedFood, (SavedFood.id == FoodEntry.saved_food_id) & (SavedFood.user_id == user_id))
    statement = statement.where(model.user_id == user_id).order_by(model.id)

    def rows():
        for found in _batched(s, statement):
            row, food = found[0], (found[1] if model is FoodEntry else None)
            values = []
            for c in columns:
                value = getattr(row, c.key)
                if c.name == "exercise_id":
                    value = names["exercise"].get(value)
                elif c.name == "saved_food_id":
                    values.append(value)
                    value = food
                values.append(value)
            yield values

    return header, rows()


def _before(version: EntryVersion, exercises: dict) -> str:
    """A version's values for entry_versions.csv. See the module notes."""
    values = {k: x for k, x in json.loads(version.before).items() if k not in LEFT_OUT}
    if "sets" in values:
        values["sets"] = [{"exercise": exercises.get(e), "set_number": n, "weight_kg": w, "reps": r, "time_s": t,
                           "distance_m": d} for e, n, w, r, t, d in version_sets(values["sets"])]
    if version.kind == CardioEntry.__tablename__:  # the activity by name, where the id was
        values = {"exercise" if k == "exercise_id" else k: exercises.get(x) if k == "exercise_id" else x
                  for k, x in values.items()}
    return json.dumps(values, ensure_ascii=False)


def one_moment(s) -> None:
    """On Postgres, the session's reads from here on are one REPEATABLE READ, READ ONLY transaction (hardening D2):
    every file reads the database as it stood at the first read, so a session's sets are never read after an edit
    its row was read before. Set through the connection's execution options before the first read. SQLite as before:
    the tests and a laptop."""
    if s.get_bind().dialect.name == "postgresql":
        s.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})


def _files(s, user: User, names: dict):
    """(name, header, rows) for each CSV in ORDER, the rows read in batches as they are taken (D11)."""
    account = [user.id, user.email, user.name, user.time_zone, user.weight_unit, user.distance_unit,
               user.calorie_target_kcal, user.protein_target_g, user.carbs_target_g, user.fat_target_g,
               user.target_sessions_per_week, user.target_cardio_minutes_per_week, user.add_back_exercise_kcal,
               user.claude_can, user.delete_in_chat, user.created_at]
    exercises = names["exercise"]
    for name in ORDER:
        if name == "account.csv":
            yield name, list(ACCOUNT_COLUMNS), iter([account])
        elif name == "lift_sets.csv":
            sets = (select(LiftSet.session_id, LiftSet.exercise_id, LiftSet.set_number, LiftSet.weight_kg, LiftSet.reps,
                           LiftSet.time_s, LiftSet.distance_m).join(LiftSession)
                    .where(LiftSession.user_id == user.id).order_by(LiftSet.session_id, LiftSet.id))
            yield name, list(SET_COLUMNS), ([x[0], exercises.get(x[1]), *x[2:]] for x in _batched(s, sets))
        elif name == "entry_versions.csv":
            versions = select(EntryVersion).where(EntryVersion.user_id == user.id).order_by(EntryVersion.id)
            yield name, list(VERSION_COLUMNS), ([v.kind, v.entry_id, v.created_at, v.by, v.why, _before(v, exercises)]
                                                for (v,) in _batched(s, versions))
        elif name == "feedback.csv":
            notes = select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.id)
            yield name, list(FEEDBACK_COLUMNS), ([getattr(n, c) for c in FEEDBACK_COLUMNS]
                                                 for (n,) in _batched(s, notes))
        else:
            model, renamed = TABLES[name]
            yield (name, *_table(s, model, renamed, user.id, names))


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


def export_data(user_id: int) -> dict:
    """Every row this person owns, deleted rows included. See the module notes: with SINK set, written there."""
    sink = SINK.get()
    with db.new_session() as s:
        one_moment(s)
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        # The exercise list is Spotter's shared list, not the person's rows: its names are held as a map.
        names = {"exercise": {i: n for i, n in s.execute(select(Exercise.id, Exercise.name))}}
        rows, files = {}, None
        if sink is None:
            files = {}
            for name, header, lines in _files(s, user, names):
                lines = list(lines)
                files[name], rows[name] = _csv(header, lines), len(lines)
            files["README.txt"] = README
        else:
            with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, header, lines in _files(s, user, names):
                    rows[name] = _write(archive, name, header, lines)
                archive.writestr("README.txt", README)
    total = sum(rows.values())
    out = {"rows": rows,
           "summary": (f"{formatting.show(total, 'count')} rows in {formatting.show(len(ORDER), 'count')} CSV "
                       "files, deleted rows included, times in UTC.")}
    return out if files is None else {"files": files, **out}
