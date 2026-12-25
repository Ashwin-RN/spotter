"""The consent service and the purge (contract consent-and-policy.md, K1), and the test seam that seeds agreed accounts.

No gate is on in K1: these tests hold the record itself. A fresh account and a legacy one start with no yes; a yes is
recorded once a box a change; a yes against an older version is asked again; a take-back ends a yes; the purge erases
the health log and keeps the account, its other settings and the record; a write and a take-back or a purge take the
person's lock in turn.
"""

import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import config, db, services
from app.models import Base, CallLog, ConsentEvent, User, WriteKey, user_tables
from tests.live import Bodyweight, LiftSession, LiftSet, weigh_in
from app.services import account, consent, usda
from app.services.common import lock_user

from . import conftest
from .conftest import TEST_DIR, claims, lock_sql, settings, sign
from .test_gym_logging import count_queries, flat
from .test_hardening_schema import NOW, _everything

ALL = list(consent.BOXES)
OLDER = date(2026, 11, 1)  # a version before ASK_AGAIN_BEFORE


def events(user_id: int) -> list[tuple[str, str, date]]:
    with db.session_scope() as s:
        return [(e.box, e.action, e.policy_version) for e in s.scalars(
            select(ConsentEvent).where(ConsentEvent.user_id == user_id).order_by(ConsentEvent.id))]


def user_row(user_id: int) -> User:
    with db.session_scope() as s:
        return s.get(User, user_id)


def columns(user: User) -> dict:
    return {c.name: getattr(user, c.key) for c in User.__table__.c}


def users_named(subject: str) -> list[User]:
    with db.session_scope() as s:
        return list(s.scalars(select(User).where(User.subject == subject)))


# ---------------------------------------------------------------- a fresh account, a legacy one

def test_a_fresh_account_has_no_yes_until_it_gives_each(make_user):
    user = make_user(agreed=False)
    assert events(user.id) == []
    assert consent.state(user) == {"terms": None, "health": None, "assistant": None}
    assert consent.can_log(user) is False and consent.can_share(user) is False
    before = columns(user_row(user.id))
    assert consent.agree(user.id, ["terms"]) == {"changed": ["terms"]}
    assert consent.can_log(user.id) is False  # box 2 not given
    assert consent.agree(user.id, ["health"]) == {"changed": ["health"]}
    assert consent.can_log(user.id) is True and consent.can_share(user.id) is False
    assert consent.agree(user.id, ["assistant"]) == {"changed": ["assistant"]}
    assert consent.can_share(user.id) is True
    assert events(user.id) == [(box, "yes", consent.POLICY_DATE) for box in ALL]
    given = consent.state(user.id)
    assert all(isinstance(at, datetime) and at.tzinfo == timezone.utc for at in given.values())
    assert columns(user_row(user.id)) == before  # the user row is untouched, updated_at too


def test_the_yeses_are_recorded_in_the_boxes_order_whatever_order_they_are_sent(make_user):
    user = make_user(agreed=False)
    assert consent.agree(user.id, ["assistant", "terms", "health"]) == {"changed": ALL}
    assert [box for box, *_ in events(user.id)] == ALL


def test_a_legacy_account_with_rows_and_no_yes_keeps_its_rows_and_reads_not_given(make_user):
    user = make_user(agreed=False, time_zone="Asia/Kolkata", calorie_target_kcal=2000)
    assert "error" not in services.log_bodyweight(user.id, {"kg": 80}, "web")
    assert consent.state(user.id) == {"terms": None, "health": None, "assistant": None}
    assert consent.agree(user.id, ALL)["changed"] == ALL
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Bodyweight).where(Bodyweight.user_id == user.id)) == 1
    assert (user_row(user.id).time_zone, user_row(user.id).calorie_target_kcal) == ("Asia/Kolkata", 2000)


# ---------------------------------------------------------------- once a box a change

def test_a_repeat_submit_writes_nothing(make_user):
    user = make_user(agreed=False)
    assert consent.agree(user.id, ALL)["changed"] == ALL
    first = consent.state(user.id)
    assert consent.agree(user.id, ALL) == {"changed": []}
    assert consent.agree(user.id, ["terms", "health"]) == {"changed": []}
    assert len(events(user.id)) == 3 and consent.state(user.id) == first  # the first yes keeps its date


def test_a_yes_against_an_older_version_is_asked_again(make_user, monkeypatch):
    user = make_user(agreed=False)
    with monkeypatch.context() as m:
        m.setattr(consent, "POLICY_DATE", OLDER)
        assert consent.agree(user.id, ALL)["changed"] == ALL
    assert events(user.id) == [(box, "yes", OLDER) for box in ALL]
    assert consent.state(user.id) == {"terms": None, "health": None, "assistant": None}
    assert consent.can_log(user.id) is False
    assert consent.agree(user.id, ALL)["changed"] == ALL  # a new yes at the current version
    assert events(user.id)[3:] == [(box, "yes", consent.POLICY_DATE) for box in ALL]
    assert consent.can_share(user.id) is True


def test_a_wording_fix_keeps_the_yeses_and_a_new_ask_again_date_asks_again(make_user, monkeypatch):
    user = make_user()  # agreed at today's version
    later = consent.POLICY_DATE + timedelta(days=30)
    monkeypatch.setattr(consent, "POLICY_DATE", later)  # a wording fix moves POLICY_DATE only
    assert consent.can_share(user.id) is True and consent.agree(user.id, ALL) == {"changed": []}
    monkeypatch.setattr(consent, "ASK_AGAIN_BEFORE", later)  # a change that needs a new yes moves both
    assert consent.can_share(user.id) is False
    assert consent.agree(user.id, ALL)["changed"] == ALL
    assert [version for *_, version in events(user.id)][3:] == [later] * 3


# ---------------------------------------------------------------- taking a yes back

def test_a_take_back_ends_a_yes_and_a_second_one_writes_nothing(make_user):
    user = make_user()
    assert consent.take_back(user.id, "assistant") == {"changed": ["assistant"]}
    assert consent.can_log(user.id) is True and consent.can_share(user.id) is False
    assert consent.state(user.id)["assistant"] is None
    assert consent.take_back(user.id, "assistant") == {"changed": []}
    assert events(user.id)[3:] == [("assistant", "take_back", consent.POLICY_DATE)]
    assert consent.take_back(user.id, "health") == {"changed": ["health"]}
    assert consent.can_log(user.id) is False
    assert consent.agree(user.id, ["assistant", "health"]) == {"changed": ["health", "assistant"]}  # given again
    assert consent.can_share(user.id) is True and len(events(user.id)) == 7


def test_a_take_back_of_a_box_never_given_writes_nothing(make_user):
    user = make_user(agreed=False)
    assert consent.take_back(user.id, "terms") == {"changed": []} and events(user.id) == []


def test_an_unknown_box_and_a_missing_account_are_refused_and_write_nothing(make_user):
    user = make_user(agreed=False)
    for bad in ("marketing", None, 3):
        assert consent.agree(user.id, ["terms", bad])["error"] == "invalid_field"
        assert consent.take_back(user.id, bad)["error"] == "invalid_field"
    assert events(user.id) == []
    assert consent.agree(987654, ALL)["error"] == "no_account"
    assert consent.take_back(987654, "terms")["error"] == "no_account"


def test_a_new_account_and_its_yeses_are_one_transaction_in_the_callers_session():
    now = db.utcnow()
    with pytest.raises(RuntimeError), db.session_scope() as s:
        user = User(provider="workos", subject="user_01ONE", created_at=now, updated_at=now, last_seen_at=now)
        s.add(user)
        s.flush()
        assert consent.agree(user.id, ALL, s=s)["changed"] == ALL
        assert consent.can_share(user.id, s=s) is True
        raise RuntimeError("the page failed after the yeses")
    assert users_named("user_01ONE") == []
    with db.session_scope() as s:
        assert s.scalars(select(ConsentEvent)).all() == []


# ---------------------------------------------------------------- the purge

def _write_every_kind(uid: int) -> None:
    """Rows of every kind for this person, through the services, and a write key and call-log rows by the models."""
    _everything(uid)
    assert "error" not in services.save_program(uid, {"name": "PPL", "start_on": "2026-11-23", "blocks": [
        {"weeks": 4, "days": [{"weekday": "monday", "routine": "Push day"}]}]}, "web")
    assert "error" not in services.update_settings(uid, {"time_zone": "Asia/Kolkata", "protein_target_g": 150,
                                                         "carbs_target_g": 200, "fat_target_g": 60,
                                                         "add_back_exercise_kcal": True}, "web")
    with db.session_scope() as s:
        s.add(WriteKey(user_id=uid, key=f"purge-key-{uid:04d}", function="log_food", fingerprint="f"))
        s.add_all(CallLog(user_id=uid, function="whoami", started_at=NOW, ms=1, ok=True, result_bytes=10)
                  for _ in range(3))


def _counts(uid: int) -> dict[str, int]:
    with db.session_scope() as s:
        counts = {t: s.scalar(select(func.count()).select_from(Base.metadata.tables[t])
                              .where(Base.metadata.tables[t].c.user_id == uid)) for t in user_tables()}
        counts["lift_set"] = s.scalar(select(func.count()).select_from(LiftSet).join(LiftSession)
                                      .where(LiftSession.user_id == uid))
    return counts


@pytest.fixture
def two_people(make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    monkeypatch.setattr(usda, "food", lambda fdc: ({"fdc_id": fdc, "description": "Bananas, raw",
                                                   "data_type": "SR Legacy", "kcal_per_100g": 89.0}, None))
    config.use_settings(settings(usda_api_key="test-key"))
    people = make_user(), make_user()
    for person in people:
        _write_every_kind(person.id)
    return people


def test_the_purge_erases_the_health_log_and_keeps_the_account_its_settings_and_its_record(two_people):
    me, other = two_people
    erased = set(user_tables()) - {"call_log", "consent_event", "question_choice"}  # every table of the person's own but those three
    before, others = _counts(me.id), _counts(other.id)
    # Something of every kind to erase. The 18 tables added after 0020 are empty here, where the old writer runs:
    # tests/test_rebirth_erasure.py fills and purges each of the first nine for two people, on the store that writes
    # them, tests/test_rebirth_activity_readers.py the nine of 0024 to 0026, tests/test_rebirth_plan_surfaces.py
    # the four of 0027, and tests/test_rebirth_memory_surfaces.py the three of 0028.
    later = {"athlete_context_permission", "athlete_context_record", "athlete_context_version",
             "athlete_context_receipt", "context_climb", "weight_reading", "weight_revision", "weight_proposal",
             "fitness_receipt",
             "measurement_event", "measurement_revision", "activity_session", "activity_set", "activity_cardio",
             "activity_climb", "fitness_revision", "food_saved", "food_log",
             "plan_goal", "plan_routine", "plan_program", "plan_change",
             "memory_note", "memory_revision", "memory_choice",
             "import_batch", "import_item", "import_stage", "import_mapping", "import_choice", "import_shape_seen",
             "import_undo", "exercise", "exercise_alias", "import_run", "import_rows", "import_part", "import_run_exercise",
             "day_fact", "target_change", "question_asked"}  # Stage 9's nine: tests/test_rebirth_erasure.py names who fills them
    assert later <= erased and all(before[t] > 0 for t in (erased - later) | {"lift_set", "call_log"}), before
    # The seven tables of 0027 and 0028 are named in the answer only once their store has switched; still erased.
    unswitched = {"plan_goal", "plan_routine", "plan_program", "plan_change", "memory_note", "memory_revision",
                  "memory_choice", "import_batch", "import_item", "import_stage", "import_mapping",
                  "import_choice", "import_shape_seen", "import_undo", "exercise", "exercise_alias",
                  "import_run", "import_rows", "import_part", "import_run_exercise",
                  "day_fact", "target_change", "question_asked"}  # Stage 9's nine: named on the folded surface only
    kept = columns(user_row(me.id))
    with db.session_scope() as s:
        calls = s.scalar(select(func.count()).select_from(CallLog))

    done = account.purge(me.id)
    assert done == {"purged": True, "rows": {t: before[t] for t in (erased - unswitched) | {"lift_set"}},
                    "cleared": [field for field in account.TARGETS if kept[field] is not None]}
    after = _counts(me.id)
    assert {t: after[t] for t in erased | {"lift_set", "call_log"}} == {t: 0 for t in erased | {"lift_set", "call_log"}}
    assert after["consent_event"] == before["consent_event"] == 3 and consent.can_share(me.id) is True
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(CallLog)) == calls  # unlinked, not deleted
    row = columns(user_row(me.id))
    for field in account.TARGETS:  # the targets cleared (decision 13)
        assert kept[field] is not None and row[field] is None, field
    assert row["updated_at"] == NOW
    same = {k: v for k, v in kept.items() if k not in account.TARGETS and k != "updated_at"}
    assert {k: row[k] for k in same} == same  # units, time zone, the add-back switch, the switch, the status
    assert (row["time_zone"], row["weight_unit"], row["distance_unit"], row["add_back_exercise_kcal"]) == (
        "Asia/Kolkata", "lb", "mi", True)
    assert _counts(other.id) == others  # the other person's rows untouched


def test_the_purge_list_is_every_owned_table_and_the_three_erased(two_people):
    assert {m.__tablename__ for m in (*account.OWNED, *account.ERASED, *account.SCRUBBED)} == set(user_tables()) - {
        "call_log", "consent_event", "question_choice"}  # the last is a setting, which it keeps
    assert [m.__tablename__ for m in account.SCRUBBED] == ["fitness_receipt"]  # emptied and kept until its key expires
    assert set(account.TARGETS) == {"calorie_target_kcal", "protein_target_g", "carbs_target_g", "fat_target_g",
                                    "target_sessions_per_week", "target_cardio_minutes_per_week"}


def test_a_purge_of_an_empty_account_or_none(make_user):
    user = make_user()
    unswitched = {"plan_goal", "plan_routine", "plan_program", "plan_change", "memory_note", "memory_revision",
                  "memory_choice", "import_batch", "import_item", "import_stage", "import_mapping",
                  "import_choice", "import_shape_seen", "import_undo", "exercise", "exercise_alias",
                  "import_run", "import_rows", "import_part", "import_run_exercise",
                  "day_fact", "target_change", "question_asked"}  # named once their store has switched; Stage 9's on the folded surface
    assert account.purge(user.id) == {"purged": True, "rows": {t: 0 for t in (
        set(user_tables()) - {"call_log", "consent_event", "question_choice"} - unswitched) | {"lift_set"}}, "cleared": []}
    assert user_row(user.id).updated_at == user.updated_at  # nothing to clear: the row is not edited
    assert account.purge(987654)["error"] == "no_account"


def test_the_purge_says_which_targets_it_cleared(make_user):
    user = make_user()
    with db.session_scope() as s:
        row = s.get(User, user.id)
        row.calorie_target_kcal, row.target_sessions_per_week = 2200, 3
    done = account.purge(user.id)
    assert done["cleared"] == ["calorie_target_kcal", "target_sessions_per_week"] and not any(done["rows"].values())
    assert account.purge(user.id)["cleared"] == []  # nothing left to clear


def test_the_purge_is_one_transaction(two_people, monkeypatch):
    me, _ = two_people
    before = _counts(me.id)
    real = account.update

    def failing(*args, **kwargs):  # the call log's unlink, after every delete: it fails, so nothing is kept
        raise RuntimeError("down")

    monkeypatch.setattr(account, "update", failing)
    with pytest.raises(RuntimeError):
        account.purge(me.id)
    monkeypatch.setattr(account, "update", real)
    assert _counts(me.id) == before


# ---------------------------------------------------------------- a write racing a take-back or a purge

def _hold_the_lock(user_id: int, held: threading.Event, release: threading.Event, failures: list) -> None:
    """A write that takes the person's lock, writes a weigh-in and holds the transaction open until released."""
    try:
        with db.session_scope() as s:
            assert lock_user(s, user_id) is not None
            now = db.utcnow()
            s.add(weigh_in(user_id=user_id, date=now.date(), kg=80, dedupe_key="race", logged_by="web",
                             created_at=now, updated_at=now))
            s.flush()
            held.set()
            assert release.wait(10)
    except Exception as exc:  # reported by the test, so a fault in the thread fails it
        failures.append(exc)


@pytest.mark.parametrize("second", ["take_back", "purge"])
def test_a_take_back_or_a_purge_waits_for_a_write_that_holds_the_lock(make_user, second):
    user = make_user()
    held, release, failures, done = threading.Event(), threading.Event(), [], []
    writer = threading.Thread(target=_hold_the_lock, args=(user.id, held, release, failures))
    writer.start()
    assert held.wait(10)
    work = (lambda: consent.take_back(user.id, "assistant")) if second == "take_back" else (
        lambda: account.purge(user.id))
    racer = threading.Thread(target=lambda: done.append(work()))
    racer.start()
    time.sleep(0.5)
    assert done == []  # waiting for the lock the write holds
    release.set()
    writer.join(timeout=20)
    racer.join(timeout=20)
    assert not failures, failures
    assert len(done) == 1 and "error" not in done[0], done
    with db.session_scope() as s:
        weigh_ins = s.scalar(select(func.count()).select_from(Bodyweight).where(Bodyweight.user_id == user.id))
    if second == "take_back":
        assert done == [{"changed": ["assistant"]}] and weigh_ins == 1 and consent.can_share(user.id) is False
    else:
        assert done[0]["rows"]["bodyweight"] == 1 and weigh_ins == 0  # the write landed first, and was erased


def test_each_write_locks_the_person_first(make_user):
    user = make_user(agreed=False)
    for work in (lambda: consent.agree(user.id, ALL), lambda: consent.take_back(user.id, "assistant"),
                 lambda: account.purge(user.id)):
        result, statements = count_queries(work)
        assert "error" not in result and flat(statements[0]) == lock_sql(user.id), statements


# ---------------------------------------------------------------- the seam (seam edits 1 and 2, decision 33)

def test_sign_seeds_nothing_before_the_test_database_is_built(monkeypatch):
    monkeypatch.setattr(conftest, "_database_up", False)
    sign(claims(sub="user_01EARLY"))
    assert users_named("user_01EARLY") == []


def test_sign_seeds_an_agreed_account_once_and_seed_false_signs_only():
    sign(claims(sub="user_01SEEDLESS"), seed=False)
    assert users_named("user_01SEEDLESS") == []
    sign(claims(sub="user_01SEEDED"))
    [user] = users_named("user_01SEEDED")
    assert consent.can_share(user.id) is True and user.provider == config.get_settings().auth_provider
    sign(claims(sub="user_01SEEDED"))
    assert [u.id for u in users_named("user_01SEEDED")] == [user.id] and len(events(user.id)) == 3


def test_sign_leaves_a_row_it_did_not_make_exactly_as_it_is(make_user):
    user = make_user(subject="user_01LEGACY", agreed=False)
    sign(claims(sub="user_01LEGACY"))
    assert events(user.id) == [] and consent.can_log(user.id) is False
    assert columns(user_row(user.id)) == columns(user)


def test_sign_seeds_nothing_for_no_subject_and_on_another_database():
    for payload in (claims(sub=None), claims(sub=""), claims(sub="   "), claims(sub=42)):
        sign(payload)
    with db.session_scope() as s:
        assert s.scalars(select(User)).all() == []
    elsewhere = TEST_DIR / "seed-elsewhere" / "none.db"
    config.use_settings(settings(database_url=f"sqlite:///{elsewhere.as_posix()}"))
    sign(claims(sub="user_01ELSEWHERE"))
    assert not elsewhere.parent.exists()  # no database file made
    config.use_settings(settings())
    assert users_named("user_01ELSEWHERE") == []


def test_make_user_returns_the_subjects_row_and_records_yeses_only_on_a_row_it_inserts(make_user):
    first = make_user(subject="user_01TWICE", agreed=False)
    again = make_user(subject="user_01TWICE", name="Not applied")
    assert again.id == first.id and again.name is None and events(first.id) == []
    fresh = make_user()
    assert consent.can_share(fresh.id) is True and make_user().id != fresh.id


def test_the_seeds_yes_dates_are_the_running_clock(make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    user = make_user()
    assert set(consent.state(user.id).values()) == {NOW} and consent.can_share(user.id) is True
