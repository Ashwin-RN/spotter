"""The page of a day says what was taken or done on it, and what its foods hold of the things a person tracks (app/services/on_the_day.py).
Every name and figure is made up. No network; in-process clients only."""
import json
from datetime import timedelta

import pytest

from app import db
from app.services import entries, food, on_the_day, taken, things, tracked
from app.thing_store import Thing
from tests import signed_in
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_memory import DAY, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_routines import statements_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

HEAD = "Taken or done"


def holds(*each) -> list[dict]:
    return [{"name": name, "amount": amount, "unit": "mg", "from": source} for name, amount, source in each]


@pytest.fixture
def person(site):  # noqa: F811
    http, token, uid, _ = site

    class Person:
        client, id, mcp = http, uid, (http, token)

        def take(self, name="Zorb pill", count=1, *each, **more) -> int:
            return ok(taken.log(uid, {"name": name, "count": count, "date": DAY, **({"holds": holds(*each)} if each else {}), **more}, "web"))["id"]

        def eat(self, name, *each, **more) -> int:
            entry = {"description": name, "kcal": 100, "meal": "lunch", **({"holds": holds(*each)} if each else {}), **more}
            return ok(food.log_food(uid, {"date": DAY, "entries": [entry]}, "web"))["entries"][0]["id"]

        def follow(self, name, how):
            with db.session_scope() as s:
                s.query(Thing).filter_by(user_id=uid, name=name).one().followed = how

        def page(self, day=DAY) -> str:
            return page_of(http, f"/day/{day}")

        def rows(self, day=DAY) -> list[str]:
            """Each row as it reads, closed: how many, what it is, and what it holds."""
            box = signed_in.panel(self.page(day), HEAD)
            return [signed_in.text(one.elements()[0]) for one in box.find_all("details")] if box else []

        def said(self, **asked) -> dict:
            return json.loads(raw(http, token, "read_log", **asked))
    return Person()


def test_a_day_shows_what_was_taken_and_what_it_holds(person):
    person.take("Zorb pill", 2, ("Zorbium", 100, "label"))
    person.take("Yorb powder", 0.5, ("Yorbine", 3, "estimate"))
    person.take("Sauna")
    assert "200\u00a0mg" in person.page()  # a figure never parts from its unit at the end of a line
    assert person.rows() == ["2 × Zorb pill 200 mg of Zorbium", "0.5 × Yorb powder 1.5 mg of Yorbine, estimated", "1 × Sauna"]


def test_a_day_with_only_a_pill_is_not_an_empty_day(person):
    assert person.rows() == [] and HEAD not in signed_in.panels(person.page())
    person.take()
    assert HEAD in signed_in.panels(person.page()) and person.rows() == ["1 × Zorb pill"]
    before = (db.utcnow().date() - timedelta(days=1)).isoformat()
    assert person.rows(before) == []  # on its own day alone
    person.take("Yorb pill", date=before)
    assert person.rows(before) == ["1 × Yorb pill"] and person.rows() == ["1 × Zorb pill"]


def test_a_pill_of_unknown_strength_says_so_on_the_day(person):
    person.take("Zorb pill", 2, ("zorbium", None, "none"))
    assert person.rows() == ["2 × Zorb pill Zorbium amount not known"]


def test_many_amounts_are_counted_and_each_is_there_when_the_row_opens(person):
    each = [(f"Zorb {letter}", 10 * n, "label") for n, letter in enumerate("abcd", 1)]
    person.take("Four", 1, *each)
    person.take("Five", 1, *each, ("Zorb e", None, "none"))
    four, five = signed_in.panel(person.page(), HEAD).find_all("details")
    assert signed_in.text(four.elements()[0]) == "1 × Four 10 mg of Zorb a. 20 mg of Zorb b. 30 mg of Zorb c. 40 mg of Zorb d"
    assert signed_in.facts(four) == {} and signed_in.text(five.elements()[0]) == "1 × Five 5 things in it"
    assert signed_in.facts(five) == {"Zorb a": "10 mg", "Zorb b": "20 mg", "Zorb c": "30 mg", "Zorb d": "40 mg", "Zorb e": "Not known"}


def test_a_food_says_what_it_holds_of_what_they_track_and_of_nothing_else(person):
    person.eat("Zorb bar", ("Zorbium", 8, "label"), ("Yorbine", 5, "label"))
    person.eat("Zorb soup", ("Zorbium", 6, "estimate"), estimated=True, portion="1 bowl")
    person.eat("Zorb curry", ("Zorbium", None, "none"))
    person.eat("Plain rice")
    person.follow("Zorbium", things.IN_FOOD_TOO)
    person.follow("Yorbine", things.NOT_FOLLOWED)
    small = {one["name"]: one["small"] for one in signed_in.foods(person.page())}
    assert small["Zorb bar"] == "You gave this number. 8 mg of Zorbium."
    assert small["Zorb soup"] == "1 bowl. Estimate. 6 mg of Zorbium, estimated."
    assert small["Zorb curry"].endswith("Zorbium amount not known.") and small["Plain rice"] == "You gave this number."


def test_no_row_links_to_a_page_that_is_not_there(person):
    person.take("Zorb pill", 2, ("Zorbium", 100, "label"))
    [row] = signed_in.panel(person.page(), HEAD).find_all("details")
    links = {signed_in.text(a): a.attrs["href"] for a in row.find_all("a")}
    assert list(links) == ["Delete"] and "200 mg of Zorbium" in page_of(person.client, links["Delete"])


def test_the_delete_page_of_what_was_taken_and_of_what_is_tracked_asks_in_plain_words(person):
    """What was taken is named in the line under the question, so the question names no kind for it."""
    thing = ok(tracked.start(person.id, {"name": "Yorbine", "unit": "mg"}, "web"))["id"]
    for link, line in ((f"/entries/taken/{person.take('Zorb pill')}/delete", "Zorb pill"), (f"/entries/thing/{thing}/delete", "Yorbine")):
        page = page_of(person.client, link)
        assert "<h1>Delete this?</h1>" in page and line in page
    assert "<h1>Delete this food entry?</h1>" in page_of(person.client, f"/entries/food_entry/{person.eat('Zorb bar')}/delete")


def test_a_joined_name_reads_as_the_one_they_kept(person):
    person.take("Zorb pill")
    person.take("Zorb tablet")
    with db.new_session() as s:
        into, thing = s.query(Thing).filter_by(user_id=person.id).order_by(Thing.id)
        call(*person.mcp, "edit_entry", kind="thing", entry_id=thing.id, revision=thing.revision, details={"same_as": into.name})
    assert person.rows() == ["1 × Zorb pill", "1 × Zorb pill"]


def test_a_deleted_one_is_gone_from_its_day(person):
    person.take("Zorb pill")
    gone = person.take("Yorb pill")
    ok(entries.delete_entry(person.id, "taken", gone, 1, "web"))
    assert person.rows() == ["1 × Zorb pill"]


def test_a_name_with_marks_in_it_is_written_as_words(person):
    person.take("<b>Zorb</b>", 1, ("<i>Zorbium</i>", 5, "label"))
    assert person.rows() == ["1 × <b>Zorb</b> 5 mg of <i>Zorbium</i>"] and "<b>Zorb</b>" not in person.page()


def test_nobody_sees_what_another_person_took(person, make_user):
    ok(taken.log(make_user(time_zone="UTC").id, {"name": "Zorb pill", "count": 1, "date": DAY}, "web"))
    assert person.rows() == []


def test_the_reads_of_a_day_do_not_grow_with_what_was_taken(person):
    def reads() -> int:
        out, sent = statements_of(lambda: on_the_day.of(person.id, DAY))
        assert out["taken"] and out["in_foods"]
        return len(sent)
    person.take("Zorb a", 1, ("Zorbium a", 5, "label"))
    person.eat("Bar a", ("Zorbium a", 5, "label"))
    person.follow("Zorbium a", things.IN_FOOD_TOO)
    first = reads()
    for letter in "bcdefgh":
        person.take(f"Zorb {letter}", 1, (f"Zorbium {letter}", 5, "label"))
        person.eat(f"Bar {letter}", (f"Zorbium {letter}", 5, "label"))
    assert reads() == first


def test_what_the_page_says_is_not_sent_to_an_assistant(person):
    person.take("Five", 1, *[(f"Zorb {letter}", 10, "label") for letter in "abcde"])
    said = str(person.said(date=str(DAY)))
    assert "things in it" not in said and "'facts'" not in said
