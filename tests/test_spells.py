"""app/services/spells.py: what was going on and from when to when, from each of its sources (contract figures-phase-3, 3d).
Made-up records in the switched stores. No network, no clock but the test's."""
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import event as on_event

from app import around, db, memory_store, services, shape_store, shapes
from app.models import User
from app.services import day_facts, programs, routines, spells, targets
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, NOW, choose, ok, person  # noqa: F401 - fixtures

NEVER = re.compile(r"\b(because|caused?|causes|cost|helped|hurt|due to|effect|thanks to|worked)\b", re.I)  # rule A4
EVERY = (date(1900, 1, 1), date(2100, 1, 1))


def happened(uid, name, word, first, last=None, deleted=False) -> int:
    """A row of day_fact of shape event, as phase 3's 3a says one is kept."""
    with db.session_scope() as s:
        row = shape_store.MODELS[shapes.EVENT](
            user_id=uid, name=name, word=word, on_date=first, until=last, notes="", logged_by="claude", dedupe_key="made up",
            revision=1, created_at=NOW, updated_at=NOW, deleted_at=NOW if deleted else None)
        s.add(row)
        s.flush()
        return row.id


def note(uid, text, day, for_date=None, until=None, ended_on=None, state="active", deleted=False, kind="fact") -> int:
    with db.session_scope() as s:
        row = memory_store.MemoryNote(
            user_id=uid, revision=1, kind=kind, about='["word:body"]', lasts="until day" if until else "until changed", text=text, effective_on=day, for_date=for_date, until=until,
            state=state, ended_on=ended_on, source="chat", created_at=NOW, updated_at=NOW, deleted_at=NOW if deleted else None)
        s.add(row)
        s.flush()
        return row.id


@pytest.fixture
def clock(switched):
    """clock(n): the clock n days before DAY, for a program or a target set then."""
    def at(n=0):
        switched[1][0] = datetime(DAY.year, DAY.month, DAY.day, 12, tzinfo=timezone.utc) - timedelta(days=n)
    return at


def held(uid, first=EVERY[0], last=EVERY[1], page=False, source=None):
    with db.new_session() as s:
        return [x for x in spells.of(s, s.get(User, uid), first, last, page) if source in (None, x.source)]


def compared(uid):
    with db.new_session() as s:
        return spells.compared(s, s.get(User, uid))


def days_of(some):
    return [(x.said, x.first, x.last) for x in some]


# ================================================================ events

def test_an_event_is_read_from_its_row(person):
    ids = [happened(person, "ill", "flu", ago(40), ago(36)), happened(person, "race", "Lisbon", ago(30), ago(30)),
           happened(person, "away", "Lisbon", ago(29), ago(20)), happened(person, "block", None, ago(10)),
           happened(person, "race", "", DAY + timedelta(days=88), DAY + timedelta(days=88))]
    happened(person, "ill", "a cold", ago(15), ago(12), deleted=True)
    some = held(person)
    assert [(x.source, x.id) for x in some] == [("event", n) for n in ids]
    assert days_of(some) == [("Ill: flu", ago(40), ago(36)), ("Race: Lisbon", ago(30), ago(30)), ("Away: Lisbon", ago(29), ago(20)),
                             ("Block", ago(10), None), ("Race", date(2027, 3, 15), date(2027, 3, 15))]
    assert [x.ref for x in some] == [f"event-{n}" for n in ids]


def test_a_kind_of_event_is_called_what_its_row_in_shapes_calls_it(person, monkeypatch):
    happened(person, "ill", "flu", ago(4), ago(2))
    kind = shapes.Kind("ill", shapes.EVENT, "Illness", "an illness")
    monkeypatch.setattr(shapes, "KINDS", tuple(kind if k.name == "ill" else k for k in shapes.KINDS))
    assert days_of(held(person)) == [("Illness: flu", ago(4), ago(2))]


def test_a_race_and_a_trip_of_one_name_are_two_things_and_one_word_twice_is_one(person):
    happened(person, "race", "Lisbon", ago(30), ago(30))
    happened(person, "away", "Lisbon", ago(31), ago(20))
    happened(person, "ill", "Flu", ago(60), ago(58))
    happened(person, "ill", "flu ", ago(57), ago(55))
    assert [(t.said, t.first, t.last) for t in around.times(compared(person))] == [
        ("Ill: Flu", ago(60), ago(55)), ("Away: Lisbon", ago(31), ago(20)), ("Race: Lisbon", ago(30), ago(30))]


def test_only_what_touches_the_days_is_given(person):
    happened(person, "ill", "flu", ago(40), ago(36))
    happened(person, "routine", "nights", ago(90))  # no last day said: it goes on
    happened(person, "race", "10 km", ago(30), ago(30))
    names = [[x.word for x in held(person, ago(a), ago(b))] for a, b in (
        (100, 91), (95, 90), (50, 41), (50, 40), (36, 31), (35, 31), (31, 30), (5, 0))]
    assert names == [[], ["nights"], ["nights"], ["nights", "flu"], ["nights", "flu"], ["nights"], ["nights", "10 km"], ["nights"]]


# ================================================================ the program

def planned(uid, name, start, weeks):
    ok(programs.save_program(uid, {"name": name, "start_on": start.isoformat(), "blocks": [
        {"weeks": weeks, "days": [{"weekday": "monday", "routine": "Push"}]}]}, "claude"))


@pytest.fixture
def lifter(person, clock):
    ok(routines.save_routine(person, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 5}]}, "claude"))
    return person


def test_each_program_goes_from_its_start_to_the_next_ones_or_to_the_end_of_its_weeks(lifter, clock):
    for n, name, weeks in ((300, "Base", 8), (200, "Build", 12), (150, "Peak", 6), (20, "PPL", 8)):
        clock(n)
        planned(lifter, name, ago(n), weeks)
    clock()
    assert days_of(held(lifter)) == [("Program: Base", ago(300), ago(300 - 55)), ("Program: Build", ago(200), ago(151)),
                                     ("Program: Peak", ago(150), ago(150 - 41)), ("Program: PPL", ago(20), ago(20 - 55))]
    assert [x.ref for x in held(lifter)][-1] == f"program-{ago(20)}"


def test_a_program_changed_and_still_starting_that_day_is_one_as_it_was_last(lifter, clock):
    clock(100)
    planned(lifter, "Bild", ago(100), 4)
    clock(98)
    planned(lifter, "Build", ago(100), 6)
    clock(90)
    planned(lifter, "Build", ago(100), 8)
    clock()
    assert days_of(held(lifter)) == [("Program: Build", ago(100), ago(100 - 55))]


def test_a_program_replaced_by_its_first_day_was_never_on(lifter, clock):
    clock(100)
    planned(lifter, "Build", ago(100), 12)
    clock(60)
    planned(lifter, "Peak", ago(50), 4)
    clock(55)
    planned(lifter, "Strength", ago(40), 4)
    clock(40)
    planned(lifter, "Speed", ago(40), 4)  # put in its place on the day it was to begin
    clock()
    assert days_of(held(lifter)) == [("Program: Build", ago(100), ago(41)), ("Program: Speed", ago(40), ago(13))]


def test_a_program_that_was_deleted_is_none_and_those_before_it_stay(lifter, clock):
    clock(100)
    planned(lifter, "Build", ago(100), 4)
    clock(20)
    planned(lifter, "Peak", ago(20), 4)
    clock()
    with db.session_scope() as s:
        row = s.query(spells.PlanProgram).one()
        row.deleted_at = NOW
    assert days_of(held(lifter)) == [("Program: Build", ago(100), ago(73))]


# ================================================================ targets

def aim(uid, clock, n, **values):
    clock(n)
    with db.session_scope() as s:
        user = s.get(User, uid)
        targets.changed(s, user, values)
        for name, value in values.items():
            setattr(user, name, value)
    clock()


def test_a_target_goes_from_the_day_it_was_set_to_the_next_change(person, clock):
    aim(person, clock, 90, protein_target_g=120, calorie_target_kcal=2400)
    aim(person, clock, 60, protein_target_g=150)
    aim(person, clock, 30, protein_target_g=None)
    aim(person, clock, 10, target_sessions_per_week=1, target_cardio_minutes_per_week=150)
    assert days_of(held(person)) == [
        ("Protein target: 120 g", ago(90), ago(61)), ("Calorie target: 2,400 kcal", ago(90), None),
        ("Protein target: 150 g", ago(60), ago(31)), ("Protein target: none", ago(30), None),
        ("Cardio target: 150 min a week", ago(10), None), ("Workout target: 1 workout a week", ago(10), None)]


def test_a_value_whose_first_day_nobody_knows_is_no_spell_and_one_put_back_the_same_day_is_none(person, clock):
    with db.session_scope() as s:
        s.get(User, person).protein_target_g = 100
    assert held(person) == []  # it never changed, so nobody knows since when
    aim(person, clock, 20, protein_target_g=130)
    aim(person, clock, 20, protein_target_g=100)
    assert held(person) == []
    aim(person, clock, 5, protein_target_g=130)
    assert days_of(held(person)) == [("Protein target: 130 g", ago(5), None)]


# ================================================================ time off

def trained(diary, days_):
    for n in days_:
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()


def off(uid):
    return [(ago(0) - x.first, x.last and ago(0) - x.last) for x in held(uid, source="off")]


@pytest.mark.parametrize("on, expected", [
    ([], []), ([3], []), (range(1, 60, 2), []),
    ([*range(1, 20, 2), *range(26, 60, 2)], []),            # 6 days with none
    ([*range(1, 20, 2), *range(27, 60, 2)], [(26, 20)]),    # 7 days with none
    (range(1, 90, 7), []),                                  # once a week: 6 days between are usual
    ([1, 8, 15, 29, 36, 43], [(28, 16)]),                   # and 13 are over twice that
    ([1, 8, 15, 28, 35, 42], []),                           # 12 are not
    ([*range(1, 9), *range(30, 40), *range(60, 70)], [(59, 40), (29, 9)])])
def test_a_time_off_is_7_days_or_more_and_over_twice_the_usual_gap(diary, on, expected):
    trained(diary, on)
    assert off(diary.uid) == [(timedelta(a), timedelta(b)) for a, b in expected]


def test_the_time_off_that_goes_on_now_has_no_last_day(diary):
    trained(diary, range(8, 60, 2))
    assert days_of(held(diary.uid)) == [("No training logged", ago(7), None)]
    trained(diary, [0])
    assert days_of(held(diary.uid)) == [("No training logged", ago(7), ago(1))]


def test_a_day_said_to_be_trained_is_training_and_a_day_said_to_be_rest_is_not(diary):
    trained(diary, [*range(1, 20, 2), *range(33, 60, 2)])
    said = {n: ok(day_facts.log_day(diary.uid, {"state": "rest", "date": ago(n).isoformat()}, "claude")) for n in range(21, 32)}
    assert off(diary.uid) == [(timedelta(32), timedelta(20))]
    ok(services.edit_entry(diary.uid, "day", said[26]["id"], {"state": "trained", "revision": 1}, "claude"))
    assert off(diary.uid) == []


def test_any_training_counts_and_food_does_not(diary):
    trained(diary, [*range(1, 20, 2), *range(33, 60, 2)])
    for n in range(20, 33):
        diary.eat(ago(n), 2000)
    diary.save()
    assert off(diary.uid) == [(timedelta(32), timedelta(20))]
    diary.cardio(ago(27), "Outdoor Run", 30)
    diary.climb(ago(24), "V3")
    diary.save()
    assert off(diary.uid) == []


# ================================================================ private notes

SECRET = "Left shoulder sore, do not tell"


@pytest.mark.parametrize("keep, share, page, given", [
    (False, False, True, False), (False, False, False, False), (True, False, True, True), (True, False, False, False),
    (True, True, True, True), (True, True, False, True), (None, None, True, True), (None, None, False, True)])
def test_who_is_given_a_private_note(person, keep, share, page, given):
    if keep is not None:  # with no choice made, notes are kept and shared from the day of joining (first-chat.md, A10)
        choose(person, keep, share)
    note(person, SECRET, ago(20), until=ago(10))
    assert days_of(held(person, page=page)) == ([(SECRET, ago(20), ago(10))] if given else [])
    assert compared(person) == []  # and in no comparison, whoever asks


@pytest.mark.parametrize("keep, share, given", [(False, False, False), (True, False, False), (True, True, True), (None, None, True)])
def test_what_somebody_tries_is_compared_only_when_notes_are_kept_and_shared(person, keep, share, given):
    """one-read.md, F2: from its day to its end, and drawn on no chart."""
    if keep is not None:
        choose(person, keep, share)
    note(person, "Creatine", ago(20), ended_on=ago(10), state="resolved", kind="trying")
    assert [(x.source, x.first, x.last) for x in compared(person)] == ([("trying", ago(20), ago(10))] if given else [])
    assert held(person) == held(person, page=True) == []


def test_a_note_turned_private_again_is_given_no_more(person):
    choose(person, True, True)
    note(person, SECRET, ago(20), until=ago(10))
    assert len(held(person)) == 1
    choose(person, True, False)
    assert held(person) == [] and len(held(person, page=True)) == 1


def test_a_note_is_drawn_on_the_day_or_to_the_end_it_carries(person):
    choose(person, True, True)
    note(person, "No day", ago(50))
    note(person, "A day", ago(50), for_date=ago(40))
    note(person, "An end", ago(30), until=ago(20))
    note(person, "Ended sooner", ago(30), until=ago(10), ended_on=ago(15), state="resolved")
    note(person, "Called off", ago(30), for_date=ago(5), ended_on=ago(9), state="cancelled")
    note(person, "Deleted", ago(30), until=ago(20), deleted=True)
    assert days_of(held(person, page=True)) == [
        ("A day", ago(40), ago(40)), ("An end", ago(30), ago(20)), ("Ended sooner", ago(30), ago(15))]


def test_a_note_and_an_event_that_touch_are_two(person):
    choose(person, True, True)
    note(person, "flu", ago(20), until=ago(10))
    happened(person, "ill", "flu", ago(20), ago(10))
    assert days_of(held(person)) == [("Ill: flu", ago(20), ago(10)), ("flu", ago(20), ago(10))]
    assert days_of(compared(person)) == [("Ill: flu", ago(20), ago(10))]


# ================================================================ whose, how many reads, and the table

def everything(uid, diary, clock, more=1):
    """A spell of every source, some of them more times over."""
    choose(uid, True, True)
    ok(routines.save_routine(uid, {"name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 5}]}, "claude"))
    for n in range(more):
        happened(uid, "ill", f"flu {n}", ago(300 + 9 * n), ago(297 + 9 * n))
        note(uid, f"{SECRET} {n}", ago(200), until=ago(190))
        note(uid, f"Creatine {n}", ago(250 + n), kind="trying")
        aim(uid, clock, 300 - n, protein_target_g=100 + n)
        clock(300 - 2 * n)
        planned(uid, f"Block {n}", ago(300 - 2 * n), 4)
    clock()
    for n in range(0, 20 * more, 20):
        trained(diary, range(n + 10, n + 20))


def test_no_source_gives_one_person_what_is_another_ones(person, clock, make_user):
    other = make_user(time_zone="UTC").id
    everything(person, Diary(person), clock)
    # Of one-read.md, F2: what somebody tries is compared and not drawn, as a private note is drawn and not compared.
    drawn, taken = ({x.source for x in some} for some in (held(person, page=True), compared(person)))
    assert drawn == {name for name, source in spells.SOURCES.items() if source.drawn} == set(spells.SOURCES) - {"trying"}
    assert taken == {name for name, source in spells.SOURCES.items() if source.compared} == set(spells.SOURCES) - {"note"}
    assert held(other) == held(other, page=True) == compared(other) == []
    mine = happened(other, "ill", "cold", ago(300), ago(297))
    assert [x.id for x in held(other)] == [mine] and mine not in [x.id for x in held(person, source="event")]


def reads(uid, page=True):
    with db.new_session() as s:
        user, seen = s.get(User, uid), []
        engine = s.get_bind()

        def count(conn, cursor, statement, *more):
            seen.append(statement)
        on_event.listen(engine, "before_cursor_execute", count)
        try:
            found = spells.of(s, user, *EVERY, page)
            once = len(seen)
            spells.of(s, user, ago(100), ago(0), page), spells.compared(s, user)
        finally:
            on_event.remove(engine, "before_cursor_execute", count)
        return len(found), once, len(seen)


def test_the_reads_are_as_few_however_many_spells_there_are(person, clock, make_user):
    many = make_user(time_zone="UTC").id
    everything(person, Diary(person), clock)
    everything(many, Diary(many), clock, more=20)
    (few, once, _), (lots, as_many, _) = reads(person), reads(many)
    assert few < 10 and lots > 80
    assert once == as_many <= 9
    # Asked again in one answer, nothing drawn is read once more. What is compared has one source of its own, what they try
    # (one-read.md, F2): the choices and the notes, 2 reads, with 1 such note or with 20.
    assert [reads(uid, page=False)[1:] for uid in (person, many)] == [(as_many, as_many + 2)] * 2


def test_a_source_is_one_row(person, monkeypatch):
    moon = spells.Spell("moon", 7, ago(9), ago(8), "Moon", "full")
    monkeypatch.setitem(spells.SOURCES, "moon", spells.Source(lambda s, user, today, page: [moon]))
    assert held(person) == compared(person) == [moon] and moon.ref == "moon-7"


def test_a_spell_is_found_by_the_words_a_person_has_for_it(person):
    ids = [happened(person, "ill", "Flu", ago(300), ago(297)), happened(person, "ill", "flu", ago(40), ago(37)),
           happened(person, "ill", "a cold", ago(20), ago(17)), happened(person, "block", "build", ago(60), ago(30))]
    every = compared(person)

    def found(text):
        return [x.id for x in spells.named(every, text, today=DAY)]
    assert found("flu") == found("FLU") == [ids[1], ids[0]]
    assert found("ill") == [ids[2], ids[1], ids[0]] and found("ill flu") == [ids[1], ids[0]]
    assert found("Builds") == [ids[3]] and found("measles") == found("") == []
    assert spells.back(every, f"event-{ids[2]}").word == "a cold" and spells.back(every, "event-999") is None


def test_a_link_never_holds_the_persons_words_and_no_label_gives_a_reason(person, clock):
    everything(person, Diary(person), clock)
    for x in (*held(person, page=True), *compared(person)):
        assert re.fullmatch(r"[a-z]+-[a-z0-9-]+", x.ref) and not re.search("flu|shoulder|creatine", x.ref)
        assert not NEVER.search(x.label)


def test_the_days_are_the_persons_own(make_user, switched):
    """At noon UTC on the 17th it is the 18th in Kiritimati, so a target set then is set on the 18th and is over no sooner."""
    uid = make_user(time_zone="Pacific/Kiritimati").id
    with db.session_scope() as s:
        user = s.get(User, uid)
        targets.changed(s, user, {"protein_target_g": 150})
        user.protein_target_g = 150
    happened(uid, "ill", "flu", DAY, DAY)
    assert days_of(held(uid)) == [("Ill: flu", DAY, DAY), ("Protein target: 150 g", DAY + timedelta(days=1), None)]
