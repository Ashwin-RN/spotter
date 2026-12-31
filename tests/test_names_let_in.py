"""The names of food's other contents are a person's to track, and get_figures says where the figures of what they track are. Every
figure is made up, over the app's own MCP endpoint. No network; in-process clients only."""
import pytest

from app.services import data
from tests.test_areas_of_things import ate, delete, read, table  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import holds, send, take  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

WHERE = "is something the person tracks: its figures come from get_data, area"


@pytest.fixture
def figures(send):  # noqa: F811
    def one(show) -> dict:
        return send("get_figures", show=show)
    return one


def track(send, thing_id: int) -> None:  # noqa: F811
    ok(send("edit_entry", kind="thing", entry_id=thing_id, details={"follow": True}, revision=1))


@pytest.mark.parametrize("name, unit", [("fibre", "g"), ("sugar", "g"), ("salt", "g"), ("alcohol", "g"), ("caffeine", "mg"), ("iron", "mg")])
def test_fibre_is_tracked_like_iron(send, ate, read, figures, name, unit):  # noqa: F811
    said = f"{name.capitalize()} {WHERE} amounts."
    before = figures(name)
    assert before["message"] == f"Not read: {name}." and "Spotter keeps" not in before["fix"] and WHERE not in before["fix"]
    ok(send(kind="thing", details={"name": name, "follow": True, "unit": unit}))
    ate("Zorb stew", holds=holds(7, unit, name))
    assert table(read("amounts", totals={"value": ["sum"]}, filters={"name": name}, group_by=["name"])) == [{"name": name, "value_sum": 7}]
    assert figures(name)["fix"] == said
    assert name not in data.never_kept().removeprefix("Spotter keeps no ").rstrip(".").replace(" or ", ", ").split(", ")


def test_what_spotter_keeps_no_figure_of_is_still_refused(figures):
    for name in ("pain", "blood pressure", "blood sugar", "menstrual cycle"):
        assert f"Spotter keeps no {name}" in str(figures([name, "food"])), name


def test_a_thing_they_have_is_pointed_to_its_figures(send, take, figures):  # noqa: F811
    ok(take("Morning pill", 1, holds=holds(100)))
    said = f"Zorbium {WHERE} amounts."
    assert "Zorbium" not in str(figures("zorbium"))  # held by a pill that is not named for it, so nobody tracks it yet
    track(send, 2)
    for name in ("zorbium", "my Zorbium", "zorbium this month", "zorbium by sleep"):
        assert figures(name)["fix"] == said, name
    beside = ok(figures(["zorbium", "food"]))
    assert beside["note"] == f"Not read: zorbium. {said}" and [r["show"] for r in beside["results"]] == ["food"]
    assert "get_data" not in str(figures("quellium"))


def test_a_joined_name_and_what_they_do_are_pointed_there_too_and_a_deleted_one_is_not(send, take, figures):  # noqa: F811
    ok(send(kind="thing", details={"name": "Zorbium", "follow": True, "unit": "mg"}))
    other = ok(send(kind="thing", details={"name": "Quellium", "follow": True, "unit": "mg"}))
    ok(send("edit_entry", kind="thing", entry_id=other["id"], details={"same_as": "Zorbium"}, revision=other["revision"]))
    assert figures("quellium")["fix"] == f"Zorbium {WHERE} amounts."
    track(send, ok(take("Sauna", 1))["new"][0]["id"])
    assert figures("sauna")["fix"] == f"Sauna {WHERE} taken."
    gone = ok(send(kind="thing", details={"name": "Vexite", "follow": True, "unit": "mg"}))
    assert figures("vexite")["fix"] == f"Vexite {WHERE} amounts."
    delete(send, gone["id"])
    assert "get_data" not in str(figures("vexite"))
