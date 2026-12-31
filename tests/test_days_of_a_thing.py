"""Which days count for a thing, and what they come to (amounts.by_day). Every person, thing and figure is made up, and every sum and
average is worked out by hand beside it. TODAY is a Sunday, so the 7 days before it are Sunday to Saturday."""
from datetime import timedelta

import pytest

from app import day_rules, shape_store, shapes
from app.models import User
from app.services import amounts, days, things
from app.services.amounts import Told
from app.services.things import SUBSTANCE
from app.whole import Sum
from tests.test_amounts import TODAY, _entry, food, me, pill, s, taken, wrote  # noqa: F401 - fixtures among them

FIRST, LAST = TODAY - timedelta(days=7), TODAY - timedelta(days=1)
WEEK = [FIRST + timedelta(days=n) for n in range(7)]


def zorbium(value: float | None, source: str = "label") -> list[Told]:
    return [Told("Zorbium", source, value, "mg")]


def log(s, row, told) -> None:
    wrote(amounts.first(s, row, told))


def say(s, user, on, word: str) -> None:
    """What the person said of a day's food."""
    _entry(s, shape_store.MODELS[shapes.DAY], user, on, name=days.FOOD, word=word)


def read(s, user, *, food: bool, last=LAST) -> amounts.ByDay:
    s.info.pop("data_reads", None)  # each answer opens a session of its own
    return amounts.by_day(s, user, things.find(s, user.id, "Zorbium", SUBSTANCE), FIRST, last, TODAY, food=food)


def test_a_day_is_whole_for_a_thing_by_what_counts(s, me):  # noqa: F811 - fixtures
    # A pill on 7 of 7 days, 100 each: 700 over 7.
    for on in WEEK:
        log(s, taken(s, me, on=on), zorbium(100))
    held = read(s, me, food=False)
    assert held.average() == (100, 0, 7) and held.counted.left == {}
    # Food counts too. 2 meals a day of 10 and 5, and on the last day one meal is not known: 6 days of 115, and 1 left out.
    for on in WEEK:
        log(s, food(s, me, on=on), zorbium(10))
        log(s, food(s, me, on=on), zorbium(5) if on != LAST else zorbium(None))
    held = read(s, me, food=True)
    assert held.average() == (115, 0, 6) and held.counted.left == {LAST: amounts.NOT_ALL_KNOWN}
    assert held.sums[LAST] == (Sum(110, 0, 1, 3), 0)
    assert read(s, me, food=False).average() == (100, 0, 7)  # from pills alone the meal changes nothing


def test_a_pill_on_3_of_7_days_is_averaged_over_3_and_the_others_are_never_0(s, me):  # noqa: F811 - fixtures
    for on, value in zip(WEEK[::3], (100, 100, 130)):
        log(s, taken(s, me, on=on), zorbium(value, "estimate" if value == 130 else "label"))
    held = read(s, me, food=False)
    assert held.average() == (110, pytest.approx(130 / 3), 3)  # 330 over 3, of which 130 is an estimate
    assert [*held.sums] == WEEK[::3] and held.counted == days.Counted()


def test_a_day_with_a_pill_of_unknown_strength_is_left_out(s, me):  # noqa: F811 - fixtures
    for on in WEEK[:3]:
        log(s, taken(s, me, on=on), zorbium(100))
    log(s, taken(s, me, 2, on=WEEK[1]), zorbium(None))  # beside a known one
    log(s, taken(s, me, 2, on=WEEK[4]), zorbium(None))  # alone
    held = read(s, me, food=False)
    assert held.average() == (100, 0, 2) and held.counted.left == dict.fromkeys((WEEK[1], WEEK[4]), amounts.NOT_ALL_KNOWN)
    assert held.sums[WEEK[4]].held == Sum(None, 0, 1, 1)
    assert days.without(held.counted.left) == "2 days that may not be whole"


def test_a_food_that_says_nothing_of_a_thing_has_no_figure_for_it(s, me):  # noqa: F811 - fixtures
    for on in WEEK[:2]:
        log(s, food(s, me, on=on), zorbium(10))
    food(s, me, on=WEEK[1]), food(s, me, on=WEEK[2])
    held = read(s, me, food=True)
    assert held.average() == (10, 0, 1) and held.counted.left == dict.fromkeys(WEEK[1:3], amounts.NOT_ALL_KNOWN)
    assert held.sums[WEEK[1]] == (Sum(10, 0, 0, 1), 1) and held.sums[WEEK[2]] == (Sum(), 1)


def test_with_food_a_day_is_whole_only_where_its_food_is(s, me):  # noqa: F811 - fixtures
    for on in WEEK[:3]:
        log(s, food(s, me, on=on), zorbium(10))
    log(s, taken(s, me, on=WEEK[3]), zorbium(100))  # a pill, and no food logged
    log(s, taken(s, me, on=WEEK[4]), zorbium(100))  # a pill, on a day of nothing eaten
    say(s, me, WEEK[1], day_rules.PART)
    say(s, me, WEEK[4], day_rules.NOTHING)
    say(s, me, WEEK[5], day_rules.NOTHING)
    held = read(s, me, food=True)
    assert held.counted.left == {WEEK[1]: day_rules.WHY[day_rules.PART], WEEK[3]: day_rules.NONE_LOGGED}
    assert held.average() == (30, 0, 4)  # 10, 10, 100 and the 0 of a day of nothing eaten: 120 over 4
    assert read(s, me, food=False).average() == (100, 0, 2)  # the word on food is nothing to a pill


@pytest.mark.parametrize("counts", [False, True])
def test_today_is_in_no_average_while_it_is_not_over(s, me, counts):  # noqa: F811 - fixtures
    for on in (LAST, TODAY, TODAY + timedelta(days=1)):  # one dated ahead is today's
        log(s, food(s, me, on=on), zorbium(10))
        log(s, taken(s, me, on=on), zorbium(None if on == TODAY else 100))
    held = read(s, me, food=counts, last=TODAY)
    assert held.counted.left == {TODAY: day_rules.NOT_OVER} and held.average() == (110 if counts else 100, 0, 1)
    assert [*held.sums] == [LAST, TODAY] and held.sums[TODAY].held.of == (4 if counts else 2)


def test_a_pill_today_with_no_food_yet_waits_for_the_day_to_be_over(s, me):  # noqa: F811 - fixtures
    log(s, taken(s, me), zorbium(100))
    assert read(s, me, food=True, last=TODAY).counted.left == {TODAY: day_rules.NOT_OVER}


def test_no_day_that_counts_has_no_average_and_never_0(s, me):  # noqa: F811 - fixtures
    things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")
    for counts in (False, True):
        held = read(s, me, food=counts)
        assert held == ({}, days.Counted()) and held.average() == (None, 0, 0)


def test_what_is_joined_is_one_and_another_thing_is_not_in_it(s, me, make_user):  # noqa: F811 - fixtures
    other = s.get(User, make_user().id)
    log(s, taken(s, me, on=FIRST), [*zorbium(100), Told("Quell", "label", 7, "mg")])
    log(s, taken(s, me, on=FIRST), [Told("Zorb", "label", 5, "mg"), Told("Plim", "none", unit="mg")])
    log(s, taken(s, other, on=FIRST), zorbium(1_000))
    zorb, whole = (things.named(s, me.id, name, SUBSTANCE) for name in ("Zorb", "Zorbium"))
    assert things.join(s, zorb, whole, "web")[1] is None
    assert read(s, me, food=False).average() == (105, 0, 1)
    assert amounts.by_day(s, me, zorb, FIRST, LAST, TODAY, food=False).average() == (105, 0, 1)  # by either of the two
