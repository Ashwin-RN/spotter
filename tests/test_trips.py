"""How many times each page and each call asks the database, on one made-up account of a year, with the day fixed. A count of statements
is the same on every run, so it is the pass mark: a time is not. Synthetic data, no network.

Each of MOST is the most a page or a call may take. One that takes fewer passes, and its number here is then brought down. One that
takes more is said with its count and what it asked again in the same words and values."""
from collections import Counter
from contextlib import contextmanager

import pytest
from sqlalchemy import event, func, select

from app import db
from app.fitness_store import FoodLog
from app.models import Exercise
from app.services import common
from tests.conftest import rpc
from tests.test_cards import Chat, ago, food
from tests.test_pieces_areas import Diary
from tests.test_places import aim, water
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

WEEK = {"from_date": ago(6), "to_date": ago(0)}
PAGES = {"today": "/today", "a past day": f"/day/{ago(9)}", "progress": "/progress", "a lift": "/progress/back-squat", "goals": "/goals",
         "routines": "/routines", "settings": "/settings"}
CALLS = {
    "whoami": ("whoami", {}),
    "read_log, 1 day": ("read_log", {"date": ago(0)}),
    "read_log, 7 days": ("read_log", {"days": 7}),
    "read_log, 14 days": ("read_log", {"days": 14}),
    "get_figures, a lift": ("get_figures", {"show": ["lift:back-squat"]}),
    "get_figures, everything": ("get_figures", {"show": ["trends"]}),
    "get_figures, goals": ("get_figures", {"show": ["goals"]}),
    "get_figures, a question": ("get_figures", {"question": "How is my squat, and my food?"}),
    "get_figures, what to train": ("get_figures", {"question": "What should I train today?"}),
    "get_data": ("get_data", {"area": "food", **WEEK}),
    "write_log, a lift": ("write_log", {"items": [{"kind": "lifts", "parts": [{"movement": "squat", "weight_kg": 120, "reps": 5}] * 3}]}),
    "write_log, a food": ("write_log", {"items": [food(("Rice", 333, {}))]}),
}


class Counted:
    """statements: each with its values. sessions: how often a connection was taken. most: how many were out at once."""

    def __init__(self):
        self.statements, self.sessions, self.out, self.most = [], 0, 0, 0

    @property
    def again(self) -> Counter:
        return Counter({one: n - 1 for one, n in Counter(self.statements).items() if n > 1 and not one[0].startswith(("SAVEPOINT", "RELEASE"))})


@contextmanager
def counted():
    out, engine = Counted(), db.get_engine()

    def asked(conn, cursor, statement, values, context, many):
        out.statements.append((statement, repr(values)))

    def taken(*_):
        out.sessions, out.out = out.sessions + 1, out.out + 1
        out.most = max(out.most, out.out)

    def back(*_):
        out.out -= 1
    event.listen(engine, "before_cursor_execute", asked)
    event.listen(engine, "checkout", taken)
    event.listen(engine, "checkin", back)
    try:
        yield out
    finally:
        event.remove(engine, "before_cursor_execute", asked)
        event.remove(engine, "checkout", taken)
        event.remove(engine, "checkin", back)


@pytest.fixture
def person(site):  # noqa: F811
    """A year: 4 workouts a week of 2 lifts, 2 runs, 3 foods and 1 weigh-in a day, steps, water, a mineral they track, targets and a goal."""
    chat = Chat(site)
    diary = Diary(chat.uid)
    for n in range(365):
        on = DAY.fromisoformat(ago(n))
        for meal, kcal in (("breakfast", 400), ("lunch", 700), ("dinner", 800 + n % 7 * 10)):
            diary.eat(on, kcal, meal=meal, protein=30)
        diary.weigh(on, 80 + n % 5 / 10), diary.measure(on, "steps", 8_000 + n % 9 * 100)
        if n % 7 in (0, 2, 4, 5):
            weight = 120 - n // 28 * 2.5
            diary.lift(on, *[("Back Squat", weight, 5)] * 3, *[("Bench Press", weight - 30, 5)] * 3)
        elif n % 7 in (1, 3):
            diary.cardio(on, "Outdoor Run", 30, 5)
    diary.save()
    for thing, value in (("food", 2200), ("protein", 130), ("steps", 8_000)):
        aim(chat, thing, value)
    for sent in (water(500), {"kind": "thing", "details": {"name": "Zorbium", "follow": True, "unit": "mg"}},
                 food(("Stew", 300, {"holds": [{"name": "Zorbium", "amount": 10, "unit": "mg", "from": "label"}]}), n=3)):
        chat.send(**sent)
        ok(chat.said)
    chat.send("set_goal", kind="lift", exercise="Back Squat", target_value=150, target_date=ago(-90))
    ok(chat.said)
    chat.send("save_routine", name="Legs", lifts=[{"exercise": "Back Squat", "sets": 3, "reps": 5}])
    ok(chat.said)
    return chat


def open_page(chat, name) -> None:
    answer = chat.client.get(PAGES[name], follow_redirects=True)
    assert answer.status_code == 200 and "Sign in" not in answer.text, (name, str(answer.url))


def send(chat, name) -> dict:
    function, sent = CALLS[name]
    answer = rpc(chat.client, "tools/call", {"name": function, "arguments": sent}, token=chat.token).json()["result"]
    assert not answer.get("isError"), (name, answer["content"])
    return answer


def trips(chat, name) -> Counted:
    """Of one page or call, after one that is not counted: what is kept for the whole process is read then."""
    ask = open_page if name in PAGES else send
    ask(chat, name)
    chat.clock[0] += chat.clock[0].resolution * 60_000_000
    with counted() as out:
        ask(chat, name)
    return out


MOST = {
    "today": 75,
    "a past day": 53,
    "progress": 62,
    "a lift": 21,
    "goals": 38,
    "routines": 8,
    "settings": 8,
    "whoami": 36,
    "read_log, 1 day": 92,
    "read_log, 7 days": 93,
    "read_log, 14 days": 93,
    "get_figures, a lift": 52,
    "get_figures, everything": 95,
    "get_figures, goals": 56,
    "get_figures, a question": 128,
    "get_figures, what to train": 162,
    "get_data": 34,
    "write_log, a lift": 93,
    "write_log, a food": 57,
}


def test_no_page_and_no_call_asks_more_than_its_most(person):
    held = {name: trips(person, name) for name in (*PAGES, *CALLS)}
    assert {name: (len(one.statements), one.again.most_common(3)) for name, one in held.items() if len(one.statements) > MOST[name]} == {}


def test_no_page_and_no_read_holds_2_connections(person):
    """Each call has 1 of the pool's (common.app_slots): a second one at once, with every call waiting for its own, would stop them all."""
    held = {name: trips(person, name).most for name in (*PAGES, *(name for name in CALLS if not name.startswith("write_log")))}
    assert set(held.values()) == {1}, held


def test_what_is_read_together_is_one_session_that_asks_nothing_twice(person):
    def named(s, name):
        return s.scalars(select(Exercise.id).where(Exercise.name == name)).all()
    with counted() as out, db.reading() as s:
        begun = len(out.statements)
        first = named(s, "Back Squat")
        with db.reading() as again:
            assert again is s and named(again, "Back Squat") == first
        assert len(out.statements) == begun + 1
        assert named(s, "Bench Press") != first and len(out.statements) == begun + 2


def test_a_write_is_never_hidden_by_what_was_read_before_it(person):
    def eaten():
        with db.reading() as s:
            asked = select(func.sum(FoodLog.kcal)).where(FoodLog.user_id == person.uid)
            assert s.scalar(asked) == s.scalar(asked)
            return s.scalar(asked)
    before = eaten()
    person.send(**food(("Rice", 333, {})))
    assert eaten() == before + 333
    with db.reading() as s, pytest.raises(RuntimeError, match="A write through a read"):
        common.lock_user(s, person.uid)


def test_a_session_that_may_write_asks_every_time(person):
    with counted() as out, db.new_session() as s:
        for _ in range(2):
            s.scalar(select(func.count(Exercise.id)))
    assert sum(out.again.values()) == 1
