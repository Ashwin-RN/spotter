"""get_data and what_is_logged over what a person takes, what it and their food hold, and what they track, over the app's own MCP
endpoint. Every name and figure is made up. No network; in-process clients only."""
import json

import pytest

from app import db
from app.models import User
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def ate(send):  # noqa: F811
    def one(description: str, **more) -> int:
        return ok(send(kind="food", details={"entries": [{"description": description, "kcal": 300, **more}]}))["ids"][0]
    return one


@pytest.fixture
def read(send):  # noqa: F811
    def one(area: str, **query) -> dict:
        return ok(send("get_data", area=area, **query))
    return one


def delete(send, thing_id: int) -> None:  # noqa: F811
    """By an account that confirms in the chat."""
    with db.session_scope() as s:
        s.get(User, send.uid).delete_in_chat = True
    at = {"kind": "thing", "entry_id": thing_id}
    at["revision"] = send("delete_entry", **at)["revision"]
    shown = ok(send("delete_entry", **at))
    assert (ok(send("delete_entry", **at, confirm=shown["confirm"])) if "confirm" in shown else shown)["deleted"] is True


def table(answer: dict) -> list[dict]:
    return [dict(zip(answer["columns"], row)) for row in answer["rows"]]


@pytest.fixture
def day(send, take, ate):  # noqa: F811
    """A bowl of 4 mg, a soup of 6 mg by an estimate, and 2 pills of 100 mg, all of today."""
    return {"bowl": ate("zorb bowl", holds=holds(4)), "soup": ate("zorb soup", holds=holds(6, source="estimate")),
            "pills": ok(take("Zorb pill", 2, form="pill", holds=holds(100), notes="after lunch"))["id"]}


def test_what_an_entry_holds_is_a_row_each(read, day):
    rows = {row["in"]: row for row in table(read("amounts"))}
    assert set(rows) == {"zorb bowl", "zorb soup", "Zorb pill"}
    pill, soup = rows["Zorb pill"], rows["zorb soup"]
    assert {key: pill[key] for key in pill if key != "date"} == {
        "id": day["pills"], "kind": "taken", "in": "Zorb pill", "name": "Zorbium", "value": 200, "unit": "mg", "source": "label",
        "estimated": False, "as_said": "100 mg for 1"}
    assert (soup["id"], soup["kind"], soup["value"], soup["estimated"]) == (day["soup"], "food_entry", 6, True)


def test_food_and_pills_are_1_question(read, day):
    out = read("amounts", filters={"name": "zorbium"}, group_by=["kind"], totals={"value": ["sum"]})
    assert {row["kind"]: row["value_sum"] for row in table(out)} == {"taken": 200, "food_entry": 10}
    assert out["totals"]["values"][0] == 210


def test_a_small_figure_is_whole(read, ate):
    ate("zorb tea", holds=[{**holds(0.0052)[0], "name": "Quellium"}])
    assert table(read("amounts"))[0]["value"] == 0.0052
    assert read("amounts", filters={"value": 0.0052})["rows"]


def test_a_total_of_2_things_is_refused_unless_by_name(send, read, ate):  # noqa: F811
    ate("zorb stew", holds=[*holds(4), *holds(7, name="Quellium")])
    refused = send("get_data", area="amounts", totals={"value": ["sum"]})
    assert refused["errors"][0]["message"] == "value is of more than one thing, so its totals mix units."
    out = read("amounts", group_by=["name"], totals={"value": ["sum"]})
    assert {row["name"]: row["value_sum"] for row in table(out)} == {"Zorbium": 4, "Quellium": 7}
    assert out["totals"]["values"] == [None]  # over both it is no figure
    share = send("get_data", area="amounts", group_by=["name"], totals={"value": ["share"]})
    assert "share needs one of them" in share["errors"][0]["message"]
    assert read("amounts", totals={"amounts": ["count"]})["totals"]["values"] == [2]


def test_a_joined_name_is_read_as_the_one_it_was_joined_to(send, read, ate):  # noqa: F811
    ate("zorb bowl", holds=holds(4)), ate("zorb soup", holds=holds(5, name="Zorbium citrate"))
    first, second = (row["id"] for row in sorted(table(read("things")), key=lambda row: row["id"]))
    ok(send("edit_entry", kind="thing", entry_id=second, revision=1, details={"same_as": "Zorbium"}))
    for name in ("ZORBIUM", "zorbium citrate"):
        out = read("amounts", filters={"name": name}, totals={"value": ["sum"]})
        assert out["totals"]["values"][0] == 9 and {row["name"] for row in table(out)} <= {"Zorbium"}, name
    [thing] = table(read("things", filters={"name": "zorbium citrate"}))
    assert (thing["id"], thing["name"], thing["other_names"], thing["times_logged"]) == (first, "Zorbium", "Zorbium citrate", 2)


def test_a_deleted_thing_is_in_no_area(send, read, day):  # noqa: F811
    of = {row["name"]: row["id"] for row in table(read("things"))}
    delete(send, of["Zorbium"])
    assert read("amounts")["rows"] == [] and [row["name"] for row in table(read("things"))] == ["Zorb pill"]
    logged = {area["area"]: area["entries"] for area in ok(send("what_is_logged"))["areas"]}
    assert (logged["amounts"], logged["things"], logged["taken"]) == (0, 1, 1)


def test_the_entries_of_a_deleted_pill_stay_and_what_they_hold_counts(send, read, day):  # noqa: F811
    of = {row["name"]: row["id"] for row in table(read("things"))}
    delete(send, of["Zorb pill"])
    assert [row["name"] for row in table(read("things"))] == ["Zorbium"]
    assert [row["id"] for row in table(read("taken"))] == [day["pills"]]
    assert 200 in [row["value"] for row in table(read("amounts"))]


def test_what_was_taken_is_a_row_a_time(read, take, day):  # noqa: F811
    ok(take("Sauna", 1))
    rows = {row["name"]: row for row in table(read("taken"))}
    pill = {key: value for key, value in rows["Zorb pill"].items() if key != "date"}
    assert pill == {"id": day["pills"], "name": "Zorb pill", "how_many": 2, "form": "pill", "notes": "after lunch"}
    assert (rows["Sauna"]["how_many"], rows["Sauna"]["form"], rows["Sauna"]["notes"]) == (1, None, None)
    out = read("taken", filters={"name": "zorb pill"}, totals={"how_many": ["sum"], "times": ["count"]})
    assert out["totals"]["values"][:2] == [2, 1]
    assert [row["form"] for row in table(read("taken", filters={"form": "PILL"}))] == ["pill"]


def test_what_they_track_is_a_question(send, read, day):  # noqa: F811
    ok(send(kind="thing", details={"name": "Quellium", "follow": True, "unit": "mcg"}))
    rows = {row["name"]: row for row in table(read("things"))}
    assert rows["Zorb pill"] | {"id": 0} == {
        "id": 0, "name": "Zorb pill", "other_names": None, "sort": "own", "unit": "pill", "followed": rows["Zorb pill"]["followed"],
        "holds": "100 mg of Zorbium", "times_logged": 1}
    assert (rows["Quellium"]["followed"], rows["Quellium"]["unit"], rows["Quellium"]["times_logged"]) == ("true", "mcg", 0)
    assert rows["Zorbium"]["times_logged"] == 3
    assert "Quellium" in [row["name"] for row in table(read("things", filters={"followed": True}))]
    assert [row["name"] for row in table(read("things", filters={"sort": "own"}))] == ["Zorb pill"]


def test_a_total_says_how_many_foods_have_no_line(send, read, day, ate, take):  # noqa: F811
    [zorb] = table(read("things", filters={"name": "zorbium"}))
    at = {"kind": "thing", "entry_id": zorb["id"], "details": {"follow": True}}
    ok(send("edit_entry", **at, revision=send("edit_entry", **at)["revision"]))
    ate("plain rice")
    asked = {"filters": {"name": "zorbium"}, "totals": {"value": ["sum"]}}
    assert "1 of 3 foods have no line for Zorbium." in read("amounts", **asked)["note"]
    # of pills alone no food is asked for it
    pills = read("amounts", **{**asked, "filters": {"name": "zorbium", "kind": "taken"}})
    assert "no line" not in json.dumps(pills)


def test_not_known_is_null_and_never_0(read, take):  # noqa: F811
    ok(take("Zorb drop", 1, holds=holds(None, source="none")))
    [row] = table(read("amounts"))
    assert (row["value"], row["estimated"], row["as_said"], row["source"]) == (None, None, None, "none")
    assert read("amounts", filters={"name": "Zorbium"}, totals={"value": ["sum"]})["totals"]["values"][0] is None


def test_what_is_logged_counts_the_same_as_the_rows(send, read, day, take):  # noqa: F811
    ok(take("Sauna", 1))
    areas = {area["area"]: area for area in ok(send("what_is_logged"))["areas"]}
    for area in ("amounts", "taken", "things"):
        answer = read(area)
        filled = {name: sum(row[at] is not None for row in answer["rows"]) for at, name in enumerate(answer["columns"])}
        said = {field[0]: field[-1] for field in areas[area]["fields"]}
        assert areas[area]["entries"] == len(answer["rows"]) == areas[area]["last_28d"], area
        assert {name: said[name] for name in filled} == filled, area
    assert areas["taken"]["names"] == {"name": ["Sauna", "Zorb pill"], "form": ["pill"]}
    assert "taken" in json.dumps(ok(send("whoami"))["index"]["areas"])
