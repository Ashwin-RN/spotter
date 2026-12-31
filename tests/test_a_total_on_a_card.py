"""A question of the assistant's own on a card and a page (page_reads._question): what a total rests on is said with it, in the words a
list on a card has (app/whole.py), and is no figure of its own. Every food and figure is made up. No network."""
from datetime import timedelta

import pytest

from app import db
from app.models import User
from app.services import page_reads
from tests.test_said_right import eat
from tests.test_taken import holds, send, take  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def ask(monkeypatch):
    """The Read of 1 question, before a page or a card is made of it."""
    def one(uid, **query):
        today = db.utcnow().date()
        with db.new_session() as s:
            m = page_reads._Moment.__new__(page_reads._Moment)
            m.__dict__.update(s=s, user=s.get(User, uid), today=today, start=today - timedelta(days=6), last=today)
            monkeypatch.setattr(page_reads, "_read", lambda m, name, says=(), **more: {"says": list(says), **more})
            return page_reads._question(m, 1, query)
    return one


@pytest.fixture
def uid(make_user):
    made = make_user(time_zone="UTC").id
    yesterday, known = db.utcnow().date() - timedelta(days=1), {"macros_estimated": False}
    eat(made, yesterday, description="Dal", kcal=330, meal="lunch", protein_g=11.5, **known)
    eat(made, yesterday, description="Roti", kcal=210, meal="dinner", protein_g=6, **known)
    eat(made, yesterday, description="Rice", kcal=335, meal="dinner", estimated=True, portion="a bowl")
    eat(made, yesterday, description="Tea", kcal=40, meal="snack", estimated=True, portion="a cup")
    return made


def said(read):
    return {group["key"]: group["words"] for group in read["groups"]}


def test_what_a_total_rests_on_is_said_with_it_and_never_as_a_column(uid, ask):
    assert said(ask(uid, area="food", group_by=["meal"], totals={"kcal": ["sum"]})) == {
        "lunch": "kcal sum 330", "dinner": "kcal sum 545 (335 of it estimated)", "snack": "kcal sum about 40"}
    assert said(ask(uid, area="food", group_by=["meal"], totals={"protein_g": ["sum"]})) == {
        "lunch": "protein g sum 11.5", "dinner": "protein g sum 6 (1 of 2 not known)", "snack": "protein g sum not known"}


def test_how_many_are_not_known_is_said_once_and_each_total_has_its_own_estimate(uid, ask):
    both = said(ask(uid, area="food", group_by=["meal"], totals={"kcal": ["sum", "avg", "max"], "protein_g": ["sum", "avg"]}))
    assert both["dinner"] == ("kcal sum 545 (335 of it estimated), kcal avg 273 (168 of it estimated), kcal max 335, "
                              "protein g sum 6 (1 of 2 not known), protein g avg 6")


def test_a_row_of_2_groups_says_it_too(uid, ask):
    rows = [entry["text"] for entry in ask(uid, area="food", group_by=["day", "meal"], totals={"protein_g": ["sum"]})["entries"]]
    assert {row.partition("meal ")[2] for row in rows} == {  # none: a day with nothing logged
        "dinner, protein g sum 6 (1 of 2 not known)", "lunch, protein g sum 11.5", "snack, protein g sum not known", "none"}


def test_a_day_with_nothing_logged_says_nothing_of_what_is_not_known(uid, ask):
    line, = ask(uid, area="food", group_by=["day"], totals={"protein_g": ["sum"]})["series"]
    assert [point[1:] for point in line[1] if point[1] is not None] == [(17.5, "protein g sum 17.5 (2 of 4 not known)")]
    assert not any("0 of 0" in point[2] or "not known" in point[2] for point in line[1] if point[1] is None)


def test_a_count_of_what_is_missing_is_never_the_bar_that_is_drawn(uid, ask):
    read = ask(uid, area="food", group_by=["meal"], filters={"meal": "snack"}, totals={"protein_g": ["sum"]})
    assert not read.get("groups") and [entry["text"] for entry in read["entries"]] == ["meal snack, protein g sum not known"]
    drawn = ask(uid, area="food", group_by=["meal"], totals={"protein_g": ["sum"]})["groups"]
    assert {group["key"]: group["value"] for group in drawn} == {"lunch": 11.5, "dinner": 6, "snack": None}


def test_what_a_pill_holds_is_said_the_same_way(send, take, ask):  # noqa: F811
    ok(take("Zorb pill", 2, holds=holds(100))), ok(take("Zorb drop", 1, holds=holds(6, source="estimate")))
    ok(take("Zorb tab", 1, holds=holds(None, source="none")))
    read = ask(send.uid, area="amounts", group_by=["name"], totals={"value": ["sum"]})
    assert said(read) == {"Zorbium": "value sum 206 (6 of it estimated, 1 of 3 not known)"}
