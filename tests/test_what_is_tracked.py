"""What a person tracks, and with which figures (app/services/tracking.py): each row with its 7 days, and the names that are kept and not
tracked. Every name and figure is made up. Through the MCP endpoint, no network; the clock is frozen and moved a minute a call."""
from app import db
from app.models import User
from app.services import log, memory, read_cards, set_goal, things, tracking
from tests.test_a_pill_on_a_card import aim, one, taken
from tests.test_cards import ago, chat, food, weigh  # noqa: F401 - chat is a fixture
from tests.test_places import part
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_routines import statements_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def of(uid: int) -> tracking.Tracked:
    with db.new_session() as s:
        return tracking.shown(s, s.get(User, uid), DAY)


def rows(uid: int) -> dict[str, tracking.Row]:
    return {row.name: row for row in of(uid).shown}


def figures(row: tracking.Row) -> list:
    """Its 7 days: None where nothing is logged, else the figure, "?" where nobody knows it."""
    return [None if not day.held.of else "?" if day.held.value is None else day.held.value for day in row.days]


def track(chat, name="Zorbium", follow="taken", unit="mg") -> None:
    chat.send(kind="thing", details={"name": name, "follow": follow, "unit": unit})
    assert "error" not in chat.said, chat.said


def test_what_is_tracked_says_the_same_figure_as_the_card_and_the_chat(chat):
    track(chat, follow=True)
    aim(chat, n=9, low="400 mg")
    for n, count in ((2, 3), (0, 2)):
        chat.send(**food(("Stew", 300, {"holds": [one("Zorbium", 10.5, source="estimate")]}), n=n))
        chat.send(**taken("Zorb pill", count, holds=[one("Zorbium", 100)], n=n))
    row = rows(chat.uid)["Zorbium"]
    assert figures(row) == [None, None, None, None, 310.5, None, 210.5]
    assert (row.goal, row.aim, row.less, row.counts) == ("At least 400 mg a day", 400, False, "Food and pills")
    card = read_cards.of(chat.uid, "get_log", log.get_log_page(chat.uid, climbs=True), None, True)["card"]
    [on_card] = [one_["day"] for part_ in card["parts"] for one_ in [*part_["compared"], *(part_.get("picture") or {}).get("rows", [])]
                 if one_["name"] == "Zorbium" and "day" in one_]
    assert (on_card["words"], on_card["value"], on_card["estimated"]) == (row.now["words"], row.now["value"], row.now["estimated"])
    chat.send("get_data", area="amounts", filters={"name": "Zorbium"}, totals={"value": ["sum"]}, from_date=ago(0), to_date=ago(0))
    said = dict(zip(chat.said["totals"]["columns"], chat.said["totals"]["values"]))
    assert row.now["words"] == f"{said['value_sum']} mg" and said["value_sum_estimated"] == row.now["estimated"]  # each rounded as it is printed


def test_a_day_with_nothing_is_not_a_0(chat):
    track(chat)
    chat.send(**taken("Zorb pill", holds=[one("Zorbium", 100)], n=3))
    chat.send(**taken("Quell", holds=[one("Zorbium", None)], n=3))
    chat.send(**taken("Quell", holds=[one("Zorbium", None)], n=1))
    chat.send(**taken("Sauna", form=None, n=2))
    row = rows(chat.uid)["Zorbium"]
    assert figures(row) == [None, None, None, 100, None, "?", None]
    assert [day.torn for day in row.days] == [False, False, False, True, False, True, False] and row.now is None
    assert row.days[-1].held.value is None  # and not 0


def test_a_day_they_said_they_ate_nothing_on_is_a_0(chat):
    chat.send(**food(("Stew", 300, {}), n=2))
    chat.send(kind="day", date=ago(1), details={"about": "food", "state": "nothing"})
    assert "error" not in chat.said, chat.said
    assert figures(rows(chat.uid)["Calories"]) == [None, None, None, None, 300, 0, None]


def test_the_reads_do_not_grow_with_the_number_of_things(chat):
    def reads() -> int:
        return len(statements_of(lambda: of(chat.uid))[1])

    def thing(n: int) -> None:
        track(chat, f"Zorb {n}", True)
        track(chat, f"Quell {n}", False)
        ok(set_goal(chat.uid, {"amount_of": f"Zorb {n}", "low": "400 mg"}, "claude"))
        chat.send(**taken(f"Pill {n}", holds=[one(f"Zorb {n}", 100), one(f"Quell {n}", 5)]))
        chat.send(kind="thing", details={"name": f"Sauna {n}", "follow": True})
        chat.send(**taken(f"Sauna {n}", form=None))
    thing(0)
    before = reads()
    for n in range(1, 9):
        thing(n)
    out = of(chat.uid)
    assert len([row for row in out.shown if row.name.startswith("Zorb")]) == 9 and len(out.kept) == 9
    assert reads() == before


def test_a_joined_name_has_no_row(chat):
    track(chat)
    track(chat, "Zorb salt")
    chat.send(**taken("Zorb pill", holds=[one("Zorb salt", 100)]))
    with db.session_scope() as s:
        salt, kept = (things.named(s, chat.uid, name, things.SUBSTANCE) for name in ("Zorb salt", "Zorbium"))
        assert things.join(s, salt, kept, "claude")[1] is None
    held = of(chat.uid)
    assert [(row.name, figures(row)[-1]) for row in held.shown] == [("Zorbium", 100)] and held.kept == ()


def test_a_deleted_thing_has_no_row_and_one_that_is_not_tracked_is_named_as_kept(chat):
    track(chat), track(chat, "Quell", False), track(chat, "Yorbine")
    with db.session_scope() as s:
        assert things.delete(s, things.named(s, chat.uid, "Yorbine", things.SUBSTANCE), "claude")[1] is None
    held = of(chat.uid)
    assert ([row.name for row in held.shown], held.kept) == (["Zorbium"], ("Quell",))


def test_what_they_never_want_to_hear_of_stays_on_their_own_page(chat):
    chat.send(**food(("Stew", 300, {"protein_g": 20})))
    chat.send(**weigh(80))
    assert set(rows(chat.uid)) == {"Calories", "Protein", "Body weight"}
    ok(memory.save(chat.uid, {"text": "Never bring up calories or my weight", "kind": "limit", "about": ["food"], "date": ago(0), "lasts": "until changed",
                              "unsaid": ["calories", "weight"]}, "web"))
    assert set(rows(chat.uid)) == {"Calories", "Protein", "Body weight"}


def test_a_reading_is_the_last_there_is_however_long_ago_and_a_target_stands_on_top(chat):
    chat.send(**weigh(80, n=20))
    chat.send(**taken("Sauna", form=None, n=1))
    chat.send(kind="thing", details={"name": "Yoga mat", "follow": True})
    chat.send(**food(("Stew", 300, {})))
    ok(set_goal(chat.uid, {"amount_of": "calories", "high": 2000}, "claude"))
    held = rows(chat.uid)
    weight = held["Body weight"]
    assert (weight.now["words"], weight.since.isoformat(), weight.reading, figures(weight)) == ("80 kg", ago(20), True, [None] * 7)
    assert next(iter(held)) == "Calories" and held["Calories"].goal == "At most 2,000 kcal a day"


def test_a_target_of_a_week_says_the_days_since_monday(chat):
    track(chat, "Yorbine", unit="units")
    ok(set_goal(chat.uid, {"amount_of": "Yorbine", "high": "14 units a week"}, "claude"))
    for n in range(7):
        chat.send(**taken("Yorb", holds=[one("Yorbine", 2, "units")], n=n))
    row = rows(chat.uid)["Yorbine"]
    since = DAY.weekday() + 1
    assert (row.week.value, row.now["words"], row.goal, row.less) == (2 * since, f"{2 * since} units", "At most 14 units a week", True)


def test_nothing_of_another_person_is_in_it(chat, make_user):
    track(chat)
    held = of(make_user(time_zone="UTC").id)
    assert held == ((), ())
