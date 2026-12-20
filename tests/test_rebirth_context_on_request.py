"""Fitting notes on request (Stage 8, package B): context true on get_progress, its plateau review (plan true),
get_trends and get_goals, published only with every store switched. With keep and share both on at delivery, the
answer carries the notes that fit, whole, with context_complete and a cursor get_data area context reads on from.
Keep off, share off, not asked, or nothing that fits: no field, and the same bytes as a call that did not ask. Sharing
turned off between the read and the reply leaves no note. Synthetic data only; no network."""

import json

import pytest

from app import context_api, services
from app.services import memory
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, SHOULDER, _bench, choose, ok, person, raw, save, site, switched,
)
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

AIM = "Aim: a 100 kg bench by the summer."
TRAINING = "Trains at home on weekdays."
# Each exit, its arguments, and the note that fits it (a shoulder note fits the bench, an aim fits the goals).
EXITS = {
    "get_progress": ({"exercise": "Bench Press"}, SHOULDER),
    "plateau": ({"exercise": "Bench Press", "plan": True}, SHOULDER),
    "get_trends": ({}, SHOULDER),
    "get_goals": ({}, AIM),
}


def function(exit_name: str) -> str:
    return "get_progress" if exit_name == "plateau" else exit_name


def seed(uid):
    """The person's data each exit reads, and three notes: a shoulder constraint, an aim and a training fact."""
    _bench(uid)
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31",
                               "start_value": 80}, "claude"))


def notes(uid):
    ok(save(uid, SHOULDER, body_region="shoulders"))
    ok(save(uid, AIM, kind="intention", subject="aims"))
    ok(save(uid, TRAINING, kind="fact", subject="training"))


def both(client, token, exit_name) -> tuple[str, str]:
    """(the answer not asked, the answer asked with context true), each as the text the assistant reads."""
    arguments, _ = EXITS[exit_name]
    return (raw(client, token, function(exit_name), **arguments),
            raw(client, token, function(exit_name), **arguments, context=True))


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_keep_off_the_answer_is_the_same_bytes_as_not_asked(site, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    choose(uid, False, False)
    plain, asked = both(client, token, exit_name)
    assert asked == plain and "context" not in json.loads(asked)


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_keep_on_share_off_the_answer_is_the_same_bytes_as_not_asked(site, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    choose(uid, True, False)
    plain, asked = both(client, token, exit_name)
    assert asked == plain
    assert SHOULDER not in asked and AIM not in asked and "context" not in json.loads(asked)


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_both_on_and_no_note_the_answer_is_the_same_bytes_as_not_asked(site, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    plain, asked = both(client, token, exit_name)
    assert asked == plain


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_both_on_with_notes_the_fitting_ones_ride_whole_after_the_answer(site, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    arguments, fits = EXITS[exit_name]
    plain = call(client, token, function(exit_name), **arguments)
    asked = call(client, token, function(exit_name), **arguments, context=True)  # call checks the published schema
    texts = [n["text"] for n in asked["context"]]
    assert fits in texts and asked["context_complete"] is True
    assert "context_cursor" not in asked and "context_filters" not in asked
    assert {k: v for k, v in asked.items() if not k.startswith("context")} == plain
    assert list(asked)[-2:] == ["context", "context_complete"]
    if exit_name == "get_goals":
        assert texts == [AIM]  # aims only
    if exit_name == "get_trends":
        assert set(texts) == {SHOULDER, AIM, TRAINING}


def test_the_plateau_path_takes_the_shoulder_note_beside_its_review(site):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    asked = call(client, token, "get_progress", exercise="Bench Press", plan=True, context=True)
    assert "review" in asked and SHOULDER in [n["text"] for n in asked["context"]]


def test_climbing_and_no_lift_read_the_training_notes(site):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    for arguments in ({}, {"exercise": "climbing"}):
        asked = call(client, token, "get_progress", **arguments, context=True)
        assert [n["text"] for n in asked["context"]] == [TRAINING], arguments


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_sharing_turned_off_between_the_read_and_the_reply_leaves_no_note(site, monkeypatch, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    real = memory.relevant

    def turned_off(*args, **kwargs):
        out = real(*args, **kwargs)
        choose(uid, True, False)
        return out

    monkeypatch.setattr(memory, "relevant", turned_off)
    arguments, fits = EXITS[exit_name]
    text = raw(client, token, function(exit_name), **arguments, context=True)
    assert fits not in text and SHOULDER not in text and AIM not in text and "context" not in json.loads(text)


@pytest.mark.parametrize("exit_name", sorted(EXITS))
def test_sharing_turned_off_after_the_notes_were_picked_drops_the_whole_reply(site, monkeypatch, exit_name):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    real = memory.fitting

    def turned_off(*args, **kwargs):
        out = real(*args, **kwargs)
        assert out["context"]
        choose(uid, True, False)
        return out

    monkeypatch.setattr(memory, "fitting", turned_off)
    arguments, _ = EXITS[exit_name]
    dropped = json.loads(raw(client, token, function(exit_name), **arguments, context=True))
    assert dropped["error"] == "consent_required"
    assert SHOULDER not in json.dumps(dropped) and AIM not in json.dumps(dropped)


def test_the_cursor_reads_on_in_get_data_area_context_with_no_note_twice(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    for i in range(45):
        ok(save(uid, f"{i:02d} " + "x" * 900))
    asked = call(client, token, "get_trends", context=True)
    assert asked["context_complete"] is False and asked["context_cursor"]
    assert len(json.dumps(asked["context"], separators=(",", ":"), ensure_ascii=False).encode()) <= memory.BUDGET
    seen = [n["id"] for n in asked["context"]]
    cursor, filters = asked["context_cursor"], asked["context_filters"]
    while cursor:
        page = call(client, token, "get_data", area="context", cursor=cursor, **({"filters": filters} if filters
                                                                                 else {}))
        seen += [n["id"] for n in page["relevant"]]
        cursor = page.get("cursor")
    assert len(seen) == len(set(seen)) == 45


def test_a_lifts_cursor_reads_on_with_its_filters(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    for i in range(40):
        ok(save(uid, f"{i:02d} " + "x" * 900, body_region="shoulders"))
    asked = call(client, token, "get_progress", exercise="Bench Press", context=True)
    assert asked["context_complete"] is False and asked["context_filters"] == {"exercise": "Bench Press"}
    page = call(client, token, "get_data", area="context", filters=asked["context_filters"],
                cursor=asked["context_cursor"])
    assert page["complete"] is True
    assert len(asked["context"]) + len(page["relevant"]) == 40


def test_another_accounts_notes_never_ride_on_an_answer(site, make_user):
    client, token, uid, _ = site
    other = make_user(time_zone="UTC").id
    choose(other, True, True)
    ok(save(other, "Theirs: a sore knee."))
    seed(uid)
    choose(uid, True, True)
    for exit_name in EXITS:
        plain, asked = both(client, token, exit_name)
        assert asked == plain and "Theirs" not in asked


def test_without_context_true_no_answer_carries_a_note(site):
    client, token, uid, _ = site
    seed(uid)
    choose(uid, True, True)
    notes(uid)
    for exit_name, (arguments, _) in EXITS.items():
        text = raw(client, token, function(exit_name), **arguments)
        assert SHOULDER not in text and AIM not in text and "context" not in json.loads(text), exit_name


def test_the_review_context_adapter_keeps_its_own_notes(person):
    _bench(person)
    choose(person, True, True)
    ok(save(person, SHOULDER, body_region="shoulders"))
    review = ok(context_api.review(person, job="plateau", exercise="bench"))
    assert [n["text"] for n in review["evidence"]["context"]] == [SHOULDER]


def test_a_name_no_lift_matches_reads_the_training_notes_and_nothing_else(person):
    choose(person, True, True)
    ok(save(person, SHOULDER, body_region="shoulders"))
    assert memory.fitting(person, exercise="no such lift at all") == {}
    assert memory.fitting(person, subject="food") == {}
    ok(save(person, TRAINING, kind="fact", subject="training"))
    assert [n["text"] for n in memory.fitting(person, exercise="no such lift at all")["context"]] == [TRAINING]
