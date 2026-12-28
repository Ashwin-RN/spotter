"""Undo that (contract switch, its note of 2026-12-28): what an assistant logged in the last hour goes in the chat, at the first call,
and anything else goes the way the person's setting says. Asked for through the connector. Synthetic data only; no network."""
from datetime import timedelta

import pytest

from app import db, services
from app.services import entries
from tests.test_first_chat_gaps import call, lifts, ok, site, switched  # noqa: F401 - fixtures

from .test_web import seam, web_client  # noqa: F401 - fixtures

LOGS = {
    "lifts": lifts("Bench Press", kg=60), "bodyweight": {"kind": "bodyweight", "details": {"kg": 80}},
    "measurement": {"kind": "measurement", "details": {"kind": "waist", "value": 84}},
    "food": {"kind": "food", "details": {"entries": [{"description": "dal", "portion": "a bowl", "kcal": 300, "estimated": True}]}},
    "cardio": {"kind": "cardio", "parts": [{"movement": "run", "minutes": 30}]},
    "day": {"kind": "day", "details": {"state": "rest"}},
    "climb": {"kind": "climb", "details": {"scale": "french", "grade": "6a", "attempts": 1, "completed": True}},
}


@pytest.fixture
def chat(site):
    client, token, uid, _ = site

    def ask(function, **sent):
        return call(client, token, function, **sent)
    ask.uid = uid
    return ask


def logged(chat, *items) -> list[dict]:
    return ok(chat("log", items=list(items)))["results"]


def undone(chat, row, **more) -> dict:
    return chat("delete_entry", kind=row["kind"], entry_id=row.get("id") or row["ids"][0], revision=row["revision"], **more)


def older(monkeypatch, by=entries.JUST_LOGGED):
    """The clock of a delete, an hour on."""
    now = db.utcnow() + by
    monkeypatch.setattr(entries.db, "utcnow", lambda: now)


@pytest.mark.parametrize("kind", LOGS)
def test_what_was_just_logged_goes_at_once_and_can_be_put_back(chat, kind):
    [row] = logged(chat, {**LOGS[kind], "date": "yesterday"})  # a day in the past, told just now
    out = ok(undone(chat, row))
    assert out["deleted"] is True and "links" not in out and "restore_entry" in out["note"]
    back = ok(chat("restore_entry", kind=row["kind"], entry_id=out["id"], revision=out["entry"]["revision"]))
    assert back["restored"] is True


@pytest.mark.parametrize("kind", LOGS)
def test_an_hour_on_it_goes_the_way_the_setting_says(chat, kind, monkeypatch):
    [row] = logged(chat, LOGS[kind])
    older(monkeypatch)
    out = undone(chat, row)
    assert out["deleted"] is False and out["links"]["delete"] and "confirm" not in out


def test_one_typed_on_the_web_and_a_saved_food_go_by_the_page(chat):
    typed = ok(services.log_bodyweight(chat.uid, {"kg": 80}, "web"))
    saved = ok(services.save_food(chat.uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude"))
    for kind, entry in (("bodyweight", typed["id"]), ("saved_food", saved["id"])):
        out = chat("delete_entry", kind=kind, entry_id=entry, revision=1)
        assert out["deleted"] is False and out["links"]["delete"], kind


def test_one_the_person_changed_since_goes_by_the_page(chat):
    [row] = logged(chat, LOGS["cardio"])
    edited = ok(services.edit_entry(chat.uid, "cardio_entry", row["id"], {"minutes": 40}, "web"))
    out = undone(chat, {**row, "revision": edited["after"]["revision"]})
    assert out["deleted"] is False and out["links"]["delete"]


def test_the_earlier_one_of_a_day_stands_again(chat):
    """A second waist or answer of a day took the place of the first: undone, the first is there, not nothing."""
    for first, second, read in (
            ({"kind": "waist", "value": 84}, {"kind": "waist", "value": 86}, "measurement"),
            ({"state": "rest"}, {"state": "trained"}, "day")):
        [had] = logged(chat, {"kind": read, "details": first})
        now = ok(chat("log", kind=read, details=second))
        assert now["replaced"]["id"] == had["id"], read
        row = {"kind": read, "id": now["id"], "revision": 1}
        out = ok(undone(chat, row))
        assert out["deleted"] is True and "stands again" in out["note"], read
        assert services.get_entry(chat.uid, read, had["id"])["entry"]["id"] == had["id"], read


def test_sets_added_to_a_workout_are_taken_back_and_never_the_whole_of_it(chat):
    [first] = logged(chat, lifts("Bench Press", kg=60))
    [more] = logged(chat, lifts("Back Squat", kg=100))
    assert more["id"] == first["id"]
    asked = undone(chat, more)
    assert asked["deleted"] is False and "undo_edit" in asked["note"] and asked["confirm"] and "links" not in asked
    ok(chat("restore_entry", kind="lifts", entry_id=more["id"], revision=more["revision"], undo_edit=True))
    [day] = ok(chat("get_log"))["days"]
    assert [x["exercise"] for x in day["sessions"][0]["sets"]] == ["Bench Press"]


def test_all_of_a_corrected_entry_goes_in_the_chat_on_a_yes(chat):
    [row] = logged(chat, LOGS["food"])
    now = ok(chat("edit_entry", kind="food", entry_id=row["ids"][0], revision=1, kcal=350))
    row = {**row, "revision": now["after"]["revision"]}
    asked = undone(chat, row)
    assert asked["deleted"] is False and ok(undone(chat, row, confirm=asked["confirm"]))["deleted"] is True


def test_a_food_whose_missing_protein_was_estimated_goes_at_once_and_one_whose_figure_moved_does_not(chat):
    """The note asks the assistant for its own estimate of a macro with a target: that is no change of what they said."""
    ok(chat("update_settings", protein_target_g=120))
    for later, gone in (({}, True), ({"kcal": 350}, False), ({"meal": "breakfast"}, False), ({"protein_g": 14}, False)):
        out = ok(chat("log", items=[{**LOGS["food"], "allow_repeat": True}]))["results"][0]
        entry = out["ids"][0]
        revision = ok(chat("edit_entry", kind="food", entry_id=entry, revision=1, protein_g=12, estimated=True))["after"]["revision"]
        if later:
            revision = ok(chat("edit_entry", kind="food", entry_id=entry, revision=revision, **later))["after"]["revision"]
        assert chat("delete_entry", kind="food", entry_id=entry, revision=revision)["deleted"] is gone, later


@pytest.mark.parametrize("kind", LOGS)
def test_a_call_with_no_revision_or_an_old_one_deletes_nothing(chat, kind):
    [row] = logged(chat, LOGS[kind])
    for sent, error in ((None, "missing_field"), (9, "stale_revision")):
        out = undone(chat, {**row, "revision": sent})
        assert out["error"] == error and out["revision"] == row["revision"], out
        assert services.get_entry(chat.uid, row["kind"], out["id"])["entry"]["deleted_at"] is None


def test_the_switch_still_holds(chat):
    [row] = logged(chat, LOGS["bodyweight"])
    ok(services.set_claude_can(chat.uid, "log"))
    assert undone(chat, row)["error"] == "not_allowed"
