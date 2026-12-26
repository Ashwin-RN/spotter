"""What get_data says to a new person's first question, to a query it can not read, and to a from_date before their first day
(docs/contracts/first-time-set-up.md, section G, 27 December 2026). Made-up records, on a clock the test holds. No network."""
from datetime import timedelta

import pytest

from app import db, services
from app.models import User
from app.services import fields, log as log_service
from tests.test_pieces_areas import ago, switched  # noqa: F401 - a fixture among them
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, site  # noqa: F401 - a fixture among them
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def ask(site):  # noqa: F811
    """get_data as an assistant calls it, for a person who has only signed in: its answer goes through its own model."""
    client, token, uid, _ = site

    def asked(**sent):
        return call(client, token, "get_data", **sent)
    asked.uid = uid
    return asked


def first_day(uid):
    with db.new_session() as s:
        return log_service.oldest_day(s.get(User, uid), s)


# ================================================================ a new person

@pytest.mark.parametrize("area", sorted(fields.AREAS))
def test_the_first_call_a_new_person_s_app_makes_is_answered_and_so_is_the_next(ask, area):
    first, again = ask(area=area), ask(area=area)
    assert "error" not in first and first == again and first["area"] == area


def test_no_answer_of_a_read_or_a_log_carries_an_offer_of_its_own(site):  # noqa: F811
    client, token, *_ = site
    for name, sent in (("get_data", {"area": "food"}), ("get_figures", {"show": ["trends"]}), ("get_log", {}),
                       ("log", {"kind": "bodyweight", "details": {"weight_kg": 80}})):
        out = call(client, token, name, **sent)
        assert "error" not in out and "first_use" not in out, name
        assert "End this reply" not in str({k: v for k, v in out.items() if k != "first_log"}), name


# ================================================================ a query it can not read

QUERY = "area, fields, filters, from_date, to_date, group_by, totals, order, limit, cursor, view"
UNREAD = [  # what is sent, what is said to be wrong, and what to send
    ({}, "area is missing.", "send queries"),
    ({"area": " "}, "area is missing.", "as what_is_logged names it"),
    ({"area": "nope"}, "area 'nope' is not an area", "Use one of: lift_sets"),
    ({"query": "food"}, "'query' is not a field of get_data.", "get_data takes: area"),
    ({"queries": []}, "queries holds 0 items", "Send 1 to 5 items in queries."),
    ({"queries": "food"}, "queries must be a list, not 'food'.", "Send queries as a list."),
    ({"queries": ["food"]}, "Query 1: it must be an object of named fields.", f"named fields. Use: {QUERY}."),
    ({"queries": [{"area": "food"}, None]}, "Query 2: it must be an object of named fields.", f"named fields. Use: {QUERY}."),
    ({"queries": [{}]}, "area is missing.", "as what_is_logged names it"),
    ({"queries": [{"area": "food", "sql": "x"}]}, "'sql' is not a field of a query.", f"A query takes: {QUERY}."),
    ({"queries": [{"queries": [{}]}]}, "'queries' is not a field of a query.", f"A query takes: {QUERY}."),
    ({"queries": [{"area": "food", "filters": "lunch"}]}, "filters must be an object of named fields", "Send filters as an object"),
    ({"area": "food", "totals": {"kcal": "sum"}}, "totals.kcal takes a list of totals", 'such as ["sum"]'),
]


@pytest.mark.parametrize("sent, wrong, right", UNREAD, ids=[str(sent) for sent, *_ in UNREAD])
def test_a_query_it_can_not_read_says_what_is_wrong_and_how_to_put_it_right(ask, sent, wrong, right):
    out = ask(**sent)
    out = out["results"][0] if "results" in out else out
    assert out["error"] in ("missing_field", "invalid_field", "invalid_query")
    assert wrong in out["message"] and right in out["fix"], out


def test_one_query_that_is_not_read_leaves_the_others_their_answer(ask):
    out = ask(queries=[{}, {"area": "food"}, {"area": "food", "sql": "x"}])["results"]
    assert ["error" in each for each in out] == [True, False, True] and out[1]["result"]["area"] == "food"


# ================================================================ a from_date before the first day

def test_a_from_date_before_the_first_day_reads_from_it_and_says_so(ask):
    first = first_day(ask.uid)
    ok(services.log_food(ask.uid, {"date": ago(3).isoformat(), "entries": [{"description": "Dal", "kcal": 300}]}, "web"))
    whole = ask(area="food", from_date=first.isoformat())
    for early in (first - timedelta(days=1), first.replace(year=first.year - 30)):
        out = ask(area="food", from_date=early.isoformat())
        assert out["range_note"] == f"from_date is before the oldest day this account can hold, so this reads from {first:%a} " \
                                    f"{first.day} {first:%b %Y}."
        assert {k: v for k, v in out.items() if k != "range_note"} == whole and whole["from"] == first.isoformat()
    assert "range_note" not in whole and len(whole["rows"]) == 1


def test_the_first_day_is_that_of_the_oldest_entry_where_it_is_older(ask, monkeypatch):
    old = first_day(ask.uid) - timedelta(days=400)
    ok(services.log_food(ask.uid, {"date": ago(0).isoformat(), "entries": [{"description": "Dal", "kcal": 300}]}, "web"))
    monkeypatch.setattr(log_service, "oldest_day", lambda user, s=None: old)
    out = ask(area="food", from_date=(old - timedelta(days=9)).isoformat())
    assert out["from"] == old.isoformat() and str(old.year) in out["range_note"]


def test_the_next_page_of_it_is_the_same_query(ask):
    for n in range(4):
        ok(services.log_food(ask.uid, {"date": ago(n).isoformat(), "entries": [{"description": f"Meal {n}", "kcal": 300}]}, "web"))
    sent = {"area": "food", "fields": ["description"], "from_date": "2001-01-01", "limit": 3}
    page = ask(**sent)
    rest = ask(**sent, cursor=page["more"])
    assert [*page["rows"], *rest["rows"]] == [[f"Meal {n}"] for n in range(4)] and rest["range_note"] == page["range_note"]


def test_with_both_days_before_the_first_there_is_nothing_to_read(ask):
    out = ask(area="food", from_date="2001-01-01", to_date="2001-02-01")
    assert out["error"] == "date_too_old" and out["message"].startswith("to_date 2001-02-01 is before")
    assert ask(area="food", from_date=(DAY + timedelta(days=1)).isoformat())["error"] == "date_in_future"
