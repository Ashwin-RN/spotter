"""Own data only, through the services: A gets "not found" for B's ids, and B's rows do not change.

Users A and B. B logs one entry of every kind and a goal. For each (kind, operation) pair below, A
calls with B's id. The result must be not_found, the very same dict A gets for an id that does not
exist, and every column of B's row (and of a session's sets) must be as it was.

The guard test keeps the table honest: every table with a user_id is one a kind of CASES is kept in, on the EXEMPT
list, or one of before the move, so a new table without isolation coverage fails here.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, services, users, weight_store
from app.models import Base, user_tables
from app.services import taken, tracked
from app.services.context_activity import record_climb
from app.thing_store import Amount, Tally, Thing, ThingName, link
from tests.live import (
    ENTRIES, Bodyweight, CardioEntry, Climb, FoodEntry, Goal, LiftSession, LiftSet, Measurement, Program, Routine,
    SavedFood, brought_in,
)

MISSING = 10 ** 9

# kind -> (model, the operations A tries with B's id).
# read/edit/delete/restore go through get_entry, edit_entry, delete_entry and restore_entry. A goal
# is read with get_entry and changed only through set_goal: edit moves its target, delete marks it
# dropped, restore reopens it.
CASES = {
    "lift_session": (LiftSession, ("read", "edit", "delete", "restore")),
    "bodyweight": (Bodyweight, ("read", "edit", "delete", "restore")),
    "measurement": (Measurement, ("read", "edit", "delete", "restore")),
    "goal": (Goal, ("read", "edit", "delete", "restore")),
    "food_entry": (FoodEntry, ("read", "edit", "delete", "restore")),
    "cardio_entry": (CardioEntry, ("read", "edit", "delete", "restore")),
    "climb": (Climb, ("read", "edit", "delete", "restore")),
    # A saved food is changed only through save_food, by name: A's save_food never reaches B's (tested below).
    "saved_food": (SavedFood, ("read", "delete", "restore")),
    # A routine likewise, through save_routine by name: tests/test_routines.py holds that A's never reaches B's.
    "routine": (Routine, ("read", "delete", "restore")),
    # The program likewise, through save_program, one a person (routines-and-programs.md): tests/test_programs.py
    # holds that A's save never reaches B's.
    "program": (Program, ("read", "delete", "restore")),
    # What a person takes or tracks, and a time they took it, with the names and the amounts of each (0044).
    "thing": (Thing, ("read", "edit", "delete", "restore")),
    "taken": (Tally, ("read", "edit", "delete", "restore")),
}

# Tables with a user_id that CASES does not drive, or that other tests hold more deeply than it does (the kinds' own
# tables: a weigh-in's every id state, over MCP and on the pages). Each reason names the tests that hold A away from
# B's rows. (The user table is the account itself: it has no user_id, so it never appears in
# user_tables().)
EXEMPT = {
    # Stage 9 (0029 to 0032), reached only on the folded surface.
    "exercise": "A person's own exercise (0031): tests/test_rebirth_own_isolation.py holds A away from B's on every "
                "MCP function, service, page, write, the export and the import page; its REACH names the tests.",
    "exercise_alias": "A person's own name for an exercise (0031): tests/test_rebirth_own_isolation.py, as REACH "
                      "names.",
    "import_batch": "An import's record, reached by its token or the page's batch id with the person's id: "
                    "tests/test_rebirth_import_batch.py test_another_account_cannot_use_a_token, "
                    "tests/test_rebirth_import_page.py test_another_persons_batch_is_not_found and "
                    "tests/test_rebirth_import_p5.py test_another_accounts_import_answers_the_same_404_as_a_missing_one.",
    "import_item": "What an import wrote, reached only through its own batch: the three tests named for import_batch.",
    "import_stage": "A file's staged rows, reached only through their batch's token: "
                    "test_another_account_cannot_use_a_token.",
    "import_choice": "A held day's choice, made and read only through the person's own staged batch: "
                     "test_another_persons_batch_is_not_found.",
    "import_undo": "A batch undo's record, read only through the person's own batch: "
                   "test_another_accounts_import_answers_the_same_404_as_a_missing_one.",
    "import_mapping": "A saved mapping, read and written by the person's id alone (import_file.py): no function takes "
                      "its id.",
    "import_shape_seen": "An account's count of a file shape: no function takes its id, and the owner's page reads "
                         "only shapes from 3 accounts: tests/test_rebirth_import_p5.py "
                         "test_below_3_accounts_a_shape_is_a_hash_and_counts_only.",
    "import_run": "An import being written, reached only through the person's own batch: "
                  "tests/test_import_parts_page.py test_another_persons_run_batch_is_not_found.",
    "import_rows": "A send's rows until its yes, reached only through the person's own batch, as import_stage.",
    "import_part": "A part of an import, reached only through its run and batch: "
                   "test_another_persons_run_batch_is_not_found.",
    "import_run_exercise": "The exercises an import being written names, read by the person's id alone: no function "
                           "takes its key.",
    # The three of 0036, kept once every store has switched.
    "day_fact": "What a person said of a day, reached by id under kind day: tests/test_day_facts.py "
                "test_one_person_never_reaches_anothers_day and tests/test_day_page.py "
                "test_an_old_form_and_another_persons_entry_delete_nothing.",
    "target_change": "What a person's targets were, read by the person's id alone: no function takes a row's id. "
                     "tests/test_targets_held.py test_one_person_never_reads_or_erases_anothers_targets.",
    "person_want": "What a person wants of Spotter, read by the person's id alone: no function takes its id. "
                   "tests/test_wants.py test_nobody_reads_the_answers_of_another.",
    "person_order": "The order a person gives their goals and notes, read by the person's id alone, in the export: no "
                    "function takes its id. tests/test_isolation_live.py test_a_person_never_meets_what_is_anothers.",
    # Two of 0044: no function takes an id of one, and the database refuses a link to another person's row. CASES holds them with the
    # thing or the entry they are of.
    "thing_name": "A name of a thing, found by the person's id alone: tests/test_things_schema.py "
                  "test_a_name_is_one_thing_s_for_a_person_and_a_sort.",
    "amount": "How much of a thing an entry holds, reached only through the person's own entry or thing: "
              "tests/test_amounts.py test_one_person_s_amounts_are_never_read_or_written_for_another.",
    "person_look": "A person's open look, read by the person's id alone: no function takes its id. "
                   "tests/test_look_schema.py test_a_person_has_1_row_and_nobody_has_one_with_no_account.",
    "question_asked": "What Spotter asked a person, read by the person's id alone, in the export: no function takes its "
                      "id. tests/test_day_facts.py test_a_question_asked_of_one_person_is_in_no_other_ones_export.",
    "question_choice": "Whether Spotter may suggest a person a question, read and written by the person's id alone: no "
                       "function takes its id. tests/test_questions_switch.py "
                       "test_one_person_s_switch_is_no_other_one_s.",
    "call_log": "Written by the MCP wrapper, never read back by id, and holds no content.",
    "write_key": "A write's own key (idempotency.md): no function reads it by id. services.common reads and deletes "
                 "it by the person's id and the key together, and tests/test_idempotency.py holds that one person's "
                 "key never reaches another person's row.",
    "feedback": "A note sent to Spotter's maker (feedback.md): no function takes a note's id but the owner's delete. "
                "send_feedback reads and writes by the person's id, and tests/test_feedback.py holds that one person "
                "never reads another's note.",
    "consent_event": "Written by the consent service, read only by its own account's state, never by an entry's "
                     "id (consent-and-policy.md).",
    # The tables of 0024 to 0026. Each is reached only with its store switched on, under the kind it stands in for.
    # Every id state of each, over MCP and on the pages: tests/test_isolation_live.py.
    "measurement_event": "A measurement in the switched store, reached by id under kind measurement: "
                         "tests/test_rebirth_measures.py test_another_account_cannot_reach_an_event and "
                         "tests/test_rebirth_measure_surfaces.py "
                         "test_another_account_s_event_is_not_found_on_the_edit_and_delete_pages.",
    "measurement_revision": "A measurement's earlier values: no function takes one. The undo reaches one only "
                            "through the person's own event: tests/test_rebirth_reach.py "
                            "test_another_account_cannot_undo_an_edit_of_any_switched_kind.",
    "activity_session": "A lift session in the switched store, reached by id under kind lift_session: "
                        "tests/test_rebirth_activities.py test_another_account_cannot_reach_an_activity and "
                        "tests/test_rebirth_activity_readers.py test_a_second_account_sees_nothing_of_the_first.",
    "activity_set": "A set, reached only through its session, and by a session reference with the person's id: "
                    "test_another_account_cannot_reach_an_activity.",
    "activity_cardio": "A cardio entry in the switched store, reached by id under kind cardio_entry: "
                       "test_another_account_cannot_reach_an_activity and "
                       "test_a_second_account_sees_nothing_of_the_first.",
    "activity_climb": "A climb in the switched store, reached by id under kind climb: "
                      "test_another_account_cannot_reach_an_activity and tests/test_rebirth_activity_surfaces.py "
                      "test_another_accounts_climb_is_not_found.",
    "fitness_revision": "An activity's or a food's earlier values: no function takes one. The undo reaches one only "
                        "through the person's own entry: tests/test_rebirth_reach.py "
                        "test_another_account_cannot_undo_an_edit_of_any_switched_kind.",
    "food_saved": "A saved food in the switched store, reached by id under kind saved_food: "
                  "tests/test_rebirth_food.py test_another_account_cannot_reach_a_food.",
    "food_log": "A food entry in the switched store, reached by id under kind food_entry: "
                "tests/test_rebirth_food.py test_another_account_cannot_reach_a_food and "
                "test_a_second_account_sees_nothing_of_the_first.",
    # The tables of 0027 (plans), reached only with plans switched on, under the kind each stands in for.
    "plan_goal": "A goal in the switched store, reached by id under kind goal (set_goal's goal_id, get_entry, an "
                 "undo, the Goals page's buttons): tests/test_rebirth_plans.py "
                 "test_another_accounts_plans_are_not_found and tests/test_rebirth_plan_surfaces.py "
                 "test_the_goal_buttons_send_the_goals_revision.",
    "plan_routine": "A routine in the switched store, reached by id under kind routine: "
                    "test_another_accounts_plans_are_not_found and tests/test_rebirth_plan_surfaces.py "
                    "test_a_routines_or_the_programs_delete_and_undo_send_its_revision.",
    "plan_program": "The program in the switched store, reached by id under kind program: "
                    "test_another_accounts_plans_are_not_found and "
                    "test_a_routines_or_the_programs_delete_and_undo_send_its_revision.",
    "plan_change": "A goal's or the program's dated change: no function takes one. Only the export reads them, by "
                   "the person's id: tests/test_rebirth_plan_surfaces.py "
                   "test_the_export_carries_the_plans_under_their_headers.",
    # The tables of 0028 (private notes), reached only with notes switched on, under kind context.
    "memory_note": "A note in the switched store, reached by id under kind context (edit_entry, delete_entry, "
                   "restore_entry, get_data's cursor, the notes page and its delete page): tests/test_rebirth_memory.py "
                   "test_22_another_accounts_note_and_cursor_answer_as_a_missing_one and "
                   "tests/test_rebirth_memory_surfaces.py "
                   "test_a_note_form_with_no_revision_writes_nothing_and_another_persons_note_is_not_found.",
    "memory_revision": "A note's earlier version: no function takes one by id. Undo and the export read them by the "
                       "person's id. Two people's are held apart in tests/test_rebirth_memory_surfaces.py "
                       "test_the_purge_takes_every_note_version_choice_and_pilot_row_and_leaves_another_account.",
    "memory_choice": "The person's two choices, one row keyed by the person's own id: no caller names another. "
                     "Two people's are held apart in tests/test_rebirth_memory_surfaces.py "
                     "test_the_purge_takes_every_note_version_choice_and_pilot_row_and_leaves_another_account.",
    # tests/test_isolation_live.py sends A's every call and page with B's ids, tokens and keys, on every store the site
    # uses: its test_a_person_never_meets_what_is_anothers holds the four below.
    "weight_reading": "A weigh-in, reached by id under kind bodyweight by every function and page that takes one.",
    "weight_revision": "A weigh-in's earlier values: no function takes a revision. The undo reaches one only through "
                       "the person's own reading, the export by the person's id.",
    "weight_proposal": "A held weigh-in, reached only by its token together with the person's id and channel.",
    "fitness_receipt": "A write's own key, read by the person's id and the key together.",
}

# Tables with no user_id of their own, owned through a parent that has one.
OWNED_THROUGH = {}  # every table of a person's has a user_id of its own; one that has none is named here with its parent


def snapshot(model, row_id) -> dict:
    """Every column of the row, read fresh from the database; for a session, its sets too, and for a thing or a time it was taken,
    its amounts and its names."""
    with db.new_session() as s:
        row = s.get(model, row_id)
        out = {c.name: getattr(row, c.key) for c in model.__table__.columns}
        if model is LiftSession:
            out["sets"] = [{c.name: getattr(x, c.key) for c in LiftSet.__table__.columns}
                           for x in s.scalars(select(LiftSet).where(LiftSet.session_id == row_id).order_by(LiftSet.id))]
        for part, of in ((Amount, getattr(Amount, link(model)) if model in (Thing, Tally) else None),
                         (ThingName, ThingName.thing_id if model is Thing else None)):
            if of is not None:
                out[part.__tablename__] = [{c.name: getattr(x, c.key) for c in part.__table__.columns}
                                           for x in s.scalars(select(part).where(of == row_id).order_by(part.id))]
        return out


@pytest.fixture
def world(make_user):
    """A and B, and one of everything for B. Returns (A, B, {kind: B's id})."""
    a, b = make_user(subject="user_A"), make_user(subject="user_B")
    today = users.today_for(b)
    ids = {}
    ids["lift_session"] = services.log_lifts(b.id, {"notes": "B only", "sets": [
        {"exercise": "Deadlift", "weight_kg": 140, "reps": 5},
        {"exercise": "Deadlift", "weight_kg": 140, "reps": 5}]}, "claude")["id"]
    ids["bodyweight"] = services.log_bodyweight(b.id, {"kg": 90}, "web")["id"]
    ids["measurement"] = services.log_measurement(b.id, {"kind": "waist", "value": 90}, "web")["id"]
    ids["goal"] = services.set_goal(b.id, {"kind": "lift", "exercise": "Deadlift", "target_value": 200,
                                           "target_date": (today + timedelta(days=60)).isoformat()}, "claude")["id"]
    ids["saved_food"] = services.save_food(b.id, {"name": "B's roti", "serving_label": "1 roti",
                                                  "kcal_per_serving": 120}, "web")["id"]
    ids["food_entry"] = services.log_food(b.id, {"entries": [
        {"saved_food_id": ids["saved_food"], "servings": 2}]}, "claude")["ids"][0]
    ids["cardio_entry"] = services.log_cardio(b.id, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5},
                                              "web")["id"]
    ids["routine"] = services.save_routine(b.id, {"name": "B's push day", "lifts": [
        {"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 60}]}, "web")["id"]
    ids["program"] = services.save_program(b.id, {"name": "B's plan", "blocks": [{"weeks": 4, "days": [
        {"weekday": "monday", "routine": "B's push day"}]}]}, "web")["id"]
    ids["climb"] = record_climb(b.id, on=today, scale="V", grade="V4", attempts=3, completed=True, key="b-climb-01",
                                approved=True)["id"]
    ids["taken"] = taken.log(b.id, {"name": "B's pill", "count": 1, "holds": [
        {"name": "Zorbium", "amount": 100, "unit": "mg", "from": "label"}]}, "claude")["id"]
    ids["thing"] = tracked.start(b.id, {"name": "Quellium", "unit": "mg"}, "claude")["id"]
    return a, b, ids


def attempt(op, kind, user_id, row_id):
    if kind == "goal":
        data = {"read": None, "edit": {"target_value": 150}, "delete": {"status": "dropped"},
                "restore": {"status": "open"}}[op]
        if data is None:
            return services.get_entry(user_id, "goal", row_id)
        return services.set_goal(user_id, {"goal_id": row_id, **data}, "claude")
    if op == "edit":
        return services.edit_entry(user_id, kind, row_id, EDITS[kind], "claude")
    call = {"read": services.get_entry, "delete": services.delete_entry, "restore": services.restore_entry}[op]
    return call(user_id, kind, row_id)


# One change per kind, each one a log would accept, so only ownership can refuse it.
EDITS = {
    "lift_session": {"notes": "A was here", "sets": [{"exercise": "Deadlift", "weight_kg": 10, "reps": 1}]},
    "bodyweight": {"kg": 60, "date": "2026-01-01"},
    "measurement": {"value": 70},
    "food_entry": {"kcal": 10, "description": "A was here", "meal": "snack"},
    "cardio_entry": {"exercise": "Hiking", "minutes": 5, "distance_km": 1, "machine_kcal": 1},
    "climb": {"attempts": 9},
    "thing": {"name": "A was here", "follow": False},
    "taken": {"notes": "A was here", "holds": [{"name": "Zorbium", "amount": 5, "unit": "mg", "from": "said"}]},
}


def prepare(op, kind, b, row_id):
    """For a restore to mean anything, B's row must be in its deleted (or closed) state first."""
    if op != "restore":
        return
    if kind == "goal":
        assert services.set_goal(b.id, {"goal_id": row_id, "status": "dropped"}, "web")["goal"]["status"] == "dropped"
    else:
        assert services.delete_entry(b.id, kind, row_id)["deleted"] is True


PAIRS = [(kind, op) for kind, (_, ops) in CASES.items() for op in ops]


@pytest.mark.parametrize("kind,op", PAIRS, ids=[f"{k}-{o}" for k, o in PAIRS])
def test_a_gets_not_found_for_bs_id_and_bs_row_is_unchanged(world, kind, op):
    a, b, ids = world
    model = CASES[kind][0]
    prepare(op, kind, b, ids[kind])
    before = snapshot(model, ids[kind])

    result = attempt(op, kind, a.id, ids[kind])
    missing = attempt(op, kind, a.id, MISSING)
    assert result["error"] == "not_found", result
    assert result == missing  # word for word: nothing tells A the id exists
    assert snapshot(model, ids[kind]) == before


@pytest.mark.parametrize("kind", [k for k, (_, ops) in CASES.items() if "restore" in ops and k != "goal"])
def test_a_cannot_restore_bs_live_entry_either(world, kind):
    a, _, ids = world
    before = snapshot(CASES[kind][0], ids[kind])
    assert services.restore_entry(a.id, kind, ids[kind]) == services.restore_entry(a.id, kind, MISSING)
    assert snapshot(CASES[kind][0], ids[kind]) == before


def test_a_weigh_in_on_the_same_date_leaves_bs_untouched(world):
    a, b, ids = world
    before = snapshot(Bodyweight, ids["bodyweight"])
    r = services.log_bodyweight(a.id, {"kg": 70}, "claude")
    assert r["duplicate"] is False and r["replaced"] is None and r["recent"] == [
        {"date": users.today_for(a).isoformat(), "kg": 70}]
    assert snapshot(Bodyweight, ids["bodyweight"]) == before
    assert services.log_bodyweight(b.id, {"kg": 90}, "web")["id"] == ids["bodyweight"]  # B's own duplicate still


def test_a_restoring_a_weigh_in_never_swaps_out_bs(world):
    a, _, ids = world
    first = services.log_bodyweight(a.id, {"kg": 70}, "claude")
    services.delete_entry(a.id, "bodyweight", first["id"])  # A has no live weigh-in today; B has one
    before = snapshot(Bodyweight, ids["bodyweight"])
    back = services.restore_entry(a.id, "bodyweight", first["id"])
    assert back["restored"] is True and back["replaced"] == []
    assert snapshot(Bodyweight, ids["bodyweight"]) == before


def test_bs_open_goals_never_appear_in_as_warnings(world):
    a, _, _ = world
    services.log_lifts(a.id, {"sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]}, "claude")
    mine = services.set_goal(a.id, {"kind": "lift", "exercise": "Deadlift", "target_value": 150,
                                    "target_date": (users.today_for(a) + timedelta(days=30)).isoformat()}, "claude")
    assert "error" not in mine and mine["warnings"] == []  # B's open Deadlift goal is not A's


def test_a_call_of_as_never_adds_to_bs_session_of_the_same_date(world):
    a, _, ids = world
    before = snapshot(LiftSession, ids["lift_session"])
    same = services.log_lifts(a.id, {"notes": "B only", "sets": [
        {"exercise": "Deadlift", "weight_kg": 140, "reps": 5},
        {"exercise": "Deadlift", "weight_kg": 140, "reps": 5}]}, "claude")
    assert same["duplicate"] is False and same["id"] != ids["lift_session"] and same["new_bests"] == []
    assert len(same["session"]["sets"]) == 2 and snapshot(LiftSession, ids["lift_session"]) == before


def test_a_cannot_reach_bs_sets(world):
    a, b, ids = world
    with db.new_session() as s:
        set_ids = list(s.scalars(select(LiftSet.id).where(LiftSet.session_id == ids["lift_session"])))
    assert set_ids
    assert services.get_entry(a.id, "lift_session", ids["lift_session"])["error"] == "not_found"
    for set_id in set_ids:  # a set is not a kind of its own: it is reached only through its session
        assert services.get_entry(a.id, "lift_set", set_id)["error"] == "unknown_kind"
    progress = services.get_progress(a.id, "Deadlift")["lift"]
    assert progress["sessions"] == 0 and progress["goals"] == [] and progress["best_set"] is None
    assert services.get_progress(b.id, "Deadlift")["lift"]["sessions"] == 1


def test_a_sees_none_of_bs_data_in_reads(world):
    a, b, _ = world
    summary = services.get_progress(a.id)
    assert summary["lifts"] == [] and summary["goals"] == []
    me = services.whoami(a.id)
    assert me["account_id"] == a.id and me["user_id"] == "user_A"
    assert services.whoami(b.id)["user_id"] == "user_B"


# ---------------------------------------------------------------- the guard

def test_every_table_with_a_user_id_is_covered_or_exempt():
    tables = set(user_tables())
    driven = {model.__tablename__ for model, _ in CASES.values()}
    uncovered = tables - driven - set(EXEMPT)
    assert not uncovered, f"Add these tables to CASES (or, with a reason, to EXEMPT): {sorted(uncovered)}"
    assert set(EXEMPT) <= tables, "EXEMPT names a table that has no user_id: remove it"
    assert driven <= tables, "CASES names a table that has no user_id"
    for kind, model in {**services.entry_kinds(), **ENTRIES}.items():
        assert CASES[kind][0] is model, f"{kind} is an entry kind with no isolation row"


def test_every_table_owned_through_a_parent_is_named():
    owned = set(user_tables())
    for table in Base.metadata.sorted_tables:
        if table.name in owned:
            continue
        parents = {fk.column.table.name for fk in table.foreign_keys} & owned
        if parents:
            assert OWNED_THROUGH.get(table.name) in parents, (
                f"{table.name} hangs off {sorted(parents)} with no user_id of its own: add it to OWNED_THROUGH "
                "and a check that A cannot reach B's rows through it")



def test_a_edits_of_bs_entries_change_nothing_even_with_every_field(world):
    a, b, ids = world
    for kind in EDITS:
        before = snapshot(CASES[kind][0], ids[kind])
        r = services.edit_entry(a.id, kind, ids[kind], EDITS[kind], "web")
        assert r == services.edit_entry(a.id, kind, MISSING, EDITS[kind], "web") and r["error"] == "not_found"
        assert snapshot(CASES[kind][0], ids[kind]) == before
        mine = services.edit_entry(b.id, kind, ids[kind], EDITS[kind], "web")  # the owner can
        assert mine["changed"], mine


def test_a_measurement_on_bs_day_leaves_bs_untouched(world):
    a, b, ids = world
    before = snapshot(Measurement, ids["measurement"])
    r = services.log_measurement(a.id, {"kind": "waist", "value": 70}, "claude")
    assert r["replaced"] is None and r["recent"] == [{"date": users.today_for(a).isoformat(), "value": 70}]
    assert snapshot(Measurement, ids["measurement"]) == before
    assert services.get_log(a.id)["totals"] == {"sessions": 0, "weigh_ins": 0, "measurements": 1,
                                                "food_entries": 0, "cardio_entries": 0}
    assert services.get_log(b.id)["totals"]["measurements"] == 1


def test_the_guard_sees_real_measurement_rows(world):
    _, b, ids = world
    with db.new_session() as s:
        row = s.get(Measurement, ids["measurement"])
        assert row.user_id == b.id and row.deleted_at is None
    assert "measurement_event" in user_tables() and "edit" in CASES["measurement"][1]



def test_find_food_never_shows_bs_foods_and_a_cannot_log_bs_saved_food(world):
    a, b, ids = world
    r = services.find_food(a.id, "roti")
    assert r["saved"] == [] and r["recent"] == []
    assert services.find_food(b.id, "roti")["saved"][0]["id"] == ids["saved_food"]
    used = services.log_food(a.id, {"entries": [{"saved_food_id": ids["saved_food"], "servings": 1}]}, "claude")
    assert used["error"] == "not_found" and services.get_log(a.id)["totals"]["food_entries"] == 0


def test_as_save_food_with_bs_name_makes_as_own_and_leaves_bs_alone(world):
    a, b, ids = world
    before = snapshot(SavedFood, ids["saved_food"])
    mine = services.save_food(a.id, {"name": "B's roti", "serving_label": "1", "kcal_per_serving": 1}, "web")
    assert mine["created"] is True and mine["id"] != ids["saved_food"]
    assert snapshot(SavedFood, ids["saved_food"]) == before


def test_bs_goals_of_every_kind_and_trends_never_reach_a(world, make_user):
    a, b, _ = world
    goal_date = (users.today_for(b) + timedelta(days=60)).isoformat()
    for data in ({"kind": "measurement", "measurement_kind": "waist", "target_value": 85},
                 {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27},
                 {"kind": "bodyweight", "target_value": 85}):
        made = services.set_goal(b.id, {**data, "target_date": goal_date}, "claude")
        assert "error" not in made, made
        assert services.set_goal(a.id, {"goal_id": made["id"], "status": "dropped"}, "claude")["error"] == "not_found"
    assert len(services.get_goals(b.id)["goals"]) == 4
    mine = services.get_goals(a.id, include_closed=True)
    assert mine["goals"] == [] and mine["closed"] == []
    assert len(services.goal_charts(b.id)["goals"]) == 4 and services.goal_charts(a.id)["goals"] == []
    # A's own goals start from A's own numbers: nothing of B's is logged for A.
    # Each is saved with no start (it was refused until 28 December 2026), and reads as it does for a person beside whom
    # there is nobody: every field of the two answers, but the goal's own number and when it was written.
    alone = make_user(subject="user_C")
    for data in ({"kind": "measurement", "measurement_kind": "waist", "target_value": 85},
                 {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27},
                 {"kind": "lift", "exercise": "Deadlift", "target_value": 200}, {"kind": "bodyweight", "target_value": 85}):
        answers = [services.set_goal(person.id, {**data, "target_date": goal_date}, "claude") for person in (a, alone)]
        for out in answers:
            assert "error" not in out and out["goal"]["start_value"] is None and out["progress"]["latest"] is None, out
            for held, own in ((out, ("id",)), (out["goal"], ("id", "created_at", "updated_at")), (out["progress"], ("goal_id",))):
                for name in own:
                    held.pop(name, None)
        assert answers[0] == answers[1], data
    trends = services.get_trends(a.id)
    assert trends["bodyweight"] is None and trends["calories"] is None and trends["cardio"]["minutes_this_week"] == 0
    assert services.get_trends(b.id)["bodyweight"]["now"] == 90
    assert services.list_saved_foods(a.id)["foods"] == []
    assert [f["id"] for f in services.list_saved_foods(b.id)["foods"]] == [world[2]["saved_food"]]


def test_the_empty_account_read_and_the_seed_are_per_person(world):
    from evals.four_weeks import four_weeks
    a, b, _ = world
    assert services.account_empty(a.id) == {"empty": True}
    assert services.account_empty(b.id) == {"empty": False}   # B's own rows
    before = {kind: snapshot(model, world[2][kind]) for kind, (model, _) in CASES.items()}
    assert "error" not in four_weeks(a.id)
    assert services.account_empty(a.id) == {"empty": False}
    assert {kind: snapshot(model, world[2][kind]) for kind, (model, _) in CASES.items()} == before


# ---------------------------------------------------------------- deleting an account

def test_delete_account_empties_every_table_for_the_person_and_leaves_the_other(world):
    from sqlalchemy import func

    from app import calllog
    from app.models import CallLog, User
    a, b, ids = world
    services.log_bodyweight(a.id, {"kg": 70}, "web")
    services.delete_entry(b.id, "bodyweight", ids["bodyweight"])   # a deleted row goes too
    started = db.utcnow()
    row_id = calllog.start("delete_account", started, b.id)       # as the web writes it, first
    calllog.start("get_log", started, b.id)
    r = services.delete_account(b.id)
    assert set(r) == {"deleted", "rows"} and r["deleted"] is True
    # The weigh-in's delete kept a version, and the climb's key has its receipt. The tables of before the move are empty.
    assert {table: n for table, n in r["rows"].items() if n} == {
        "user": 1, "activity_session": 1, "activity_set": 2, "activity_cardio": 1, "activity_climb": 1,
        "weight_reading": 1, "weight_revision": 1, "fitness_receipt": 1, "measurement_event": 1, "plan_goal": 1,
        "plan_routine": 1, "plan_program": 1, "food_saved": 1, "food_log": 1,
        "thing": 3, "thing_name": 3, "amount": 2, "day_fact": 1, "fitness_revision": 1}
    calllog.finish(row_id, 12, True, None, 40)                     # its own row is still there to finish
    with db.new_session() as s:
        assert s.get(User, b.id) is None and s.get(User, a.id) is not None
        for table in user_tables():
            model = next(m.class_ for m in Base.registry.mappers if m.class_.__tablename__ == table)
            assert s.scalar(select(func.count()).select_from(model).where(model.user_id == b.id)) == 0, table
        assert s.scalar(select(func.count()).select_from(LiftSet)) == 0
        kept = list(s.scalars(select(CallLog).where(CallLog.function.in_(("delete_account", "get_log")))))
        assert len(kept) == 2 and all(c.user_id is None for c in kept)
        finished = s.get(CallLog, row_id)
        assert finished.ok is True and finished.ms == 12 and finished.error_code is None
    assert services.get_log(a.id)["totals"]["weigh_ins"] == 1
    assert services.delete_account(b.id)["error"] == "no_account"   # a retry finds nothing left to do


def test_delete_account_goes_through_at_the_write_limit_and_touches_only_its_person(world):
    from app.models import CallLog, User
    a, b, ids = world
    with db.session_scope() as s:
        s.add_all(CallLog(user_id=a.id, function="log_lifts", started_at=db.utcnow(), ms=1, ok=True, result_bytes=1)
                  for _ in range(services.WRITE_LIMIT + 1))
    before = {kind: snapshot(model, ids[kind]) for kind, (model, _) in CASES.items()}
    assert services.delete_account(a.id)["deleted"] is True   # the person can always leave
    with db.new_session() as s:
        assert s.get(User, a.id) is None and s.get(User, b.id) is not None
    assert {kind: snapshot(model, ids[kind]) for kind, (model, _) in CASES.items()} == before


def test_bs_food_and_cardio_never_reach_as_day(world):
    a, _, _ = world
    day = services.get_log(a.id)["days"][0]
    assert day["food"]["total_kcal"] == 0 and day["cardio"] == []
    assert services.get_progress(a.id, "Outdoor Run")["cardio"]["sessions"] == []


def test_the_web_only_reads_never_show_bs_rows(world):
    """get_days, get_cardio and lifts.history's reps_only read only the person's own rows (stage 6)."""
    from app.services import lifts
    a, b, _ = world
    services.log_lifts(b.id, {"sets": [{"exercise": "Pull-Up", "weight_kg": 0, "reps": 9}], "new_session": True}, "web")
    mine = services.get_days(a.id)
    counts = (mine["lift_sessions_28d"], mine["lift_days_28d"], mine["cardio_days_28d"])
    assert mine["weight"] is None and counts == (0, 0, 0)
    assert all(d["kcal"] is None and not d["weighed"] and not d["food_entries"] for d in mine["days"])
    theirs = services.get_days(b.id)
    assert theirs["weight"]["latest"]["kg"] == 90 and theirs["lift_sessions_28d"] == 2
    assert services.get_cardio(a.id) == {"today": mine["today"], "activities": []}
    run = services.get_cardio(a.id, "Outdoor Run")
    assert run["sessions"] == [] and run["bests"] == {"fastest_pace": None, "longest": None, "times": []}
    assert run["week"]["minutes"] == 0
    assert len(services.get_cardio(b.id, "Outdoor Run")["sessions"]) == 1
    with db.new_session() as s:
        assert lifts.history(s, a.id, users.today_for(a))["reps_only"] == {}
        assert lifts.history(s, b.id, users.today_for(b))["reps_only"] == {"Pull-Up": {"reps": 9, "date": mine["today"]}}


# ---------------------------------------------------------------- importing

def _zoned(user):
    """An import needs the person's time zone: UTC, as B's today is read until one is set."""
    from app.models import User
    with db.session_scope() as s:
        s.get(User, user.id).time_zone = "UTC"


def test_as_import_never_matches_blocks_or_touches_bs_rows_on_the_same_days(world):
    """A sends, on B's own day, exactly what B holds. Nothing of B's is already there or takes the day for A,
    and every column of B's rows is as it was."""
    a, b, ids = world
    _zoned(a)
    before = {kind: snapshot(model, ids[kind]) for kind, (model, _) in CASES.items()}
    on = before["bodyweight"]["date"].isoformat()
    meal = before["food_entry"]
    rows = [{"kind": "lift_session", "date": on, "notes": "B only",
             "sets": [{"exercise": "Deadlift", "weight": 140, "reps": 5, "times": 2}]},
            {"kind": "bodyweight", "date": on, "weight": 90},
            {"kind": "measurement", "date": on, "measurement_kind": "waist", "value": 90},
            {"kind": "food_entry", "date": on, "entries": [
                {"description": meal["description"], "kcal": meal["kcal"], "meal": meal["meal"]}]},
            {"kind": "cardio_entry", "date": on, "exercise": "Outdoor Run", "minutes": 30, "distance": 5}]
    sent = {"rows": rows, "weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}
    for r in (services.import_entries(a.id, {**sent, "dry_run": True}, "claude"), brought_in(a.id, sent)):
        assert r["row_outcomes"] == {"written": 5, "already_there": 0, "day_taken": 0, "failed": 0, "changed": 0}, r
        assert r["day_taken"] == []
    assert {kind: snapshot(model, ids[kind]) for kind, (model, _) in CASES.items()} == before
    assert services.get_log(b.id)["totals"] == {"sessions": 1, "weigh_ins": 1, "measurements": 1,
                                                "food_entries": 1, "cardio_entries": 1}
    # B's own import of the same rows: B's held entries are already there or take the day, A's never count.
    _zoned(b)
    mine = services.import_entries(b.id, {**sent, "dry_run": True}, "claude")["row_outcomes"]
    assert mine["written"] == 0 and mine["already_there"] + mine["day_taken"] == 5


def test_as_import_limit_counts_only_as_own_imported_rows(world):
    from sqlalchemy import insert

    from app.models import IMPORTED
    a, b, _ = world
    _zoned(a)
    at = db.utcnow()
    with db.session_scope() as s:
        s.execute(insert(FoodEntry), [
            {"id": new_id, "revision": 1, "zone": "UTC", "user_id": b.id, "date": users.today_for(b), "meal": "snack", "description": "x", "kcal": 1,
             "source": "you_said", "estimated": False, "logged_by": IMPORTED, "dedupe_key": "k", "created_at": at,
             "updated_at": at}
            for new_id in weight_store.allocate_many(s, "food_entry", services.imports.IMPORT_LIMIT)])
    r = brought_in(a.id, {"rows": [{"kind": "bodyweight", "date": users.today_for(a).isoformat(), "weight": 70}],
                          "weight_unit": "kg"})
    assert r["imported_last_24h"] == 0 and r["within_import_limit"] is True and r["row_outcomes"]["written"] == 1


def test_bs_imported_rows_never_hold_their_key_for_a(world):
    """An imported row keeps its key when edited; the import looks it up by key on any date. Only the person's own."""
    a, b, _ = world
    _zoned(a)
    _zoned(b)
    on = users.today_for(b).isoformat()
    row = {"kind": "measurement", "date": on, "measurement_kind": "hips", "value": 99}
    sent = {"rows": [row], "length_unit": "cm"}
    assert brought_in(b.id, sent)["row_outcomes"]["written"] == 1
    with db.new_session() as s:
        hips = s.scalars(select(Measurement).where(Measurement.user_id == b.id, Measurement.kind == "hips")).one()
    moved = (users.today_for(b) - timedelta(days=1)).isoformat()
    assert services.edit_entry(b.id, "measurement", hips.id, {"date": moved}, "web")["changed"]  # held by key alone
    assert brought_in(a.id, sent)["row_outcomes"]["written"] == 1
    assert services.import_entries(b.id, sent, "claude")["row_outcomes"]["already_there"] == 1
