"""Stage 9, package PX-B: a person's own exercise made in chat, on the folded surface (the rebuild on, every store
switched). A name Spotter does not know, on a log of lifts or cardio or an import, is refused as before with one more
choice, to keep it as the person's own; log takes the person's say as details.own, import_entries as own. Nothing is
made without it. Off the folded surface details.own is refused as any unknown details key is, and import_entries
publishes no own. Also the import summary's heaviest set: a 0 is never a weight lifted. Synthetic data only; no
network; the clock is frozen at the neighbours' NOW."""

import json

import pytest
from sqlalchemy import select

from app import agent_text, db, rules
from app.models import Exercise, ExerciseAlias
from app.services import exercises_own as own_ex
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SLED = "Zorbo Sled Drive"
UNSURE = "Paused Sled Drive"  # a word of how it was done beside a listed lift's: asked about, not kept unasked
ROW = "Zorbo Rower Sprint"


def owned(uid):
    with db.new_session() as s:
        return [(e.name, e.kind, e.records, e.linked_id, e.retired)
                for e in s.scalars(select(Exercise).where(Exercise.user_id == uid).order_by(Exercise.id))]


def names_of(uid):
    with db.new_session() as s:
        return list(s.scalars(select(ExerciseAlias.words).where(ExerciseAlias.user_id == uid)))


def lifted(*sets):
    return [{"movement": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]


# ---------------------------------------------------------------- log: the offer, and nothing made on a guess

def test_an_unknown_lift_is_refused_with_the_choice_to_keep_it_and_nothing_is_made(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted((UNSURE, 60, 8)))
    assert out["error"] == "unknown_exercise"
    text = json.dumps(out)
    assert f"'{UNSURE}' is kept under that name" in text and "movement" not in out["fix"]
    assert f"details.own '{UNSURE}'" in text
    assert "Ask the person whether they mean one of these or something else" in text and "Never pick one on a guess" in text
    assert "When it is something else, send the same call again" in text and "say nothing of a list" in text
    assert owned(uid) == []


def test_the_offer_never_reaches_a_plain_word_or_a_name_too_long_to_keep(site):
    client, token, uid, _ = site
    word = call(client, token, "import_entries", rows=rows("Squat"), weight_unit="kg")  # a plain word: which one?
    assert "names more than one lift" in word["failed"][0]["message"]
    assert "own exercise" not in json.dumps(word["failed"]) and " in own" not in json.dumps(word["failed"])
    long_name = "Zorbo " + "x" * 70
    far = call(client, token, "log", kind="lifts", parts=lifted((long_name, 40, 5)))
    assert far["error"] == "unknown_exercise" and "own exercise" not in json.dumps(far)
    assert owned(uid) == []


def test_details_own_makes_the_lift_then_logs_the_set_under_it(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted((SLED, 60, 8), (SLED, 65, 6)),
               details={"own": SLED})
    assert "error" not in out, out
    assert out["summary"].startswith(f"{SLED} 60 kg \u00d7 8, 65 \u00d7 6 on ") and "Made" not in out["summary"]  # no word that it was new
    assert owned(uid) == [(SLED, "lift", "reps", None, False)]
    listed_now = call(client, token, "list_exercises", search="zorbo")["exercises"]
    assert [(e["name"], e["own"]) for e in listed_now] == [(SLED, True)]
    # Sent again, it is theirs already: nothing more is made, and the set goes in.
    again = call(client, token, "log", kind="lifts", parts=lifted((SLED, 70, 5)), details={"own": [SLED]},
                 date="2026-12-16")
    assert "error" not in again and not again["summary"].startswith("Made")
    assert len(owned(uid)) == 1


def test_a_hold_is_kept_as_a_lift_that_records_time(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=[{"movement": "Zorbo Wall Hold", "weight_kg": 0, "time_s": 45}],
               details={"own": "Zorbo Wall Hold"})
    assert "error" not in out, out
    assert owned(uid) == [("Zorbo Wall Hold", "lift", "time", None, False)]


def test_details_own_naming_no_part_is_refused_and_nothing_is_made(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted(("Back Squat", 100, 5)), details={"own": SLED})
    assert out["error"] == "invalid_field" and "details.own" in out["message"]
    shape = call(client, token, "log", kind="lifts", parts=lifted((SLED, 60, 5)), details={"own": 7})
    assert shape["error"] == "invalid_field" and "details.own" in shape["message"]
    assert owned(uid) == []


def test_details_own_on_a_name_spotters_list_takes_logs_the_listed_one(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted(("Bench Press", 80, 5)),
               details={"own": "Bench Press"})
    assert "error" not in out, out
    assert "Spotter's Bench Press: that one is used" in out["summary"]
    assert owned(uid) == []


def test_an_unknown_cardio_activity_is_offered_then_kept_on_the_persons_say(site):
    client, token, uid, _ = site
    first = call(client, token, "log", kind="cardio", parts=[{"movement": ROW, "minutes": 20}])
    assert first["error"] == "unknown_exercise" and f"details.own '{ROW}'" in json.dumps(first)
    assert owned(uid) == []
    kept = call(client, token, "log", kind="cardio", parts=[{"movement": ROW, "minutes": 20}],
                details={"own": ROW})
    assert "error" not in kept, kept
    assert kept["summary"].startswith(f"{ROW} on ") and "Made" not in kept["summary"]
    assert owned(uid) == [(ROW, "cardio", None, None, False)]


def test_details_own_is_refused_on_any_other_kind(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="bodyweight", details={"kg": 80, "own": SLED})
    assert out["error"] in ("invalid_field", "unknown_field"), out
    assert owned(uid) == []


# ---------------------------------------------------------------- import_entries

def rows(*names):
    return [{"kind": "lift_session", "date": "2026-12-01", "sets": [{"exercise": n, "weight": 50, "reps": 5}]}
            for n in names]


def test_an_import_offers_the_choice_and_own_keeps_the_names_said(site):
    client, token, uid, _ = site
    preview = call(client, token, "import_entries", rows=rows(SLED, "Back Squat"), weight_unit="kg")
    assert [n["name"] for n in preview["unknown_names"]] == [SLED]
    assert f"'{SLED}' in own" in preview["failed"][0]["fix"]
    assert owned(uid) == []
    kept = call(client, token, "import_entries", rows=rows(SLED, "Back Squat"), weight_unit="kg", own=[SLED])
    assert "error" not in kept, kept
    assert kept["unknown_names"] == [] and kept["failed"] == []
    assert kept["summary"].startswith(f"Made {SLED}, the person's own lift, recording reps.")
    assert owned(uid) == [(SLED, "lift", "reps", None, False)]


def test_an_import_refuses_own_naming_no_row(site):
    client, token, uid, _ = site
    out = call(client, token, "import_entries", rows=rows("Back Squat"), weight_unit="kg", own=[SLED])
    assert out["error"] == "invalid_field" and "rows" in out["message"]
    assert owned(uid) == []


def test_import_entries_publishes_own_with_its_words(site):
    client, token, _, _ = site
    tool = listed(client, token)["import_entries"]
    assert tool["inputSchema"]["properties"]["own"]["description"] == agent_text.IMPORT_OWN_WORDS
    assert "keep it as their own exercise" in tool["description"]


def test_the_offer_is_gone_once_the_call_is_over():
    assert rules.OFFER.get() is None
    with rules.offering("x '{name}'"):
        assert rules.OFFER.get() == "x '{name}'"
    assert rules.OFFER.get() is None


# ---------------------------------------------------------------- the import summary's heaviest set

def test_a_bodyweight_only_import_reports_no_heaviest_set(site):
    client, token, _, _ = site
    out = call(client, token, "import_entries", rows=[
        {"kind": "lift_session", "date": "2026-12-01", "sets": [{"exercise": "Push-Up", "weight": 0, "reps": 12}]}],
        weight_unit="kg")
    assert "error" not in out, out
    assert out["ranges"]["heaviest_set_kg"] is None
    assert "heaviest" not in out["summary"].lower() and "0 kg" not in out["summary"]


def test_an_assisted_lifts_help_is_never_the_heaviest_set(site):
    client, token, _, _ = site
    out = call(client, token, "import_entries", rows=[
        {"kind": "lift_session", "date": "2026-12-01", "sets": [
            {"exercise": "Assisted Pull-Up", "weight": -20, "reps": 8}, {"exercise": "Push-Up", "weight": 0,
                                                                         "reps": 10}]}], weight_unit="kg")
    assert "error" not in out, out
    assert out["ranges"]["heaviest_set_kg"] is None


def test_the_heaviest_set_is_still_the_heaviest_weight_lifted(site):
    client, token, _, _ = site
    out = call(client, token, "import_entries", rows=[
        {"kind": "lift_session", "date": "2026-12-01", "sets": [
            {"exercise": "Push-Up", "weight": 0, "reps": 10}, {"exercise": "Back Squat", "weight": 100, "reps": 5}]}],
        weight_unit="kg")
    assert out["ranges"]["heaviest_set_kg"] == 100
    assert "100 kg" in out["summary"]


def test_keep_named_takes_names_already_kept(site):
    _, _, uid, _ = site
    first = ok(own_ex.keep_named(uid, [(SLED, "lift", "reps", None)]))
    again = ok(own_ex.keep_named(uid, [(SLED, "lift", "reps", None)]))
    assert len(first["made"]) == 1 and again == {"made": [], "said": []}
    assert names_of(uid) == []


@pytest.mark.parametrize(("said", "lift"), [("paused bench", "Bench Press"), ("slow eccentric squat", "Back Squat"),
                                            ("bench press paused", "Bench Press"), ("tempo RDL", "Romanian Deadlift")])
def test_a_name_with_a_word_of_how_it_was_done_is_told_its_lift_first_and_where_the_word_goes(site, said, lift):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted((said, 60, 8)))
    assert out["error"] == "unknown_exercise" and out["errors"][0]["closest"][0] == lift
    assert out["fix"].startswith(f"Closest names: {lift}") and agent_text.HOW_DONE in out["fix"]
    assert owned(uid) == []


def test_the_lift_some_of_the_words_name_takes_no_close_name_s_place(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="lifts", parts=lifted(("one-arm bent rows", 30, 8)))
    assert {"Dumbbell Row", "Single-Arm Cable Row"} <= set(out["errors"][0]["closest"]) and owned(uid) == []
