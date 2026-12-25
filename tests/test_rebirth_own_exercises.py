"""Stage 9, package PX-A: a person's own exercises and their own names for exercises, on the folded surface (the
rebuild on, every store switched). The store (migration 0031), the deploy sync, the resolver order, the writes
(create, rename, link, hide, merge_into, alias), the cap and the clash rule, a personal lift's bests kept apart from
the shared lift it is a kind of, the reads, erasure, purge and the export. Off the folded surface nothing of it is
reached, and every answer is as before. Synthetic data only; no network; the clock is frozen at the neighbours' NOW.
Account isolation is tests/test_rebirth_own_isolation.py."""

import csv
import io
import json

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app import db, exercises, fitness_store, import_store, rules, services
from app.memory_store import MemoryNote
from app.models import Exercise, ExerciseAlias
from app.services import account, common, exercises_own as own_ex, export, memory
from tests.conftest import alembic_config
from tests.test_rebirth_agent_surface import mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, NOW, choose, ok, person, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SLED = "Zorbo Sled Drive"          # a name Spotter's list does not take
MACHINE = "Pendulum Squat Machine 7Q"


def lift_log(uid, name, kg, reps=5, on=None):
    return services.log_lifts(uid, {"date": on or DAY.isoformat(), "sets": [
        {"exercise": name, "weight_kg": kg, "reps": reps}]}, "claude")


def make(uid, name=SLED, **kw):
    return ok(own_ex.create(uid, name, **kw))["exercise"]


def owned_rows(uid):
    with db.new_session() as s:
        return [(e.name, e.kind, e.records, e.retired, e.revision)
                for e in s.scalars(select(Exercise).where(Exercise.user_id == uid).order_by(Exercise.id))]


def shared_rows():
    with db.new_session() as s:
        return [(e.id, e.key, e.name, e.kind, e.category, e.retired)
                for e in s.scalars(select(Exercise).where(Exercise.user_id.is_(None)).order_by(Exercise.id))]


def revisions(uid, kind):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(fitness_store.Revision).where(
            fitness_store.Revision.user_id == uid, fitness_store.Revision.kind == kind))


# ---------------------------------------------------------------- migration 0031

def _scratch(tmp_path, name="own.db"):
    return "sqlite:///" + (tmp_path / name).as_posix()


def test_0031_adds_the_columns_checks_uniques_and_the_alias_table_and_comes_down_alone(tmp_path):
    url = _scratch(tmp_path)
    cfg = alembic_config(url)
    command.upgrade(cfg, "0030")
    engine = db.make_engine(url)
    try:
        before = {c["name"] for c in inspect(engine).get_columns("exercise")}
        command.upgrade(cfg, "0031")
        look = inspect(engine)
        added = {c["name"] for c in look.get_columns("exercise")} - before
        assert added == {"user_id", "scope", "records", "linked_id", "revision", "created_at", "updated_at"}
        checks = {c["name"] for c in look.get_check_constraints("exercise")}
        assert {"ck_exercise_owner", "ck_exercise_records", "ck_exercise_link", "ck_exercise_revision"} <= checks
        indexes = {i["name"] for i in look.get_indexes("exercise")}
        assert {"uq_exercise_shared_name", "uq_exercise_shared_key", "uq_exercise_own_name",
                "uq_exercise_own_key"} <= indexes
        assert "uq_exercise_id_scope" in {u["name"] for u in look.get_unique_constraints("exercise")}
        assert "exercise_alias" in look.get_table_names()
        assert {c["name"] for c in look.get_check_constraints("exercise_alias")} == {
            "ck_exercise_alias_scope", "ck_exercise_alias_words", "ck_exercise_alias_revision"}
        keys = {k["name"]: (k["constrained_columns"], k["referred_table"], k["referred_columns"])
                for k in look.get_foreign_keys("exercise_alias")}
        assert keys["fk_exercise_alias_exercise_id_exercise"] == (["exercise_id", "scope"], "exercise", ["id", "scope"])
        command.downgrade(cfg, "0030")
        look = inspect(engine)
        assert {c["name"] for c in look.get_columns("exercise")} == before
        assert "exercise_alias" not in look.get_table_names()
        assert {u["name"] for u in look.get_unique_constraints("exercise")} >= {"uq_exercise_name", "uq_exercise_key"}
        command.upgrade(cfg, "0031")
    finally:
        engine.dispose()


def test_0031_comes_down_only_with_no_owned_row(tmp_path):
    url = _scratch(tmp_path)
    cfg = alembic_config(url)
    command.upgrade(cfg, "0031")
    engine = db.make_engine(url)
    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO user (provider, subject, created_at, updated_at, last_seen_at) "
                           "VALUES ('test', 'user_down', '2026-12-17', '2026-12-17', '2026-12-17')"))
            uid = c.scalar(text("SELECT id FROM user WHERE subject = 'user_down'"))
            c.execute(text("INSERT INTO exercise (key, name, kind, category, retired, user_id, scope, records, revision,"
                           " created_at, updated_at) VALUES ('zorbo_sled_drive', :n, 'lift', 'not linked', 0, :u, :u,"
                           " 'reps', 1, '2026-12-17', '2026-12-17')"), {"n": SLED, "u": uid})
        with pytest.raises(Exception, match="own exercise"):
            command.downgrade(cfg, "0030")
        with engine.begin() as c:
            assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0031"
    finally:
        engine.dispose()


# ---------------------------------------------------------------- the store's own rules

def test_the_database_holds_owner_scope_and_records_together(person):
    """An own row's scope is its owner; a shared row has neither; an alias points at its owner's or a shared row."""
    row = make(person)
    with pytest.raises(IntegrityError):
        with db.session_scope() as s:
            s.execute(text("UPDATE exercise SET scope = 0 WHERE id = :i"), {"i": row["id"]})
    with pytest.raises(IntegrityError):
        with db.session_scope() as s:
            s.execute(text("UPDATE exercise SET records = 'reps' WHERE user_id IS NULL AND kind = 'lift' "
                           "AND id = (SELECT min(id) FROM exercise WHERE user_id IS NULL)"))
    with pytest.raises(IntegrityError):  # the same name twice for one person
        with db.session_scope() as s:
            s.execute(text("INSERT INTO exercise (key, name, kind, category, retired, user_id, scope, records, revision,"
                           " created_at, updated_at) VALUES ('x_2', :n, 'lift', 'not linked', 0, :u, :u, 'reps', 1,"
                           " '2026-12-17', '2026-12-17')"), {"n": SLED, "u": person})


def test_sync_leaves_owned_rows_alone(person):
    make(person)
    make(person, MACHINE, linked_to="Back Squat")
    own_ex.hide(person, SLED)  # nothing logged: deleted
    make(person, SLED)
    before, shared = owned_rows(person), shared_rows()
    with db.session_scope() as s:
        exercises.sync(s)
        exercises.sync(s)
    assert owned_rows(person) == before
    assert shared_rows() == shared
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id.is_(None))) == len(
            exercises.MOVEMENTS) + sum(1 for r in shared if r[5])


# ---------------------------------------------------------------- create, the cap and the clash rule

def test_create_makes_an_own_lift_and_keeps_its_revision(person):
    made = make(person, records="time")
    assert made == {"id": made["id"], "name": SLED, "kind": "lift", "records": "time", "linked_to": None,
                    "hidden": False, "revision": 1}
    cardio = ok(own_ex.create(person, "Zorbo Rowing Sprint", kind="cardio"))
    assert "no calorie estimate" in cardio["summary"]
    assert owned_rows(person) == [(SLED, "lift", "time", False, 1), ("Zorbo Rowing Sprint", "cardio", None, False, 1)]


@pytest.mark.parametrize("name", ["Back Squat", "back squat", "Squats", "Bench", "squat", "Barbell Back Squat"])
def test_a_name_spotters_list_takes_is_refused_and_the_shared_one_named(person, name):
    out = own_ex.create(person, name)
    assert out["error"] == "name_taken", out
    assert owned_rows(person) == []


def test_a_name_of_the_persons_own_or_their_alias_is_refused(person):
    make(person)
    assert own_ex.create(person, SLED.upper())["error"] == "name_taken"
    ok(own_ex.alias(person, "my zorbo", SLED))
    assert own_ex.create(person, "My Zorbo")["error"] == "name_taken"
    ok(lift_log(person, SLED, 60))
    assert ok(own_ex.hide(person, SLED))["exercise"]["hidden"] is True  # logged: hidden, not deleted
    assert own_ex.create(person, SLED, records="time")["error"] == "name_taken"  # hidden, other records
    assert ok(own_ex.create(person, SLED))["brought_back"] is True  # hidden, the same records: brought back


def test_the_cap_is_200_hidden_ones_counted(person):
    with db.session_scope() as s:
        now = db.utcnow()
        for n in range(499):
            name = f"Zorbo Drill {n:03d}"
            s.add(Exercise(key=exercises.key_of(name), name=name, kind="lift", category="not linked", retired=n == 0,
                           user_id=person, scope=person, records="reps", revision=1, created_at=now, updated_at=now))
    make(person)
    out = own_ex.create(person, "Zorbo Drill Last")
    assert out["error"] == "too_many_exercises", out
    assert len(owned_rows(person)) == 500


@pytest.mark.old_side
def test_off_the_folded_surface_every_write_is_refused_and_nothing_is_stored(make_user):
    uid = make_user(time_zone="UTC").id
    assert not import_store.folded()
    for out in (own_ex.create(uid, SLED), own_ex.rename(uid, 1, "x"), own_ex.link(uid, 1, None),
                own_ex.hide(uid, 1), own_ex.merge_into(uid, 1, "Back Squat"), own_ex.alias(uid, "x", "Back Squat")):
        assert out["error"] == "not_allowed", out
    assert owned_rows(uid) == []
    assert own_ex.mergeable(uid) == {"exercises": []}


# ---------------------------------------------------------------- the resolver

def test_the_resolver_takes_the_persons_alias_then_their_own_name_then_the_shared_list(person):
    make(person)
    ok(own_ex.alias(person, "zsd", SLED))
    ok(own_ex.alias(person, "my squat", "Back Squat"))
    with db.new_session() as s:
        names = [e.name for e in common.exercises(s, "lift", person)]
    assert rules.find_exercise("zsd", names)[0] == SLED
    assert rules.find_exercise("zorbo sled drive", names)[0] == SLED
    assert rules.find_exercise("my squat", names)[0] == "Back Squat"
    assert rules.find_exercise("Back Squat", names)[0] == "Back Squat"
    assert ok(lift_log(person, "zsd", 60))["summary"].startswith(SLED)
    said = ok(lift_log(person, "my squat", 100))["summary"]
    assert said.startswith("Added Back Squat "), said


def test_fuzzy_matching_never_picks_an_own_exercise(person):
    make(person)
    out = lift_log(person, "Zorbo Sled Driv", 60)
    assert out["error"] == "unknown_exercise", out
    assert SLED not in json.dumps(out)
    with db.new_session() as s:
        names = [e.name for e in common.exercises(s, "lift", person)]
    assert rules.match_exercise("Zorbo Sled Driv", names)[0] is None
    assert SLED not in rules.match_exercise("Zorbo Sled Driv", names)[1]


def test_a_hidden_own_exercise_is_no_longer_matched_and_its_entries_stay(person):
    make(person)
    ok(lift_log(person, SLED, 60))
    out = ok(own_ex.hide(person, SLED))
    assert out["exercise"]["hidden"] is True
    assert lift_log(person, SLED, 60)["error"] == "unknown_exercise"
    day = services.get_log(person, DAY.isoformat(), 1)["days"][0]
    assert SLED in json.dumps(day)


def test_family_helpers_never_raise_on_an_own_name(person):
    from app.services import fields
    make(person, MACHINE, linked_to="Back Squat")
    with db.new_session() as s:
        common.own(s, person)
    assert fields._family_of(MACHINE) is None
    assert fields._family({"exercise": MACHINE}) is None
    assert fields._family_of("Not A Lift At All") is None
    assert fields._primary({"exercise": MACHINE}) == fields._primary({"exercise": "Back Squat"})


# ---------------------------------------------------------------- a personal lift's bests are its own

@pytest.mark.parametrize("linked", [None, "Back Squat"])
def test_a_machine_squats_best_never_appears_under_back_squat(person, linked):
    make(person, MACHINE, linked_to=linked)
    ok(lift_log(person, "Back Squat", 100))
    ok(lift_log(person, MACHINE, 250))
    squat = ok(services.get_progress(person, "Back Squat"))
    machine = ok(services.get_progress(person, MACHINE))
    assert "250" not in json.dumps(squat), squat
    assert "250" in json.dumps(machine)
    assert "100" not in json.dumps(machine["lifts"] if "lifts" in machine else machine)
    data = ok(services.get_data(person, {"area": "lift_sets", "filters": {"family": "Back Squat"},
                                         "fields": ["date", "exercise", "weight_kg"]}))
    assert MACHINE not in json.dumps(data) and "250" not in json.dumps(data)
    mine = ok(services.get_data(person, {"area": "lift_sets", "filters": {"exercise": MACHINE},
                                         "fields": ["date", "exercise", "weight_kg"]}))
    assert "250" in json.dumps(mine)
    every = {x["exercise"]: x for x in ok(services.get_progress(person))["lifts"]}
    assert every["Back Squat"]["best_estimated_max_kg"] == 116.7  # 100 kg x 5, Epley
    assert every[MACHINE]["best_estimated_max_kg"] == 291.7  # 250 kg x 5, its own line
    assert "291.7" not in json.dumps(ok(services.get_progress(person, "Back Squat")))


# ---------------------------------------------------------------- the writes take an own exercise

def test_cardio_goals_routines_and_notes_take_an_own_exercise(person):
    make(person)
    ok(own_ex.create(person, "Zorbo Rowing Sprint", kind="cardio"))
    out = ok(services.log_cardio(person, {"exercise": "Zorbo Rowing Sprint", "minutes": 20}, "claude"))
    assert out["estimate"] is None and out["note"] == "No calorie estimate: an estimate needs an activity on Spotter's list."
    ok(services.log_bodyweight(person, dict(kg=80, date=DAY.isoformat(), mode="reading"), "claude"))
    again = ok(services.log_cardio(person, {"exercise": "Zorbo Rowing Sprint", "minutes": 25}, "claude"))
    assert again["estimate"] is None and again["entry"]["estimated_kcal"] is None
    ok(lift_log(person, SLED, 60))
    goal = services.set_goal(person, {"kind": "lift", "exercise": SLED, "target_value": 80,
                                      "target_date": "2027-03-31"}, "claude")
    assert "error" not in goal, goal
    ok(services.save_routine(person, {"name": "Day Z", "lifts": [{"exercise": SLED, "sets": 3, "reps": 5}]}, "claude"))
    routines = ok(services.get_routines(person))
    assert routines["routines"][0]["lifts"][0]["exercise"] == SLED
    choose(person, True, True)
    note = ok(memory.save(person, {"text": "Sled hurts the knee", "kind": "fact", "subject": "training",
                                   "exercise": SLED}, "claude"))
    assert note["note"]["exercise"] == SLED and note["note"]["family"] is None
    with db.new_session() as s:
        stored = s.scalar(select(MemoryNote.exercise).where(MemoryNote.user_id == person))
    assert stored == own_ex.note_key(made_id(person, SLED))
    found = memory.read(person, {"area": "context", "filters": {"exercise": SLED}})
    assert [n["text"] for n in found["relevant"]] == ["Sled hurts the knee"]


def made_id(uid, name):
    with db.new_session() as s:
        return s.scalar(select(Exercise.id).where(Exercise.user_id == uid, Exercise.name == name))


def test_an_edit_and_the_bound_import_take_an_own_exercise(person):
    make(person)
    logged = ok(lift_log(person, "Back Squat", 100))
    sid, revision = logged["id"], logged.get("revision")
    changes = {"sets": [{"exercise": SLED, "weight_kg": 70, "reps": 5}]}
    if revision is not None:
        changes["revision"] = revision
    edited = services.edit_entry(person, "lift_session", sid, changes, "claude")
    assert "error" not in edited, edited
    preview = services.import_entries(person, {"rows": [{"kind": "lift_session", "date": "2026-12-01", "sets": [
        {"exercise": SLED, "weight": 65, "reps": 5}]}], "dry_run": True, "weight_unit": "kg"}, "claude")
    assert "error" not in preview, preview
    assert not preview.get("failed"), preview


# ---------------------------------------------------------------- rename, link and merge

def test_rename_follows_into_the_routines_and_keeps_a_version(person):
    make(person)
    ok(services.save_routine(person, {"name": "Day Z", "lifts": [{"exercise": SLED, "sets": 3, "reps": 5}]}, "claude"))
    out = ok(own_ex.rename(person, SLED, "Zorbo Sled Push"))
    assert out["exercise"]["revision"] == 2
    assert ok(services.get_routines(person))["routines"][0]["lifts"][0]["exercise"] == "Zorbo Sled Push"
    assert revisions(person, own_ex.REVISION_KIND) == 1
    assert own_ex.rename(person, "Zorbo Sled Push", "Front Squat")["error"] == "name_taken"


def test_link_is_for_coverage_only_and_takes_a_shared_one_of_the_same_kind(person):
    make(person, MACHINE)
    out = ok(own_ex.link(person, MACHINE, "Back Squat"))
    assert out["exercise"]["linked_to"] == "Back Squat"
    assert own_ex.link(person, MACHINE, "Outdoor Run")["error"] == "unknown_exercise"
    listed = ok(services.list_exercises(person, search="Pendulum"))
    item = next(e for e in listed["exercises"] if e["name"] == MACHINE)
    assert item["own"] is True and item["linked_to"] == "Back Squat"
    assert ok(own_ex.link(person, MACHINE, None))["exercise"]["linked_to"] is None


def test_merge_on_yes_repoints_everything_as_one_revisioned_change(person):
    make(person)
    ok(lift_log(person, "Back Squat", 100, on="2026-12-15"))
    ok(lift_log(person, SLED, 60, on="2026-12-15"))
    ok(lift_log(person, SLED, 62, on="2026-12-16"))
    ok(services.set_goal(person, {"kind": "lift", "exercise": SLED, "target_value": 80, "target_date": "2027-03-31"},
                         "claude"))
    ok(services.save_routine(person, {"name": "Day Z", "lifts": [{"exercise": SLED, "sets": 3, "reps": 5}]}, "claude"))
    choose(person, True, True)
    ok(memory.save(person, {"text": "Sled is heavy", "kind": "fact", "subject": "training", "exercise": SLED},
                   "claude"))
    ok(own_ex.alias(person, "zsd", SLED))
    sid = made_id(person, SLED)
    before = {k: revisions(person, k) for k in ("lift_session", "goal", "routine")}
    out = ok(own_ex.merge_into(person, SLED, "Back Squat"))
    assert out["into"] == "Back Squat"
    assert {k: len(v) for k, v in out["moved"].items()} == {"sets": 2, "cardio": 0, "goals": 1, "routines": 1,
                                                            "notes": 1, "names": 1}
    after = {k: revisions(person, k) for k in ("lift_session", "goal", "routine")}
    assert after == {"lift_session": before["lift_session"] + 2, "goal": before["goal"] + 1,
                     "routine": before["routine"] + 1}
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(fitness_store.ActivitySet).where(
            fitness_store.ActivitySet.exercise_id == sid)) == 0
        kept = s.scalar(select(fitness_store.Revision.before).where(
            fitness_store.Revision.kind == own_ex.REVISION_KIND, fitness_store.Revision.entry_id == sid))
        note = s.scalar(select(MemoryNote).where(MemoryNote.user_id == person))
        assert note.exercise == exercises.BY_NAME["Back Squat"].key
        aliases = dict(s.execute(select(ExerciseAlias.words_key, ExerciseAlias.exercise_id).where(
            ExerciseAlias.user_id == person)).all())
    assert json.loads(kept)["merged_into"] == exercises_id("Back Squat")
    assert set(aliases.values()) == {exercises_id("Back Squat")} and rules.name_key(SLED) in aliases
    assert owned_rows(person)[0][3] is True  # hidden
    assert ok(services.get_progress(person, "Back Squat"))["lift"]["sessions"] == 2
    assert ok(lift_log(person, SLED, 61))["summary"].startswith("Back Squat")  # the old name is theirs for it now


def exercises_id(name):
    with db.new_session() as s:
        return s.scalar(select(Exercise.id).where(Exercise.user_id.is_(None), Exercise.name == name))


def test_a_merge_that_fails_part_way_moves_nothing(person, monkeypatch):
    make(person)
    ok(lift_log(person, SLED, 60))
    ok(services.save_routine(person, {"name": "Day Z", "lifts": [{"exercise": SLED, "sets": 3, "reps": 5}]}, "claude"))
    sid = made_id(person, SLED)
    monkeypatch.setattr(own_ex, "_rename_in_routines", lambda *a: (_ for _ in ()).throw(RuntimeError("stop")))
    with pytest.raises(RuntimeError):
        own_ex.merge_into(person, SLED, "Back Squat")
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(fitness_store.ActivitySet).where(
            fitness_store.ActivitySet.exercise_id == sid)) == 1
    assert owned_rows(person)[0][3] is False
    assert revisions(person, "lift_session") == 0


def test_merge_refuses_an_exercise_that_records_other_things(person):
    make(person, records="time")
    out = own_ex.merge_into(person, SLED, "Back Squat")
    assert out["error"] == "invalid_field"


def test_mergeable_names_an_own_exercise_whose_name_the_list_now_takes(person):
    made = make(person)
    ok(lift_log(person, SLED, 60, on="2026-12-15"))
    assert own_ex.mergeable(person) == {"exercises": []}
    with db.session_scope() as s:  # a later deploy adds the very name to Spotter's list
        s.add(Exercise(key="zorbo_sled_drive", name=SLED, kind="lift", category="other", retired=False))
    shared = exercises_id(SLED)
    assert own_ex.mergeable(person) == {"exercises": [{"name": SLED, "id": made["id"], "shared": SLED}]}
    said = ok(lift_log(person, SLED, 61))["summary"]  # the person's own still wins until they say yes
    assert said.startswith(SLED), said
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(fitness_store.ActivitySet).where(
            fitness_store.ActivitySet.exercise_id == shared)) == 0
    out = ok(own_ex.merge_into(person, made["id"], SLED))
    assert out["into"] == SLED and len(out["moved"]["sets"]) == 2
    assert own_ex.mergeable(person) == {"exercises": []}


# ---------------------------------------------------------------- reads

def test_list_exercises_gives_shared_and_own_with_the_own_marked_and_the_aliases(person):
    shared = ok(services.list_exercises(person, kind="lift"))
    make(person)
    ok(own_ex.alias(person, "zsd", SLED))
    ok(own_ex.alias(person, "my squat", "Back Squat"))
    listed = ok(services.list_exercises(person, kind="lift"))
    assert listed["count"] == shared["count"] + 1
    item = next(e for e in listed["exercises"] if e["name"] == SLED)
    assert item["own"] is True and item["aliases"] == ["zsd"] and item["records"] == "reps"
    squat = next(e for e in listed["exercises"] if e["name"] == "Back Squat")
    assert squat["aliases"] == ["my squat"] and "own" not in squat
    found = ok(services.list_exercises(person, search="zsd"))
    assert [e["name"] for e in found["exercises"]][:1] == [SLED]
    bare = ok(services.list_exercises(person))
    assert SLED in [e["name"] for e in bare["exercises"]]
    own_ex.hide(person, SLED)
    assert SLED not in [e["name"] for e in ok(services.list_exercises(person, kind="lift"))["exercises"]]


def test_the_shared_list_and_the_resource_hold_no_own_exercise(person):
    make(person)
    assert SLED not in json.dumps(account.all_exercises(retired=True))


# ---------------------------------------------------------------- erasure, purge and the export

def test_purge_erases_the_persons_exercises_and_names_after_their_sets(person, make_user):
    other = make_user(time_zone="UTC").id
    make(person)
    make(other)
    ok(own_ex.alias(person, "zsd", SLED))
    ok(lift_log(person, SLED, 60))
    shared = shared_rows()
    out = ok(account.purge(person))
    assert out["rows"]["exercise"] == 1 and out["rows"]["exercise_alias"] == 1
    assert owned_rows(person) == [] and len(owned_rows(other)) == 1
    assert shared_rows() == shared


def test_the_account_delete_takes_the_persons_exercises_with_it(person, make_user):
    other = make_user(time_zone="UTC").id
    make(person)
    make(other)
    ok(own_ex.alias(person, "zsd", SLED))
    ok(lift_log(person, SLED, 60))
    shared = shared_rows()
    assert ok(account.delete_account(person))["deleted"] is True
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == person)) == 0
        assert s.scalar(select(func.count()).select_from(ExerciseAlias).where(ExerciseAlias.user_id == person)) == 0
    assert len(owned_rows(other)) == 1 and shared_rows() == shared


def _file(files, name):
    return list(csv.reader(io.StringIO(files[name].lstrip("\ufeff"))))


def test_the_export_gains_own_exercises_csv(person):
    make(person, MACHINE, linked_to="Back Squat")
    ok(own_ex.alias(person, "zsd", MACHINE))
    ok(lift_log(person, MACHINE, 250))
    files = ok(export.export_data(person))["files"]
    rows = _file(files, "own_exercises.csv")
    assert rows[0] == list(export.OWN_COLUMNS)
    assert rows[1][:7] == ["exercise", MACHINE, "lift", "reps", "Back Squat", "false", ""]
    assert rows[2][:7] == ["alias", "zsd", "", "", "", "", MACHINE]
    assert MACHINE in files["lift_sets.csv"]
    assert "own_exercises.csv" in files["README.txt"]


def test_the_legacy_export_and_one_off_the_folded_surface_have_no_such_file(person, make_user):
    make(person)
    assert "own_exercises.csv" not in ok(export.export_data(person, legacy=True))["files"]


# ---------------------------------------------------------------- off the folded surface: as before

OLD_ITEM = {"name", "kind", "category", "met", "compendium_code", "equipment", "weight", "records"}


def _as_before(uid):
    """Off the folded surface: the list is Spotter's alone, each item as before, the matcher sees no one's own."""
    with db.new_session() as s:
        for kind in (None, "lift", "cardio"):
            assert [e.id for e in common.exercises(s, kind, uid)] == [e.id for e in common.exercises(s, kind)]
        assert common.own(s, uid) is rules.NO_ONE
    for args in ({}, {"kind": "lift"}, {"search": "squat"}, {"category": "squat"}):
        listed = ok(services.list_exercises(uid, **args))
        assert all(set(e) == OLD_ITEM for e in listed["exercises"]), args
    assert rules.OWN.get() is rules.NO_ONE
    files = ok(export.export_data(uid))["files"]
    assert "own_exercises.csv" not in files and "own_exercises.csv" not in files["README.txt"]


@pytest.mark.old_side
def test_with_the_rebuild_off_everything_is_as_before(make_user):
    uid = make_user(time_zone="UTC").id
    ok(lift_log(uid, "Back Squat", 100))
    _as_before(uid)
    assert own_ex.create(uid, SLED)["error"] == "not_allowed"
    out = ok(account.purge(uid))
    assert "exercise" not in out["rows"] and "exercise_alias" not in out["rows"]


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_with_some_stores_switched_everything_is_as_before(mixed):
    _, _, uid = mixed
    assert not import_store.folded()
    ok(lift_log(uid, "Back Squat", 100))
    _as_before(uid)
    assert own_ex.create(uid, SLED)["error"] == "not_allowed"
    out = ok(account.purge(uid))
    assert "exercise" not in out["rows"] and "exercise_alias" not in out["rows"]
