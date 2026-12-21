"""Stage 9, job T-C: the id counter and the fast yes. On PostgreSQL each kind takes its ids from its own sequence
(migration 0033), so one account's import no longer holds a row every other account's write of that kind waits on;
the measurements are the rig's (pg_stage9.py, pg-6.log). Here, on SQLite: ids taken many at once and in order, the
writer's fence, the head the code runs at, an import's yes written many rows to a statement with exactly the rows and
answers the one-row path gives, one read of the weigh-ins a review needs, the import limit of 50,000 on the folded
surface (10,000 elsewhere), a food day with one bad entry, and an import after an undo. Each was written to fail before
its change, or is named a guard where today's tree already held. Synthetic data only; no network; in-process clients
only; the clock is frozen at the neighbours' NOW."""

import dataclasses
from datetime import date, timedelta

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import event, func, select, text

from app import db, fitness_store, import_store, measure_store, services
from app import weight_store as store
from app.models import Base
from app.services import import_file, import_undo, imports
from tests.conftest import alembic_config
from tests.test_rebirth_import_batch import food, imported, lifts, run, waist, weigh
from tests.test_rebirth_import_page import UNITS, shown, staged, yes
from tests.test_rebirth_memory import NOW, _switch_memory, _use, ok, person, switched  # noqa: F401 - fixtures
from tests.test_rebirth_plans import _migrated, _switch

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


class Statements:
    """Every statement the app's engine sends while open, as text."""

    def __init__(self):
        self.sent = []

    def __enter__(self):
        event.listen(db.get_engine(), "before_cursor_execute", self._seen)
        return self

    def __exit__(self, *exc):
        event.remove(db.get_engine(), "before_cursor_execute", self._seen)

    def _seen(self, conn, cursor, statement, parameters, context, executemany):
        self.sent.append(statement)

    def count(self, start: str) -> int:
        return sum(1 for x in self.sent if " ".join(x.split()).upper().startswith(start.upper()))


def last_id(kind: str) -> int:
    with db.new_session() as s:
        return s.scalar(select(store.writer.c.last_id).where(store.writer.c.kind == kind))


def day(n: int) -> str:
    return (NOW.date() - timedelta(days=n)).isoformat()


def meal(on, *entries):
    return {"kind": "food_entry", "date": on, "entries": list(entries)}


def eaten(description, kcal, which="lunch", **more):
    return {"description": description, "kcal": kcal, "meal": which, **more}


def session(on, *sets, notes=None):
    return {"kind": "lift_session", "date": on, "sets": list(sets), **({"notes": notes} if notes else {})}


def counts(view) -> dict:
    return {g["key"]: g["rows"] for g in view["groups"]}


def live_of(model, uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid,
                                                                       model.deleted_at.is_(None)))


# ---------------------------------------------------------------- 1. the counter

def test_ids_of_a_kind_are_taken_many_at_once_in_ascending_order_and_last_id_keeps_count_on_sqlite(person):
    before = last_id("food_entry")
    with db.session_scope() as s:
        ids = store.allocate_many(s, "food_entry", 5)
        one = store.allocate(s, "food_entry")
    assert ids == list(range(before + 1, before + 6)) and one == before + 6
    assert last_id("food_entry") == before + 6


def test_a_process_of_another_writer_takes_no_id(person, monkeypatch):
    other = dataclasses.replace(store.get_settings(), weight_writer="someone-else")
    with db.session_scope() as s:
        s.execute(select(1))  # the session's admission ran as this process
        monkeypatch.setattr(store, "get_settings", lambda: other)
        with pytest.raises(store.WrongWriter):
            store.allocate_many(s, "bodyweight", 3)
        monkeypatch.undo()


def test_an_exhausted_range_takes_no_id(person):
    with db.session_scope() as s:
        s.execute(store.writer.update().where(store.writer.c.kind == "measurement").values(last_id=store.LIMIT - 2))
    with db.session_scope() as s:
        with pytest.raises(store.WrongWriter):
            store.allocate_many(s, "measurement", 3)
        assert store.allocate_many(s, "measurement", 2) == [store.LIMIT - 1, store.LIMIT]


def test_the_code_runs_at_0033_and_a_switched_process_starts_only_there():
    assert ScriptDirectory.from_config(alembic_config("sqlite://")).get_current_head() == "0033"
    assert store.SEQUENCES == "0033" and store.REVISIONS[-1] == "0033" and store.heads_for() == ("0033",)
    assert set(store.TABLES) == {kind for kind, _, _ in store.DOMAINS}


def test_0033_names_one_sequence_per_kind_and_nothing_on_sqlite(switched):
    source = (ROOT / "migrations" / "versions" / "0033_id_sequences.py").read_text(encoding="utf-8")
    for kind, table in store.TABLES.items():
        assert f'("{kind}", "{table}")' in source, kind
    assert "AS integer MINVALUE 1 MAXVALUE {LIMIT} NO CYCLE" in source and "ACCESS EXCLUSIVE" in source
    with db.new_session() as s:
        assert s.scalar(text("SELECT version_num FROM alembic_version")) == "0033"


def test_one_flush_takes_each_kinds_ids_at_once_and_reads_the_zone_once(person):
    with Statements() as seen:
        with db.session_scope() as s:
            Food = fitness_store.FoodLog
            s.add_all(Food(user_id=person, date=date(2026, 12, 1 + k), meal="lunch", description="Rice", kcal=500,
                           source="you_said", estimated=False, logged_by="web", dedupe_key=f"k{k}") for k in range(6))
            s.flush()
            ids = [row.id for row in s.scalars(select(Food).where(Food.user_id == person).order_by(Food.date))]
    assert seen.count("UPDATE fitness_writer") == 1
    assert sum(1 for x in seen.sent if "time_zone" in x and x.lstrip().upper().startswith("SELECT")) == 1
    assert ids == sorted(ids) and len(set(ids)) == 6


# ---------------------------------------------------------------- 2. the fast yes

FILE = [
    weigh(day(30), 80.4), weigh(day(29), 80.6), weigh(day(28), 80.1), weigh(day(20), 81.0),
    {**weigh(day(19), 177.5), "units": {"weight_unit": "lb"}},
    waist(day(28), 86.5), waist(day(21), 86.0),
    session(day(27), {"exercise": "Back Squat", "weight": 100, "reps": 5, "times": 3},
            {"exercise": "Bench Press", "weight": 70, "reps": 8}, notes="Heavy day"),
    session(day(25), {"exercise": "Deadlift", "weight": 140, "reps": 3}, {"exercise": "Deadlift", "weight": 150,
                                                                          "reps": 1}),
    meal(day(27), eaten("Oats", 400, "breakfast", protein_g=12, carbs_g=60, fat_g=7),
         eaten("Rice and dal", 650, "lunch", portion="1 plate")),
    meal(day(26), eaten("Roti", 300, "dinner")),
    meal(day(24), eaten("Banana", 105, "snack"), eaten("Paneer", "1,250", "dinner"), eaten("Curd", 90, "dinner")),
    run(day(27), 30), {"kind": "cardio_entry", "date": day(24), "exercise": "Outdoor Walk", "minutes": 45,
                       "distance": 4, "notes": "Evening"},
]


def scenario(uid) -> dict:
    """One account's mixed file through the page, a held day chosen "file", and an assistant's bound import: every
    answer the person and the assistant read."""
    ok(services.log_bodyweight(uid, {"kg": 79.5, "date": day(29)}, "web"))
    ok(services.log_food(uid, {"entries": [{"description": "Toast", "kcal": 200, "meal": "breakfast"}],
                               "date": day(26)}, "web"))
    answers = {}
    batch = staged(uid, *FILE)
    answers["view"] = shown(uid, batch)
    answers["review"] = shown(uid, batch, True)
    answers["choose"] = ok(import_file.choose(uid, batch, answers["view"]["version"], "day", day(29), "bodyweight",
                                              "file"))
    answers["after"] = shown(uid, batch)
    answers["yes"] = ok(yes(uid, batch))
    answers["chat"] = imported(uid, weigh(day(12), 80.9), lifts(day(12)), food(day(12), 700), run(day(11)),
                               waist(day(11), 85.5))
    return answers


def everything() -> dict:
    """Every row of every table the app knows, by primary key."""
    out = {}
    with db.new_session() as s:
        for table in Base.metadata.sorted_tables:
            order = list(table.primary_key.columns) or list(table.c)
            out[table.name] = [dict(row._mapping) for row in s.execute(select(table).order_by(*order))]
    return out


# What is random by design (secrets.token_urlsafe): a preview's token, and the batch's hash of it
RANDOM = {("import_batch", "proposal"), ("weight_proposal", "token")}


def test_a_yes_written_many_rows_to_a_statement_stores_and_answers_exactly_as_one_row_at_a_time(
        switched, make_user, tmp_path, monkeypatch):
    uid = make_user(subject="user_tc_same", time_zone="UTC").id
    fast = scenario(uid)
    fast_rows = everything()
    db.dispose()
    url = _migrated(tmp_path, "one-at-a-time.db")
    _switch(url)
    _switch_memory(url)
    _use(url, monkeypatch)
    monkeypatch.setattr(imports, "CHUNK", 0)  # the one-row path: the ORM, one INSERT a row
    assert make_user(subject="user_tc_same", time_zone="UTC").id == uid
    slow = scenario(uid)
    slow_rows = everything()
    for name in fast:
        a, b = fast[name], slow[name]
        for key in ("version", "token", "proposal"):
            if isinstance(a, dict) and key in a:
                a, b = {**a, key: None}, {**b, key: None}
        assert a == b, name
    assert set(fast_rows) == set(slow_rows)
    for table in fast_rows:
        assert len(fast_rows[table]) == len(slow_rows[table]), table
        for k, (x, y) in enumerate(zip(fast_rows[table], slow_rows[table])):
            for column in x:
                if (table, column) not in RANDOM:
                    assert x[column] == y[column], f"{table} row {k} column {column}: {x[column]!r} != {y[column]!r}"
    written = {t: len(r) for t, r in fast_rows.items() if r}
    for table in ("weight_reading", "measurement_event", "activity_session", "activity_set", "food_log",
                  "activity_cardio", "import_item", "weight_revision"):
        assert written.get(table), f"the scenario wrote nothing to {table}"


def test_a_big_yes_sends_a_few_statements_however_many_entries_it_writes(person):
    rows = [weigh(day(400 - k), 80 + (k % 7) / 10) for k in range(300)]
    rows += [meal(day(400 - k), eaten("Rice", 500), eaten("Dal", 200, "dinner")) for k in range(300)]
    rows += [session(day(400 - k), {"exercise": "Back Squat", "weight": 100, "reps": 5, "times": 3}) for k in range(150)]
    rows += [run(day(400 - k), 30) for k in range(0, 300, 3)]
    batch = staged(person, *rows)
    version = shown(person, batch)["version"]
    with Statements() as seen:
        out = ok(import_file.confirm(person, batch, version))
    entries = 300 + 600 + 150 + 100
    assert live_of(store.Weight, person) == 300 and live_of(fitness_store.FoodLog, person) == 600
    assert out
    assert len(seen.sent) < 250, f"{len(seen.sent)} statements for {entries} entries"
    assert seen.count("UPDATE fitness_writer") <= 5
    assert sum(1 for x in seen.sent if "time_zone" in x and x.lstrip().upper().startswith("SELECT")) <= 3


def test_ids_one_import_takes_ascend_in_the_order_its_entries_are_written(person):
    """A guard: it held before the change too."""
    imported(person, weigh(day(5), 80), weigh(day(4), 80.2), weigh(day(3), 80.1), food(day(5)), food(day(4)),
             food(day(3)))
    with db.new_session() as s:
        for model, kind in ((store.Weight, "bodyweight"), (fitness_store.FoodLog, "food_entry")):
            by_date = [row.id for row in s.scalars(select(model).where(model.user_id == person)
                                                   .order_by(model.date, model.id))]
            assert by_date == sorted(by_date), model
            assert last_id(kind) == max(by_date), kind  # SQLite's counter stands at the last id it gave


def test_a_review_reads_the_weigh_ins_once_however_many_days_the_file_has(person):
    rows = [weigh(day(60 - k), 80 + (k % 5) / 10) for k in range(40)]
    batch = staged(person, *rows)
    with Statements() as seen:
        shown(person, batch)
    baseline = "SELECT weight_reading.date, weight_reading.kg, weight_reading.id, weight_reading.revision"
    reads = [x for x in seen.sent if " ".join(x.split()).startswith(baseline)]
    assert 1 <= len(reads) <= 2, f"{len(reads)} reads of the weigh-ins' 7 days for one preview of 40 days"


# ---------------------------------------------------------------- 3. the limit

def test_the_folded_import_limit_is_50000(person):
    assert imports.FOLDED_IMPORT_LIMIT == 50_000 and imports._limit() == 50_000
    batch = staged(person, weigh(day(3), 80))
    assert shown(person, batch)["quota"] == {"imported": 0, "limit": 50_000, "within": True}


def test_off_the_folded_surface_the_limit_stays_10000(make_user):
    """A guard: the rebuild off answers as before."""
    uid = make_user(time_zone="UTC").id
    out = services.import_entries(uid, {"rows": [weigh(day(3), 80)], "weight_unit": "kg"}, "claude")
    assert out["import_limit"] == 10_000 and imports.IMPORT_LIMIT == 10_000


def test_a_first_import_over_the_limit_on_a_fresh_account_is_a_plain_refusal(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    batch = staged(person, weigh(day(5), 80), weigh(day(4), 80), weigh(day(3), 80))
    out = import_file.confirm(person, batch, shown(person, batch)["version"])
    assert out["error"] == "too_many_imported" and "wait" not in out["message"].casefold()
    assert live_of(store.Weight, person) == 0


# ---------------------------------------------------------------- 4a. one bad food entry

def test_one_bad_food_entry_leaves_only_itself_out_and_the_rest_of_the_day_goes_in(person):
    batch = staged(person, meal(day(4), eaten("Banana", 105, "snack"), eaten("Paneer", "1,250", "dinner"),
                                eaten("Curd", 90, "dinner")))
    view = shown(person, batch)
    assert counts(view)["ready"] == 1 and view["writes"] == 2
    invalid = next(g for g in view["groups"] if g["key"] == "invalid")
    assert invalid["rows"] == 1 and any("1,250" in line for line in invalid["examples"])
    ok(yes(person, batch))
    with db.new_session() as s:
        Food = fitness_store.FoodLog
        assert sorted(s.scalars(select(Food.description).where(Food.user_id == person))) == ["Banana", "Curd"]


def test_a_food_day_with_every_entry_bad_is_refused_whole_as_before(person):
    """A guard: with nothing good in it, the row fails as it did."""
    batch = staged(person, meal(day(4), eaten("Paneer", "1,250", "dinner")), weigh(day(4), 80))
    view = shown(person, batch)
    assert counts(view)["invalid"] == 1 and view["writes"] == 1


# ---------------------------------------------------------------- 4b. after an undo

ROWS = [weigh(day(9), 80.2), waist(day(9), 86), lifts(day(9)), food(day(9)), run(day(9))]


def test_after_an_undo_the_same_file_writes_again_and_nothing_is_already_there(person):
    first = staged(person, *ROWS)
    ok(yes(person, first))
    assert ok(import_undo.confirm(person, first, ok(import_undo.preview(person, first))["code"]))
    assert live_of(store.Weight, person) == 0
    again = staged(person, *ROWS)
    view = shown(person, again)
    assert counts(view)["duplicate"] == 0 and counts(view)["ready"] == 5, counts(view)
    ok(yes(person, again))
    for model in (store.Weight, measure_store.Event, fitness_store.ActivitySession, fitness_store.FoodLog,
                  fitness_store.ActivityCardio):
        assert live_of(model, person) == 1, model


def test_after_an_undo_a_sourced_row_with_the_same_content_writes_again(person):
    rows = [{**weigh(day(9), 80.2), "source": {"id": "w1"}}, {**run(day(9)), "source": {"id": "r1"}}]
    first = staged(person, *rows, source="strava")
    ok(yes(person, first))
    assert ok(import_undo.confirm(person, first, ok(import_undo.preview(person, first))["code"]))
    again = staged(person, *rows, source="strava")
    view = shown(person, again)
    assert counts(view)["duplicate"] == 0 and counts(view)["ready"] == 2, counts(view)
    ok(yes(person, again))
    assert live_of(store.Weight, person) == 1 and live_of(fitness_store.ActivityCardio, person) == 1


def test_an_entry_the_person_deleted_still_holds_its_row(person):
    """A guard: a deleted import no undo took back never comes back."""
    imported(person, weigh(day(9), 80.2))
    with db.new_session() as s:
        wid = s.scalar(select(store.Weight.id).where(store.Weight.user_id == person))
    ok(services.delete_entry(person, "bodyweight", wid, "web"))
    assert live_of(store.Weight, person) == 0
    again = staged(person, weigh(day(9), 80.2))
    assert counts(shown(person, again))["duplicate"] == 1
