"""Erasure over the nine tables added after 0020, for two people, on the switched weight store.

tests/test_consent.py holds the purge of the tables the legacy writer fills. Here every one of the nine new tables
holds rows for both people before the purge and before the account delete: the purge's list, its counts, what is left
(a receipt with no content, until its key expires), the other person's rows, and the check Settings makes before it
erases.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app import calllog, db, services, web
from app import weight_store as store
from app.context_models import ContextClimb, ContextPermission, ContextReceipt, ContextRecord, ContextVersion
from app.models import Base, WriteKey, user_tables
from app.services import account, common, consent
from app.services import athlete_context as context
from app.services.context_activity import record_climb
from app.services.weight import atomic
from tests.test_rebirth_weight import NOW, person, switched, weigh  # noqa: F401 - fixtures

NEW = ("athlete_context_permission", "athlete_context_record", "athlete_context_version", "athlete_context_receipt",
       "context_climb", "weight_reading", "weight_revision", "weight_proposal", "fitness_receipt")
MARKER = "fitness_receipt"  # scrubbed, not deleted: its key says "already done" until it expires
# The nine tables of 0024 to 0026 (measurements, activities, food). tests/test_rebirth_activity_readers.py fills and
# purges each for two people (test_a_purge_empties_the_nine_new_tables_and_leaves_another_account).
LATER = ("measurement_event", "measurement_revision", "activity_session", "activity_set", "activity_cardio",
         "activity_climb", "fitness_revision", "food_saved", "food_log",
         # 0027's four (plans): tests/test_rebirth_plan_surfaces.py deletes and purges each for two people.
         "plan_goal", "plan_routine", "plan_program", "plan_change",
         # 0028's three (notes): tests/test_rebirth_memory_surfaces.py purges and deletes each for two people.
         "memory_note", "memory_revision", "memory_choice",
         # 0029 to 0032's nine with an owner (Stage 9): tests/test_rebirth_import_batch.py, test_rebirth_import_page.py
         # and test_rebirth_own_exercises.py fill and purge them.
         "import_batch", "import_item", "import_stage", "import_mapping", "import_choice", "import_shape_seen",
         "import_undo", "exercise", "exercise_alias",
         "import_run", "import_rows", "import_part", "import_run_exercise",
         # 0036's three (days and targets): tests/test_day_page.py purges and deletes each for two people.
         "day_fact", "target_change", "question_asked")


def fill(uid: int, kg: float = 80) -> None:
    """Rows in each of the nine tables, through the services."""
    first = atomic(uid, "log", f"weigh-key-{uid}", {"kg": kg}, lambda: weigh(uid, kg))  # a reading, a receipt with an answer
    assert "id" in first, first
    edited = services.edit_entry(uid, "bodyweight", first["id"], {"kg": kg + 0.5}, "web")  # a revision
    assert "error" not in edited, edited
    assert weigh(uid, kg + 15)["proposal"]  # held: a proposal
    context.set_permissions(uid, retain=True, share=True)
    note = context.create(uid, key="note", kind="body", scope="Bench Press", text="Left shoulder.", confirmed=True)
    context.edit(uid, note["id"], key="edit", expected_revision=1, kind="body", scope="Bench Press",
                 text="Left shoulder, better.", confirmed=True)
    climb = record_climb(uid, on=date(2026, 12, 16), scale="V", grade="4", attempts=2, completed=True, key="climb",
                         approved=True)
    assert climb.get("status") not in ("confirmation_required", "key_conflict"), climb


def counts(uid: int) -> dict[str, int]:
    with db.new_session() as s:
        return {t: s.scalar(select(func.count()).select_from(Base.metadata.tables[t])
                            .where(Base.metadata.tables[t].c.user_id == uid)) for t in NEW}


def rows(uid: int) -> dict[str, list]:
    with db.new_session() as s:
        return {t: sorted(map(repr, s.execute(select(Base.metadata.tables[t])
                                              .where(Base.metadata.tables[t].c.user_id == uid)).all())) for t in NEW}


@pytest.fixture
def two(person, make_user):
    other = make_user(time_zone="Asia/Kolkata").id
    for uid, kg in ((person, 80), (other, 65)):
        fill(uid, kg)
    return person, other


def test_the_nine_are_every_table_added_after_0020_and_the_purge_names_each():
    legacy = {m.__tablename__ for m in account.OWNED} | {"entry_version", "write_key", "feedback", "call_log",
                                                         "consent_event",
                                                         "question_choice"}  # a setting: the purge keeps it (0036)
    assert set(user_tables()) - legacy == set(NEW) | set(LATER)
    erased = {m.__tablename__ for m in account.ERASED}
    assert (set(NEW) | set(LATER)) - {MARKER} <= erased and MARKER not in erased
    assert [m.__tablename__ for m in account.SCRUBBED] == [MARKER]


def test_a_purge_erases_all_nine_for_one_person_and_leaves_the_other(two):
    me, other = two
    before, theirs = counts(me), rows(other)
    assert all(before[t] > 0 for t in NEW), before
    assert all(len(found) > 0 for found in theirs.values()), theirs
    with db.new_session() as s:
        answered = s.scalar(select(func.count()).select_from(store.receipts).where(
            store.receipts.c.user_id == me, store.receipts.c.answer.is_not(None)))
    assert answered > 0

    done = account.purge(me)
    assert done["purged"] is True
    assert {t: done["rows"][t] for t in NEW} == {**before, MARKER: answered}  # payloads erased, never a marker twice
    after = counts(me)
    assert {t: after[t] for t in NEW if t != MARKER} == {t: 0 for t in NEW if t != MARKER}
    with db.new_session() as s:
        left = s.execute(select(store.receipts).where(store.receipts.c.user_id == me)).all()
    assert left and all((r.answer, r.fingerprint, r.authority, r.proposal) == (None, None, None, None) for r in left)
    assert {c.name for c in store.receipts.c} == {"user_id", "key", "operation", "proposal", "held_until",
                                                  "fingerprint", "authority", "answer", "expires_at"}  # no other field
    assert rows(other) == theirs
    assert atomic(me, "log", f"weigh-key-{me}", {"kg": 80}, lambda: weigh(me, 80))["error"] == "already_done"
    assert counts(me)["weight_reading"] == 0  # the retry wrote nothing


def test_the_marker_goes_when_its_key_expires(two, switched, monkeypatch):
    me, other = two
    account.purge(me)
    assert counts(me)[MARKER] > 0
    _, clock = switched
    clock[0] = NOW + timedelta(hours=common.KEY_HOURS, minutes=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert counts(me)[MARKER] == 0
    assert counts(other)["weight_reading"] > 0 and counts(other)["athlete_context_record"] > 0


def test_a_purge_of_one_who_holds_nothing_new_counts_zero_for_each(person):
    assert {t: account.purge(person)["rows"][t] for t in NEW} == {t: 0 for t in NEW}


def test_deleting_the_account_removes_all_nine_and_leaves_the_other(two):
    me, other = two
    before, theirs = counts(me), rows(other)
    done = account.delete_account(me)
    assert done["deleted"] is True
    assert {t: done["rows"][t] for t in NEW} == before
    assert counts(me) == {t: 0 for t in NEW}
    assert rows(other) == theirs


@pytest.mark.parametrize("kind", ["reading", "proposal", "note", "climb"])
def test_settings_sees_health_data_in_each_new_store(person, kind):
    """web.holds_health_data decides whether "Stop keeping my health data" has anything to erase once box 2 is off."""
    assert web.holds_health_data(person) is False
    if kind == "reading":
        weigh(person, 80)
    elif kind == "proposal":
        weigh(person, 80)
        assert weigh(person, 95)["proposal"]
        with db.session_scope() as s:
            s.execute(store.readings.delete().where(store.readings.c.user_id == person))
    elif kind == "note":
        context.set_permissions(person, retain=True, share=False)
        context.create(person, key="note", kind="body", scope=None, text="Left shoulder.", confirmed=True)
        with db.session_scope() as s:  # the note alone: neither its receipt nor the choice is health data
            s.execute(ContextReceipt.__table__.delete().where(ContextReceipt.user_id == person))
    else:
        context.set_permissions(person, retain=True, share=True)
        record_climb(person, on=date(2026, 12, 16), scale="V", grade="4", attempts=2, completed=True, key="climb",
                     approved=True)
        with db.session_scope() as s:
            for model in (ContextRecord, ContextVersion, ContextReceipt):
                s.execute(model.__table__.delete().where(model.user_id == person))
    assert web.holds_health_data(person) is True


def test_a_receipt_with_no_content_and_a_memory_choice_are_not_health_data(person):
    atomic(person, "log", "a-key-123", {"kg": 80}, lambda: weigh(person, 80))
    context.set_permissions(person, retain=True, share=False)
    assert account.purge(person)["purged"]
    context.set_permissions(person, retain=True, share=False)
    assert counts(person)[MARKER] == 1 and counts(person)["athlete_context_permission"] == 1
    assert web.holds_health_data(person) is False
    assert consent.can_share(person) is True  # the purge took no yes away
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(WriteKey).where(WriteKey.user_id == person)) == 0
    assert ContextPermission.__tablename__ in {m.__tablename__ for m in account.ERASED}
    assert ContextClimb.__tablename__ in {m.__tablename__ for m in account.ERASED}


# ---------------------------------------------------------------- the review of 2026-12-19

def test_a_weigh_in_waiting_in_memory_goes_with_a_purge_and_with_the_account(make_user):
    """Before the switch a held weigh-in waits in memory (context_precision): the purge and the delete drop it."""
    from app import context_precision
    from app.context_precision import PendingWeight
    from time import monotonic

    for erase in (account.purge, account.delete_account):
        uid = make_user(time_zone="UTC").id
        with context_precision._lock:
            context_precision._pending[uid] = PendingWeight("t" * 28, monotonic() + 300, {"kg": 95}, "proof")
        erase(uid)
        assert uid not in context_precision._pending


def test_a_failed_weight_sweep_leaves_the_group_due_again(two, switched, monkeypatch):
    me, _ = two
    account.purge(me)
    _, clock = switched
    clock[0] = NOW + timedelta(hours=common.KEY_HOURS, minutes=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    real = db.session_scope

    def broken():
        raise RuntimeError("no database")

    monkeypatch.setattr(db, "session_scope", broken)
    calllog.sweep()
    monkeypatch.setattr(db, "session_scope", real)
    assert calllog._swept_keys is None and calllog._retry_keys is not None  # not marked done: due at the retry
    assert counts(me)[MARKER] > 0
    monkeypatch.setattr(calllog, "_retry_keys", None)
    calllog.sweep()
    assert counts(me)[MARKER] == 0
