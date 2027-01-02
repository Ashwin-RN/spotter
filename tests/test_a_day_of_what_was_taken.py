"""A day and a week of what was taken or done, and of what a person tracks: in the words of read_log, on its card, and on the card after
a log. From what is taken alone a day with an entry is whole, and a day with none is never 0. From food too, a day is whole when its food is
whole and every food has a figure. Every name and figure is made up. Through the MCP endpoint, no network; the clock is frozen and moved a
minute a call."""
import pytest

from app import db
from app.thing_store import Thing
from tests.test_a_pill_on_a_card import lines, one, places_of, taken
from tests.test_cards import ago, chat, food, weigh  # noqa: F401 - chat is a fixture
from tests.test_looks import pick
from tests.test_places import part as logged, sent, words
from tests.test_rebirth_activity_surfaces import call
from tests.test_read_cards import eat, graph, line, nothing, part, read, said_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

WEEK = "11 to 17 Dec"


def take(chat, *a, **more):  # noqa: F811
    chat.send(**taken(*a, **more))
    return ok(chat.said)


def track(chat, name="Quell", follow=True, unit="mg"):  # noqa: F811
    chat.send(kind="thing", details={"name": name, "follow": follow, "unit": unit})
    ok(chat.said)


def holds(*each):
    return {"holds": [one(*x) for x in each]}


def asked(chat, **more):  # noqa: F811
    """The words of a read, as an assistant has them."""
    return ok(call(chat.client, chat.token, "get_log", **more))


def day(chat, n, **more):  # noqa: F811
    out = asked(chat, date=ago(n), **more)
    return next(each for each in out["days"] if each["date"] == ago(n))


def bars(part_):
    return [(row["name"], row["day"]["words"], row["day"].get("note")) for row in part_.get("picture", {}).get("rows", ())]


# ================================================================ a week

def test_a_week_of_a_pill_says_on_how_many_days(chat):
    for n in range(7):
        take(chat, holds=[one("Zorbium", 100 + 10 * n)], n=n)
    card = read(chat, days=7)
    [lead] = card["parts"]
    assert (lead["name"], lead["answer"]["words"], words(lead["compared"])) == (f"Zorbium, {WEEK}", "135 mg a day", ["Average of 6 full days"])  # today is not over
    assert graph(lead)["going"] and "torn" not in graph(lead) and "targets" not in graph(lead) and card["lines"] == []
    assert asked(chat, days=7)["tracked"] == ["Zorbium: 135 mg a day, average of 6 full days."]


def test_a_day_with_no_pill_is_nothing_logged_and_never_0(chat):
    for n in (1, 3, 5):
        take(chat, holds=[one("Zorbium", 100)], n=n)
    [lead] = read(chat, days=7)["parts"]
    assert (lead["name"], lead["answer"]["words"]) == (f"Zorbium, {WEEK}", "3 of 7 days logged") and "picture" not in lead
    assert [row["now"]["words"] for row in lead["compared"]] == ["100 mg"] * 3
    assert asked(chat, days=7)["tracked"] == ["Zorbium: 3 of 7 days logged."]
    assert "Tracked" not in day(chat, 2)["summary"]


def test_a_thing_in_food_is_whole_when_every_food_has_a_figure(chat):
    track(chat)
    for n in range(1, 7):
        eat(chat, n, 500, meal="lunch", **holds(("Quell", 6, "mg", "estimate")))
        eat(chat, n, 600, **(holds(("Quell", 4)) if n != 3 else {}))  # 1 dinner says nothing of it
    said = line(read(chat, days=7), "Quell")
    assert (said["figure"]["words"], said["figure"]["note"], said["words"]) == ("10 mg a day", "6 mg of it estimated", "Average of 5 full days")
    assert asked(chat, days=7)["tracked"] == ["Quell: 10 mg a day (6 mg of it estimated), average of 5 full days."]
    assert "Tracked: Quell about 6 mg (1 of 2 not known)." in day(chat, 3)["summary"]
    assert bars(part(chat, date=ago(3)))[-1] == ("Quell", "6 mg", "Estimated, 1 of 2 not known")


def test_a_day_whose_food_is_not_whole_is_in_no_average_of_what_is_in_food(chat):
    track(chat)
    for n in range(1, 7):
        eat(chat, n, 500, **holds(("Quell", 10)))
    said_of(chat, 2, "part")
    assert line(read(chat, days=7), "Quell")["words"] == "Average of 5 full days"
    for n in range(1, 7):
        take(chat, holds=[one("Zorbium", 100)], n=n)
    assert line(read(chat, days=7), "Zorbium")["words"] == "Average of 6 full days"  # a pill asks nothing of the food


def test_a_day_of_nothing_eaten_is_0_of_what_is_in_food(chat):
    track(chat)
    for n in range(2, 6):
        eat(chat, n, 500, **holds(("Quell", 10)))
    said_of(chat, 1, "nothing")
    assert line(read(chat, days=7), "Quell")["figure"]["words"] == "8 mg a day"


def test_a_pill_of_unknown_strength_leaves_its_day_out_of_the_average(chat):
    for n in range(1, 7):
        take(chat, "Zorbium", form="pill", holds=[one("Zorbium", 100)], n=n)
    take(chat, "Zorbium gummy", form="gummy", holds=[one("Zorbium", None)], n=2)
    [lead] = read(chat, days=7)["parts"]
    assert (lead["answer"]["words"], words(lead["compared"])) == ("100 mg a day", ["Average of 5 full days"])
    assert graph(lead)["torn"] == [4] and graph(lead)["gaps"] == ["1 day may not be complete"]
    assert asked(chat, days=7)["tracked"] == ["Zorbium: 100 mg a day, average of 5 full days."]


def test_what_nobody_tracks_is_a_line_of_how_many_and_on_which_days(chat):
    for n in (1, 2, 4):
        take(chat, "Zorbvit", form="tablet", holds=[one("Quell", 5), one("Yorb", 3)], n=n)
    take(chat, "Sauna", form=None, n=4)
    chat.send(**weigh(74.2, n=1))
    card = read(chat, days=7)
    assert card["parts"][0]["name"] == f"Zorbvit, {WEEK}" or line(card, "Zorbvit")
    every = {each["name"].partition(",")[0]: each for each in (*card["parts"], *card["lines"])}
    said = every["Zorbvit"]
    assert (said.get("answer") or said["figure"])["words"] == "3 × tablet" and "13, 15 and 16 Dec" in str(said)
    assert "was" not in said and every["Sauna"]["figure"]["words"] == "1 × Sauna"


# ================================================================ a day

def test_a_day_with_only_a_pill_has_a_card(chat):
    take(chat, count=3, holds=[one("Zorbium", 100)], n=1)
    card = read(chat, date=ago(1))
    [only] = card["parts"]
    assert (only["name"], only["answer"]["words"]) == ("16 Dec", "300 mg zorbium") and "picture" not in only
    assert lines(card) == [("same", "Zorbium", "300 mg", None, "3 × pill")]


@pytest.mark.parametrize("sent_, said", [(holds(("Quell", 5), ("Yorb", 2)), "2 × tablet"), ({}, "2 × tablet"), (holds(("Zorbvit", None)), "2 × tablet")])
def test_a_day_with_a_pill_that_has_no_figure_has_a_card_too(chat, sent_, said):
    take(chat, "Zorbvit", 2, "tablet", n=1, **sent_)
    [only] = read(chat, date=ago(1))["parts"]
    assert (only["name"], only["answer"]["words"]) == ("Zorbvit on 16 Dec", said) and "0" not in only["answer"]["words"]


def test_the_words_and_the_card_give_the_same_figure_of_a_thing(chat):
    track(chat, "Zorbium")
    eat(chat, 1, 500, **holds(("Zorbium", 13.65, "mg", "estimate")))
    take(chat, count=2, holds=[one("Zorbium", 100)], n=1)
    row = next(each for each in part(chat, date=ago(1))["picture"]["rows"] if each["name"] == "Zorbium")
    assert (row["day"]["words"], row["day"]["note"], row["day"]["value"]) == ("214 mg", "13.7 mg of it estimated", 213.65)
    assert not {"target", "left", "stands"} & set(row)  # nobody set one
    assert "Tracked: Zorbium 214 mg (13.7 mg of it estimated)." in day(chat, 1)["summary"]


def test_a_day_says_what_was_taken_and_gives_what_changes_it(chat):
    first = take(chat, count=2, holds=[one("Zorbium", 100)], n=1)
    take(chat, "Sauna", form=None, n=1)
    said = day(chat, 1)
    assert [(each["id"], each["name"], each["count"], each.get("form"), each["revision"]) for each in said["taken"]] == [
        (first["id"], "Zorbium", 2, "pill", 1), (first["id"] + 1, "Sauna", 1, None, 1)]
    assert said["taken"][0]["holds"] == [{"name": "Zorbium", "amount": 200, "unit": "mg", "from": "label", "as_said": "100 mg for 1"}]
    assert "Zorbium, 2 × pill: 200 mg of Zorbium (100 mg for 1). Sauna, 1 ×." in said["summary"]
    assert asked(chat, days=2)["summary"].endswith("2 things taken or done.")
    assert "taken" not in day(chat, 2) and "taken" not in asked(chat, date=ago(2))["summary"]


def test_a_line_says_what_an_amount_is_of_only_where_its_name_does_not(chat):
    take(chat, "Red one", 2, "tablet", holds=[one("Zorbium", 100)], n=1)
    take(chat, "Zorbium gummy", form="gummy", holds=[one("Zorbium", 50)], n=1)
    assert lines(read(chat, date=ago(1))) == [("same", "Red one", "200 mg zorbium", None, "2 × tablet"), ("same", "Zorbium gummy", "50 mg", None, "1 × gummy")]


def test_a_time_said_with_no_word_counts_with_those_of_the_word_that_came_later(chat):
    eat(chat, 1, 500)
    take(chat, "Red one", 1, None, n=3)
    take(chat, "Red one", 1, "scoop", n=2)
    take(chat, "Red one", 2, "tablet", n=1)
    assert [each for each in lines(read(chat, days=7)) if each[1] == "Red one"] == [
        ("same", "Red one", "3 × tablet", None, "14 and 16 Dec"), ("same", "Red one", "1 × scoop", None, "15 Dec")]


def test_today_is_so_far(chat):
    take(chat, holds=[one("Zorbium", 100)])
    assert "Tracked so far: Zorbium 100 mg." in day(chat, 0)["summary"]


def test_2_of_1_thing_on_1_day_are_1_line(chat):
    take(chat, holds=[one("Zorbium", 100)], n=1)
    take(chat, count=2, n=1)
    assert lines(read(chat, date=ago(1))) == [("same", "Zorbium", "300 mg", None, "3 × pill")]


# ================================================================ after a log

def test_the_sum_of_the_day_stands_on_the_card_after_a_log(chat):
    take(chat, count=3, holds=[one("Zorbium", 100)])
    card = logged(chat, **taken("Zorbium gummy", form="gummy", holds=[one("Zorbium", 150, source="estimate")]))
    assert places_of(card) == ("Zorbium gummy", "150 mg zorbium", "1 × Zorbium gummy", "Estimated", ["300 mg before it"], [])
    assert bars(card) == [("Zorbium", "450 mg", "150 mg of it estimated")]
    [row] = card["picture"]["rows"]
    assert (row["before"]["words"], row["this"]["words"]) == ("300 mg", "150 mg") and "target" not in row


def test_a_sum_that_only_says_the_answer_again_is_not_drawn(chat):
    assert "picture" not in logged(chat, **taken(holds=[one("Zorbium", 100)]))
    assert "picture" not in logged(chat, **taken("Yorb", holds=[one("Yorb", None)]))


def test_what_a_pill_holds_of_a_thing_they_track_is_said(chat):
    track(chat)
    card = logged(chat, **taken("Zorbvit", form="tablet", holds=[one("Quell", 5), one("Yorb", 3)]))
    assert card["answer"]["words"] == "1 × tablet" and bars(card) == [("Quell", "5 mg", None)]


def test_a_meal_says_what_it_holds_of_a_thing_they_track_in_food(chat):
    track(chat)
    track(chat, "Yorb", "taken")
    card = logged(chat, **food(("Rice", 300, holds(("Quell", 2), ("Yorb", 9)))))
    assert bars(card) == [("Calories", "300 kcal", None), ("Quell", "2 mg", None)]
    assert bars(logged(chat, **food(("Dal", 200, {}))))[1] == ("Quell", "2 mg", "1 of 2 not known")


# ================================================================ what they leave out

def test_a_thing_they_leave_out_is_on_no_card(chat):
    take(chat, holds=[one("Zorbium", 100)], n=1)
    take(chat, holds=[one("Zorbium", 100)], n=2)
    chat.send(**weigh(74.2, n=1))
    pick(chat.uid, hide=["Zorbium"])
    for asks in ({"date": ago(1)}, {"days": 7}):
        assert "zorbium 100" not in str(read(chat, **asks)).lower() and "100 mg" not in str(read(chat, **asks))
    assert "100 mg" not in str(sent(chat, **taken(holds=[one("Zorbium", 100)])))
    pick(chat.uid, show=["Zorbium"])
    assert "100 mg zorbium" in str(read(chat, date=ago(1)))


def test_a_thing_can_stand_first(chat):
    track(chat)
    eat(chat, 1, 500, **holds(("Quell", 10)))
    pick(chat.uid, lead="Quell")
    assert part(chat, date=ago(1))["answer"]["words"] == "10 mg quell"


def test_a_thing_nobody_tracks_any_more_is_in_no_sum(chat):
    take(chat, holds=[one("Zorbium", 100)], n=1)
    track(chat, "Quell")
    eat(chat, 1, 500)
    assert ("Quell", "not known", None) in bars(part(chat, date=ago(1)))
    with db.session_scope() as s:
        s.query(Thing).filter_by(user_id=chat.uid, name="Quell").one().followed = "no"
    assert "Quell" not in str(read(chat, date=ago(1))) + day(chat, 1)["summary"]
    assert nothing(read(chat, date=ago(3)))
