"""A Spotter export read back into a fresh account and exported again: what must come back, and the explicit list of
what does not, each with why (Stage 9, fix job F). Used by tests/browser/test_import_p5.py and by the PostgreSQL rig's
step 7, so both compare the same way. docs/rebirth.md, under the round trip, says the same list in plain words.

Every file of either archive is compared, every column of every live row, unless it is named below. A row is compared
by its values, never by its id: a metadata file's row is joined to its entry by id first, and a set to its session,
so each column is read beside the entry it belongs to. Deleted rows are left out of the first archive: an import never
brings back a deleted entry (the import page leaves them out, "Deleted in Spotter")."""

import csv
import io

BY_DESIGN, NOT_YET = "by design", "not restored yet"
PLANS = "goals, routines and the program: an import brings entries only"
SAVED = "saved foods: an import brings entries only"
NOTES = "private notes: an import brings entries only"
VERSIONS = "an entry's earlier versions, kept for its undo"
CLIMBS = "climbs"

# file: (kind, why). A file named here is not compared.
FILES = {
    "account.csv": (BY_DESIGN, "the account and its settings: the new account keeps its own identity and rights"),
    "goals.csv": (BY_DESIGN, PLANS), "goal_metadata.csv": (BY_DESIGN, PLANS),
    "routines.csv": (BY_DESIGN, PLANS), "routine_metadata.csv": (BY_DESIGN, PLANS),
    "programs.csv": (BY_DESIGN, PLANS), "program_metadata.csv": (BY_DESIGN, PLANS),
    "plan_changes.csv": (BY_DESIGN, PLANS),
    "saved_foods.csv": (BY_DESIGN, SAVED), "saved_food_metadata.csv": (BY_DESIGN, SAVED),
    "feedback.csv": (BY_DESIGN, "notes sent to Spotter's maker: not the person's entries"),
    "import_batches.csv": (BY_DESIGN, "the record of earlier imports: never replayed, and the new account holds the "
                                      "record of this import"),
    "import_mappings.csv": (BY_DESIGN, "the column choices saved on the import page: never read back, and the new "
                                       "account saves its own as it reads each file"),
    "import_unwritten.csv": (BY_DESIGN, "the parts of an import not yet written: a record, never replayed"),
    "context.json": (BY_DESIGN, NOTES), "context_notes.csv": (BY_DESIGN, NOTES),
    "context_versions.csv": (BY_DESIGN, NOTES), "context_permissions.csv": (BY_DESIGN, NOTES),
    "context_actions.csv": (BY_DESIGN, NOTES),
    "entry_versions.csv": (NOT_YET, VERSIONS), "fitness_revisions.csv": (NOT_YET, VERSIONS),
    "weight_revisions.csv": (NOT_YET, VERSIONS), "measurement_revisions.csv": (NOT_YET, VERSIONS),
    "measurement_events.csv": (NOT_YET, "a measurement's events: each day comes back as one event, the day's value in "
                                        "Spotter's unit, so water or steps added in parts come back as the day's "
                                        "total, and a size logged in inches comes back in cm"),
    "context_climbs.csv": (NOT_YET, CLIMBS), "climb_metadata.csv": (NOT_YET, CLIMBS),
    "athlete_context.json": (NOT_YET, CLIMBS),
}

# (file, column): (kind, why); file "*" is every file. A column named here is not compared.
COLUMNS = {
    ("*", "id"): (BY_DESIGN, "an id: the new account gives its own"),
    ("*", "created_at"): (BY_DESIGN, "when the row was written: the import's own time"),
    ("*", "updated_at"): (BY_DESIGN, "when the row was last changed: the import's own time"),
    ("*", "logged_by"): (BY_DESIGN, "who logged it: every imported entry is logged by import"),
    ("*", "deleted_at"): (BY_DESIGN, "only live entries are compared: a deleted one is never imported"),
    ("*", "revision"): (NOT_YET, "how many times an entry was changed: it starts again at 1, as the earlier "
                                 "versions are not restored"),
    ("manifest.csv", "rows"): (BY_DESIGN, "each file's count of rows, deleted ones included: the rows themselves are "
                                          "compared file by file, the live ones"),
    ("lift_sets.csv", "session_id"): (BY_DESIGN, "an id: each set is compared beside its session instead"),
    ("food_entries.csv", "saved_food_id"): (BY_DESIGN, "the saved food an entry came from: saved foods are not "
                                                       "imported, so it names nothing in the new account"),
    ("food_entries.csv", "saved_food"): (BY_DESIGN, "the same saved food, by name"),
    ("weight_metadata.csv", "occurred_at"): (NOT_YET, "the time of day a weigh-in was taken: it comes back with its "
                                                      "date only"),
    ("weight_metadata.csv", "original_time"): (NOT_YET, "the same time, as it was written"),
    ("lift_session_metadata.csv", "occurred_at"): (NOT_YET, "the time of day an entry happened: dates only"),
    ("lift_session_metadata.csv", "original_time"): (NOT_YET, "the same time, as it was written"),
    ("cardio_metadata.csv", "occurred_at"): (NOT_YET, "the time of day an entry happened: dates only"),
    ("cardio_metadata.csv", "original_time"): (NOT_YET, "the same time, as it was written"),
    ("food_entry_metadata.csv", "occurred_at"): (NOT_YET, "the time of day an entry happened: dates only"),
    ("food_entry_metadata.csv", "original_time"): (NOT_YET, "the same time, as it was written"),
    ("*", "zone"): (NOT_YET, "the time zone an entry's day was taken in: an imported entry takes the importing "
                             "account's zone"),
}

# A metadata file's rows, joined by id to the entry file they describe.
JOINS = {"weight_metadata.csv": "bodyweight.csv", "lift_session_metadata.csv": "lift_sessions.csv",
         "cardio_metadata.csv": "cardio_entries.csv", "food_entry_metadata.csv": "food_entries.csv"}


def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def skipped(origin: str, column: str) -> tuple | None:
    return COLUMNS.get((origin, column)) or COLUMNS.get(("*", column))


def _entries(files: dict) -> dict[str, list[dict]]:
    """Each compared CSV file's live rows, every column keyed origin file:column, a metadata row joined to its entry
    and a set to its session."""
    tables = {n: table(t) for n, t in files.items() if n.endswith(".csv") and n not in FILES}
    meta = {JOINS[m]: {r["id"]: r for r in rows} for m, rows in tables.items() if m in JOINS}
    origin = {main: m for m, main in JOINS.items()}
    out = {}
    for name, rows in tables.items():
        if name in JOINS or name == "lift_sets.csv":
            continue
        kept = []
        for r in rows:
            if (r.get("deleted_at") or "").strip():
                continue
            row = {f"{name}:{k}": v for k, v in r.items()}
            if name in meta:
                extra = meta[name].get(r.get("id"), {})
                row.update({f"{origin[name]}:{k}": v for k, v in extra.items()})
            kept.append(row)
        out[name] = kept
    if "lift_sets.csv" in tables:
        sessions = {r["lift_sessions.csv:id"]: r for r in out.get("lift_sessions.csv", [])}
        out["lift_sets.csv"] = [{**{f"lift_sets.csv:{k}": v for k, v in r.items()}, **sessions[r["session_id"]]}
                                for r in tables["lift_sets.csv"] if r["session_id"] in sessions]
    if "manifest.csv" in out:  # the archive's list of files: each compared file with its rows
        out["manifest.csv"] = [r for r in out["manifest.csv"] if r["manifest.csv:file"] not in FILES]
    return out


def _compared(row: dict) -> tuple:
    return tuple(sorted((k, v) for k, v in row.items() if not skipped(*k.split(":", 1))))


def differences(first: dict, second: dict) -> list[str]:
    """Every difference between the two archives that the lists above do not name, in words; [] when none."""
    problems = []
    for name in sorted(set(first) | set(second)):
        if name in FILES or name.endswith(".csv"):
            continue
        if first.get(name) != second.get(name):
            problems.append(f"{name}: differs")
    a, b = _entries(first), _entries(second)
    for name in sorted(set(a) | set(b)):
        rows_a, rows_b = sorted(map(_compared, a.get(name, []))), sorted(map(_compared, b.get(name, [])))
        if rows_a == rows_b:
            continue
        only_a = [r for r in rows_a if r not in rows_b]
        only_b = [r for r in rows_b if r not in rows_a]
        problems.append(f"{name}: {len(rows_a)} rows before, {len(rows_b)} after; only before: "
                        f"{[dict(r) for r in only_a[:3]]}; only after: {[dict(r) for r in only_b[:3]]}")
    return problems


def not_restored(kind: str) -> list[str]:
    """The files and columns of one kind (BY_DESIGN or NOT_YET), each with why, as lines."""
    lines = [f"{name}: {why}" for name, (k, why) in FILES.items() if k == kind]
    lines += [f"{'every file' if f == '*' else f}, {column}: {why}" for (f, column), (k, why) in COLUMNS.items()
              if k == kind]
    return lines
