"""A count said in the unit a thing is kept in is an amount of that thing (amounts.counted): the target, the page, the cards and the
rows of get_data all read it so. A count in any other unit stays a count. Every name and figure is made up. No network; in-process
clients only."""
import pytest

from app import db
from app.services import amounts, delete_entry, edit_entry, set_goal, things, tracked, what_is_logged
from tests.signed_in import text
from tests.test_a_pill_on_a_card import one, row_of, taken
from tests.test_cards import ago, chat  # noqa: F401 - chat is a fixture
from tests.test_places import part, sent
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_signed_in_look import main_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import figures, rows, track

KEPT = [("Zorbing", "min"), ("Quellium", "IU"), ("Yorbine", "scoops")]  # no unit is known to the code


def aim(chat, name="Zorbing", low="10 min a day") -> None:
    ok(set_goal(chat.uid, {"amount_of": name, "low": low}, "claude"))


@pytest.mark.parametrize("name, unit", KEPT)
def test_a_count_in_the_unit_a_thing_is_kept_in_moves_its_target(chat, name, unit):
    aim(chat, name, f"10 {unit} a day")
    chat.send(**taken(name, 4, unit))
    row = rows(chat.uid)[name]
    assert (row.now["value"], row.now["words"], row.now["estimated"], row.goal) == (4, f"4 {unit}", 0, f"At least 10 {unit} a day")


def test_one_session_counts_toward_3_sessions_a_week(chat):
    aim(chat, low="3 sessions a week")
    chat.send(**taken("Zorbing", 1, "session"))
    chat.send(**taken("Zorbing", 1, "session", n=1))
    assert rows(chat.uid)["Zorbing"].week.value == 2


def test_two_on_a_day_add_up_and_a_day_before_is_its_own(chat):
    track(chat, "Zorbing", unit="min")
    for count, n in ((10, 0), (5, 0), (7, 2)):
        chat.send(**taken("Zorbing", count, "min", n=n))
    assert figures(rows(chat.uid)["Zorbing"]) == [None, None, None, None, 7, None, 15]


def test_the_card_of_a_count_says_its_amount_once(chat):
    """The day's sum is no row where it is only the answer again. With one before it, or with a target for the day, it is more."""
    aim(chat, low="3 sessions a week")
    assert not (part(chat, **taken("Zorbing", 1, "session")).get("picture") or {}).get("rows")
    assert [row["day"]["words"] for row in part(chat, **taken("Zorbing", 2, "session"))["picture"]["rows"]] == ["3 sessions"]
    aim(chat, "Quell", low="10 min a day")
    assert row_of({"parts": [part(chat, **taken("Quell", 6, "min"))]})[0][:3] == ("Quell", "6 min", "10 min")


def test_the_week_adds_it(chat):
    aim(chat, low="60 min a week")
    for n in range(7):
        chat.send(**taken("Zorbing", 10, "min", n=n))
    row = rows(chat.uid)["Zorbing"]
    assert row.week.value == 10 * (DAY.weekday() + 1) and row.goal == "At least 60 min a week"


def test_the_page_and_the_card_say_the_amount(chat):
    aim(chat, low="30 min a day")
    card = sent(chat, **taken("Zorbing", 10, "min"))
    assert row_of(card) == [("Zorbing", "10 min", "30 min", "reach", "left", "20 min")]
    assert "Today 10 min" in text(main_of(page_of(chat.client, "/tracked")))


def test_a_pill_counted_in_tablets_is_no_amount_of_what_is_kept_in_iu(chat):
    aim(chat, "Quellium", "400 IU")
    chat.send(**taken("Quellium", 1, "tablet"))
    assert rows(chat.uid)["Quellium"].now is None


def test_an_entry_that_says_what_it_holds_is_not_counted_twice(chat):
    track(chat, "Yorbine", unit="scoops")
    chat.send(**taken("Yorbine", 2, "scoops", holds=[one("Yorbine", 3, "scoops")]))
    assert rows(chat.uid)["Yorbine"].now["value"] == 6


def test_a_thing_with_no_unit_is_counted_as_before(chat):
    aim(chat, "Zorbing", "3 times a week")
    chat.send(**taken("Zorbing", 1, None))
    chat.send(**taken("Quell", 1, None))
    held = rows(chat.uid)
    assert (held["Zorbing"].now["value"], held["Zorbing"].counts) == (1, "") and "Quell" not in held


def test_a_change_and_a_delete_move_it(chat):
    track(chat, "Zorbing", unit="min")
    chat.send(**taken("Zorbing", 10, "min"))
    at = chat.said["id"]
    ok(edit_entry(chat.uid, "taken", at, {"count": 25}, "web"))
    assert rows(chat.uid)["Zorbing"].now["value"] == 25
    ok(delete_entry(chat.uid, "taken", at, "web"))
    assert rows(chat.uid)["Zorbing"].now is None


def test_another_name_of_either_is_the_same_thing(chat):
    track(chat, "Zorbing", unit="min")
    chat.send(**taken("Zorb time", 5, "min"))
    chat.send(**taken("Zorbing", 10, "min"))
    assert rows(chat.uid)["Zorbing"].now["value"] == 10
    with db.session_scope() as s:
        other, kept = (things.named(s, chat.uid, name, things.OWN) for name in ("Zorb time", "Zorbing"))
        assert things.join(s, other, kept, "claude")[1] is None
    assert rows(chat.uid)["Zorbing"].now["value"] == 15


def test_a_deleted_thing_takes_none(chat):
    track(chat, "Zorbing", unit="min")
    chat.send(**taken("Zorbing", 10, "min"))
    with db.session_scope() as s:
        assert things.delete(s, things.named(s, chat.uid, "Zorbing", things.SUBSTANCE), "claude")[1] is None
    assert "Zorbing" not in rows(chat.uid)


def test_the_rows_say_it_and_what_is_logged_counts_the_same(chat):
    track(chat, "Zorbing", unit="min")
    chat.send(**taken("Quell pill", 1, holds=[one("Quellium", 5)]))
    for n in (0, 1, 40):
        chat.send(**taken("Zorbing", 10, "min", n=n))
    asked = {"area": "amounts", "from_date": ago(60), "to_date": ago(0)}
    answer = ok(chat.send("get_data", **asked) and chat.said)
    held = [dict(zip(answer["columns"], row)) for row in answer["rows"]]
    assert [(row["in"], row["value"], row["unit"], row["source"], row["as_said"]) for row in held if row["name"] == "Zorbing"] == [
        ("Zorbing", 10, "min", "said", "1 min for 1")] * 3
    [area] = [each for each in what_is_logged(chat.uid)["areas"] if each["area"] == "amounts"]
    said = {field[0]: field[-1] for field in area["fields"]}
    assert (area["entries"], area["last_28d"]) == (4, 3)
    assert {name: said[name] for name in answer["columns"]} == {name: sum(row[name] is not None for row in held) for name in answer["columns"]}


def test_nothing_of_another_person_is_in_it(chat, make_user):
    from app.services import taken as taken_log
    track(chat, "Zorbing", unit="min")
    other = make_user(time_zone="UTC").id
    ok(taken_log.log(other, {"name": "Zorbing", "count": 10, "form": "min", "date": ago(0)}, "web"))
    assert rows(chat.uid)["Zorbing"].now is None


# ---------------------------------------------------------------- how many entries hold it

def times_logged(chat, name="Zorbing") -> int:
    chat.send("get_data", area="things")
    [row] = [row for each in chat.said["rows"] if (row := dict(zip(chat.said["columns"], each)))["name"] == name and row["sort"] == things.SUBSTANCE]
    return row["times_logged"]


def rows_of_amounts(chat, name="Zorbing") -> int:
    chat.send("get_data", area="amounts", filters={"name": name})
    return len(chat.said["rows"])


def of_name(chat, name="Zorbing"):
    with db.new_session() as s:
        return things.named(s, chat.uid, name, things.SUBSTANCE, deleted=True)


def test_both_areas_count_the_same_entries(chat):
    track(chat, "Zorbing", unit="min")
    for n in (0, 1):
        chat.send(**taken("Zorbing", 10, "min", n=n))
    chat.send(**taken("Quell class", 1, holds=[one("Zorbing", 5, "min")]))
    chat.send(**taken("Zorbing", 10, "min", holds=[one("Zorbing", 1, "min")], n=2))  # says itself what it holds: once
    assert times_logged(chat) == rows_of_amounts(chat) == 4
    with db.new_session() as s:
        assert tracked.sentence(s.merge(of_name(chat))).endswith("4 entries hold it.")


def test_a_pill_of_the_same_name_in_another_unit_is_not_counted(chat):
    track(chat, "Quellium", unit="IU")
    chat.send(**taken("Quellium", 1, "tablet"))
    assert times_logged(chat, "Quellium") == rows_of_amounts(chat, "Quellium") == 0


def test_the_answer_to_a_delete_counts_them_and_so_does_the_one_when_it_is_back(chat):
    track(chat, "Zorbing", unit="min")
    for n in (0, 1):
        chat.send(**taken("Zorbing", 10, "min", n=n))
    gone = ok(delete_entry(chat.uid, "thing", of_name(chat).id, "web"))
    assert gone["note"] == ("Zorbing was deleted. The 2 entries that held it are kept, and no total counts it now. Logging Zorbing again "
                            "brings it back.")
    assert rows_of_amounts(chat) == 0
    track(chat, "Zorbing", unit="min")
    assert "Zorbing was deleted before and is back." in str(chat.said) and "Its earlier entries count again." in str(chat.said)
    assert times_logged(chat) == 2


def test_each_of_two_names_has_its_own_before_a_join_and_the_one_they_are_read_as_has_all(chat):
    for name, n in (("Zorbing", 0), ("Yorbing", 1)):
        track(chat, name, unit="min")
        chat.send(**taken(name, 10, "min", n=n))
    with db.session_scope() as s:
        both = [things.named(s, chat.uid, name, things.SUBSTANCE) for name in ("Yorbing", "Zorbing")]
        assert things.join(s, *both, "claude")[1] is None
        assert [amounts.entries_of(s, thing).count for thing in both] == [1, 1]
    assert times_logged(chat) == rows_of_amounts(chat) == 2
