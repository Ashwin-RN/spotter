"""An average a day of what a food or a pill holds, by get_data: over the days amounts.by_day says count, of 1 name, and with what was
left out said. Every name and figure is made up, over the app's own MCP endpoint. No network; in-process clients only."""
from datetime import timedelta

import pytest

from app import db
from app.models import User
from app.services import amounts, things
from tests.test_areas_of_things import table
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import holds, send, take  # noqa: F401 - fixtures
from tests.test_totals_rest_on import totals
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

NAME = "Zorbium"


def on(back: int) -> str:
    return (DAY - timedelta(days=back)).isoformat()


def said(back: int) -> str:
    return f"{(DAY - timedelta(days=back)).day} Dec"


@pytest.fixture
def track(send):  # noqa: F811
    def one(follow=True, name: str = NAME) -> int:
        return ok(send(kind="thing", details={"name": name, "follow": follow, "unit": "mg"}))["id"]
    return one


@pytest.fixture
def eat(send):  # noqa: F811
    def one(back: int, amount=None, name: str = "Stew", source: str = "label") -> None:
        held = {} if amount is None else {"holds": holds(amount, source=source)}
        ok(send(kind="food", date=on(back), details={"entries": [{"description": name, "kcal": 300, **held}]}))
    return one


@pytest.fixture
def pills(take):  # noqa: F811
    def some(back: int, count: int, amount=None) -> None:
        ok(take("Zorb pill", count, holds=None if amount is None else holds(amount), more={"date": on(back)}))
    return some


@pytest.fixture
def ask(send):  # noqa: F811
    def one(names=NAME, asked=("per_day",), first: int = 6, last: int = 1, **more) -> dict:
        filters = {**({"name": names} if names else {}), **more.pop("filters", {})}
        return send("get_data", area="amounts", filters=filters, totals={"value": list(asked)},
                    **{"from_date": on(first), "to_date": on(last), **more})
    return one


@pytest.fixture
def three_days(track, pills, eat):
    """2 pills of 100 mg and a stew of 10 mg on 2 days, and 1 pill, a stew, and rice that says nothing, on a third."""
    track()
    for back, count in ((3, 2), (2, 2), (1, 1)):
        pills(back, count, 100 if back == 3 else None)
        eat(back, 10, f"Stew {back}")
    eat(1, name="Rice")


def by_the_rule(uid: int, food: bool, first: int = 6, last: int = 1) -> tuple:
    with db.new_session() as s:
        thing = things.named(s, uid, NAME, things.SUBSTANCE)
        return amounts.by_day(s, s.get(User, uid), thing, DAY - timedelta(days=first), DAY - timedelta(days=last), DAY, food=food).average()


def test_an_amount_a_day_is_the_figure_of_the_day_rule(send, three_days, ask):  # noqa: F811
    out = ok(ask())
    assert totals(out) == {"value_per_day": 210} and out["days_logged"] == 2
    assert by_the_rule(send.uid, True) == (210, 0, 2)
    assert f"value_per_day and days_logged leave out 1 day with an amount that is not known. It is {said(1)}." in out["note"]
    assert "may not be whole" not in out["note"]
    assert totals(ok(ask(asked=["avg", "per_day"]))) == {"value_avg": 88.3, "value_per_day": 210}


def test_a_month_and_any_of_its_names_give_the_same(send, three_days, ask, track):  # noqa: F811
    other = track(name="Zorb salt")
    ok(send("edit_entry", kind="thing", entry_id=other, revision=2, details={"same_as": NAME}))
    for name in (NAME, "zorbium", "zorb salt"):
        out = ok(ask(name, from_date="2026-12-01", to_date=on(1)))
        assert (totals(out), out["days_logged"], out["days_in_range"]) == ({"value_per_day": 210}, 2, DAY.day - 1), name


def test_a_pill_alone_is_averaged_over_its_own_days(send, track, pills, eat, ask):  # noqa: F811
    track("taken")
    for back, count in ((3, 2), (2, 2), (1, 1)):
        pills(back, count, 100 if back == 3 else None)
    eat(1, 40), eat(5, 40, "Soup")  # asked of pills alone, so a food that holds it is in no average, nor its day
    out = ok(ask())
    assert totals(out) == {"value_per_day": 167} and out["days_logged"] == 3 and "note" not in out
    assert by_the_rule(send.uid, False) == (pytest.approx(500 / 3), 0, 3)


def test_pills_alone_can_be_asked_for_of_what_is_tracked_in_food_too(send, three_days, ask):  # noqa: F811
    out = ok(ask(filters={"kind": "taken"}))
    assert totals(out) == {"value_per_day": 167} and out["days_logged"] == 3
    assert totals(ok(ask(filters={"kind": "food_entry"}))) == {"value_per_day": 10}


def test_an_amount_a_day_by_week_says_over_how_many_days(three_days, ask):
    [week] = [row for row in table(ok(ask(group_by=["week"]))) if row["days_logged"]]
    assert (week["days_logged"], week["value_per_day"]) == (2, 210)


def test_an_amount_a_day_is_of_1_name(send, three_days, ask):  # noqa: F811
    for more in ({"names": None}, {"names": None, "group_by": ["name"]}):
        no = ask(**more)
        assert no["message"] == "value is of more than one thing, so its per_day needs one of them."
        assert no["fix"].startswith("Filter on one name, as area things has it.")
    assert ok(ask(None, ["sum"], group_by=["name"]))


def test_a_day_of_nothing_eaten_counts_as_0_only_where_food_is_asked(send, track, pills, eat, ask):  # noqa: F811
    at = track()
    pills(3, 1, 100), eat(3, 20)
    ok(send(kind="day", details={"about": "food", "state": "nothing"}, date=on(2)))
    out = ok(ask())
    assert (totals(out), out["days_logged"]) == ({"value_per_day": 60}, 2) and by_the_rule(send.uid, True) == (60, 0, 2)
    ok(send("edit_entry", kind="thing", entry_id=at, revision=2, details={"follow": "taken"}))
    out = ok(ask())
    assert (totals(out), out["days_logged"]) == ({"value_per_day": 100}, 1)


def test_the_estimated_part_of_a_day_stands_beside_it(send, track, pills, eat, ask):  # noqa: F811
    track()
    pills(3, 1, 100), eat(3, 20, source="estimate"), pills(2, 1), eat(2, 10)
    assert totals(ok(ask())) == {"value_per_day": 115, "value_per_day_estimated": 10}
    assert by_the_rule(send.uid, True) == (115, 10, 2)


def test_a_sum_over_a_day_not_all_known_says_so(three_days, ask, eat):
    note = ok(ask(asked=["sum"]))["note"]
    assert f"Not every amount is known, so the figure is only of those that are: {said(1)}." in note
    eat(2, name="Soup")
    assert f"so the figure is only of those that are: {said(2)}, {said(1)}." in ok(ask(asked=["sum"]))["note"]
    assert "Not every amount" not in str(ok(ask(asked=["sum"], first=3, last=3)))


def test_a_day_of_food_that_may_not_be_whole_keeps_its_own_words(send, three_days, ask):  # noqa: F811
    ok(send(kind="day", details={"about": "food", "state": "partly"}, date=on(2)))
    note = ok(ask())["note"]
    assert f"value_per_day and days_logged leave out 1 day of food that may not be whole. It is {said(2)}." in note
    assert f"value_per_day and days_logged leave out 1 day with an amount that is not known. It is {said(1)}." in note
    assert f"Food may not be whole, so its figure is only what was logged: {said(2)} (" in ok(ask(asked=["sum"]))["note"]
    kcal = ok(send("get_data", area="food", totals={"kcal": ["per_day"]}, from_date=on(6), to_date=on(1)))
    assert kcal["note"] == f"kcal_per_day and days_logged leave out 1 day of food that may not be whole. It is {said(2)}."
    assert kcal["days_logged"] == 2


def test_today_is_in_no_average_until_it_is_over(send, track, pills, ask):  # noqa: F811
    track("taken")
    pills(1, 2, 100), pills(0, 1)
    out = ok(ask(last=0))
    assert (totals(out), out["days_logged"]) == ({"value_per_day": 200}, 1)
    assert "Today is not over yet: value_per_day and days_logged leave it out." in out["note"]
