"""The first call an assistant makes, with nothing before it (contract calls, T3 and T12): any kind, written once on the
person's own day and in their own unit; the refusal of an account with no time zone; a weigh-in with no mode; what is
offered once, on the first entry an account ever held; and a number with no unit in an edit. Through the app's own MCP
endpoint, every store switched. Synthetic data only; no network."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import agent_text, db, services
from app.models import User
from app.weight_store import Weight
from tests.conftest import claims, sign
from tests.test_calls_runner import everything
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, choose, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

TODAY = DAY.isoformat()
# A first message of each kind, a number with no unit where the kind has one: (the call, get_log's name for its entries).
FIRST = {
    "lifts": ({"kind": "lifts", "parts": [{"movement": "bench press", "weight": 60, "reps": 8}]}, "sessions"),
    "bodyweight": ({"kind": "bodyweight", "details": {"weight": 80}}, "weigh_ins"),
    "measurement": ({"kind": "waist", "details": {"value": 84}}, "measurements"),
    "food": ({"kind": "food", "details": {"entries": [{"description": "dal", "kcal": 300, "estimated": False}]}}, "food"),
    "cardio": ({"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30, "distance": 5}]}, "cardio"),
}


def units(uid, weight="lb", distance="mi"):
    ok(services.update_settings(uid, {"weight_unit": weight, "distance_unit": distance}, "web"))


def no_zone(uid):
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(time_zone=None))


def held(uid) -> list:
    with db.new_session() as s:
        return [(w.date, w.kg) for w in s.scalars(select(Weight).where(
            Weight.user_id == uid, Weight.deleted_at.is_(None)).order_by(Weight.id))]


def day_of(client, token, **arguments) -> dict:
    return ok(call(client, token, "get_log", **arguments))["days"][0]


@pytest.mark.parametrize("unit", ["kg", "lb"])
@pytest.mark.parametrize("kind", FIRST)
def test_a_first_call_of_any_kind_is_written_once_on_the_right_day_in_the_right_unit(site, kind, unit):
    client, token, uid, _ = site
    if unit == "lb":
        units(uid)
    sent, _name = FIRST[kind]
    out = ok(call(client, token, "log", **sent))
    assert not out.get("duplicate")
    day = day_of(client, token)
    assert day["date"] == TODAY
    if kind == "lifts":
        [session] = day["sessions"]
        [row] = session["sets"]
        assert row["weight_kg"] == (60 if unit == "kg" else 27.22) and row["reps"] == 8
    elif kind == "bodyweight":
        assert held(uid) == [(DAY, 80 if unit == "kg" else pytest.approx(80 * 0.45359237))]
    elif kind == "cardio":
        [run] = day["cardio"]
        assert run["distance_km"] == (5 if unit == "kg" else 8.05)
    else:
        assert ("84" if kind == "measurement" else "300") in str(day)


@pytest.mark.parametrize("arguments", [
    *(sent for sent, _ in FIRST.values()),
    {"items": [FIRST["food"][0], FIRST["bodyweight"][0]]},
    {"kind": "context", "details": {"text": "Left shoulder is sore", "subject": "body"}},
], ids=[*FIRST, "items", "context"])
def test_with_no_time_zone_every_kind_is_refused_with_the_whole_way_out_and_nothing_is_written(site, arguments):
    client, token, uid, _ = site
    choose(uid, True, True)
    no_zone(uid)
    out = call(client, token, "log", **arguments, key="no-zone-key-1")
    assert out["error"] == "time_zone_not_set" and out["fix"] == agent_text.NO_ZONE
    ok(call(client, token, "update_settings", time_zone="Asia/Kolkata"))
    assert not ok(call(client, token, "log", **arguments, key="no-zone-key-1")).get("duplicate")  # the key is still free


def test_two_weigh_ins_with_no_mode_are_both_kept(site):
    client, token, uid, _ = site
    first = ok(call(client, token, "log", kind="bodyweight", details={"weight": 80}))
    second = ok(call(client, token, "log", kind="bodyweight", details={"weight": 80.6}))
    assert first["id"] != second["id"] and held(uid) == [(DAY, 80), (DAY, 80.6)]


@pytest.mark.parametrize("answer", ["confirm", "cancel"])
def test_a_yes_and_a_no_to_a_weigh_in_that_waits_still_work_with_no_mode(site, answer):
    client, token, uid, _ = site
    for back in (2, 1):
        ok(services.log_bodyweight(uid, {"kg": 80, "date": (DAY - timedelta(days=back)).isoformat(),
                                         "mode": "reading"}, "web"))
    asked = call(client, token, "log", kind="bodyweight", details={"weight": 90}, key="far-off-weight-1")
    assert asked["error"] == "ask_first" and "Tell the person the weight" in asked["fix"]
    yes = {"action": answer, "proposal": asked["proposal"]}
    refused = call(client, token, "log", kind="bodyweight", details=yes)
    assert refused["error"] == "invalid_key" and "Send the same call with a key" in refused["fix"]
    out = ok(call(client, token, "log", kind="bodyweight", details=yes, key="far-off-weight-2"))
    assert len(held(uid)) == (3 if answer == "confirm" else 2)
    assert (out.get("cancelled") is True) == (answer == "cancel")


def test_a_note_on_no_day_is_never_given_one(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    loose = call(client, token, "log", kind="context", details={"text": "Slept badly"})
    assert loose["error"] == "ask_first" and "today" in loose["fix"]
    said = ok(call(client, token, "log", kind="context", date="today", details={"text": "Slept badly"}))
    assert said["note"]["effective_on"] == TODAY


def test_the_first_entry_offers_the_setup_once_and_again_never(site):
    client, token, uid, _ = site
    food = FIRST["food"][0]
    first = ok(call(client, token, "log", **food, key="the-first-entry-1"))
    assert first["first_log"] == agent_text.FIRST_LOG
    assert call(client, token, "log", **food, key="the-first-entry-1") == first  # the call sent again: its own answer
    assert "first_log" not in ok(call(client, token, "log", **food))  # a duplicate
    assert "first_log" not in ok(call(client, token, "log", **FIRST["bodyweight"][0]))
    # Deleted, it was still the first: a person who has seen the offer is not new again.
    ok(services.delete_entry(uid, "food_entry", first["ids"][0], "web"))
    with db.new_session() as s:
        [scale] = s.scalars(select(Weight.id).where(Weight.user_id == uid))
    ok(services.delete_entry(uid, "bodyweight", scale, "web"))
    assert "first_log" not in ok(call(client, token, "log", **FIRST["lifts"][0]))


def test_the_offer_comes_with_items_too_and_only_when_something_was_written(site):
    client, token, uid, _ = site
    refused = call(client, token, "log", items=[FIRST["food"][0], {"kind": "food", "details": {}}])
    assert "error" in refused and "first_log" not in refused
    out = ok(call(client, token, "log", items=[FIRST["food"][0], FIRST["lifts"][0]]))
    assert out["first_log"] == agent_text.FIRST_LOG and len(out["results"]) == 2
    assert "first_log" not in ok(call(client, token, "log", items=[FIRST["bodyweight"][0]]))


@pytest.mark.parametrize("share", [True, False], ids=["shared", "private"])
def test_a_note_is_never_the_first_entry_and_never_carries_the_offer(site, share):
    client, token, uid, _ = site
    choose(uid, True, share)
    out = ok(call(client, token, "log", kind="context", details={"text": "Left shoulder is sore", "subject": "body"}))
    assert "first_log" not in out
    if not share:
        from app.services import memory
        assert out == memory.saved_privately()
    assert ok(call(client, token, "log", **FIRST["food"][0]))["first_log"] == agent_text.FIRST_LOG


# ---------------------------------------------------------------- a number with no unit, corrected (T12)

def test_a_weigh_in_in_stones_is_logged_and_corrected_in_stones(site):
    client, token, uid, _ = site
    first = ok(call(client, token, "log", kind="bodyweight", details={"weight": "12 st 4 lb"}))
    assert held(uid) == [(DAY, pytest.approx(172 * 0.45359237))]
    out = ok(call(client, token, "edit_entry", kind="bodyweight", entry_id=first["id"], revision=first["revision"],
                  weight="12 st 6 lb"))
    assert out["revision"] == 2 and held(uid) == [(DAY, pytest.approx(174 * 0.45359237))]


@pytest.mark.parametrize("unit, kg, km", [("kg", 62.5, 6), ("lb", 28.35, 9.66)])
def test_a_sets_weight_and_a_runs_distance_are_corrected_in_the_persons_unit(site, unit, kg, km):
    client, token, uid, _ = site
    if unit == "lb":
        units(uid)
    lift = ok(call(client, token, "log", **FIRST["lifts"][0]))
    run = ok(call(client, token, "log", **FIRST["cardio"][0]))
    ok(call(client, token, "edit_entry", kind="lifts", entry_id=lift["id"], revision=lift["revision"],
            sets=[{"exercise": "Bench Press", "weight": 62.5, "reps": 8}]))
    ok(call(client, token, "edit_entry", kind="cardio", entry_id=run["id"], revision=run["revision"], distance=6))
    day = day_of(client, token)
    assert day["sessions"][0]["sets"][0]["weight_kg"] == kg and day["cardio"][0]["distance_km"] == km


def test_a_distance_sent_as_null_in_an_edit_clears_it(site):
    client, token, _, _ = site
    run = ok(call(client, token, "log", **FIRST["cardio"][0]))
    ok(call(client, token, "edit_entry", kind="cardio", entry_id=run["id"], revision=run["revision"], distance=None))
    assert day_of(client, token)["cardio"][0]["distance_km"] is None


@pytest.mark.parametrize("said, back", [("today", 0), ("yesterday", 1), ("3 days ago", 3)])
def test_a_day_in_words_is_the_persons_own(site, said, back):
    client, token, uid, _ = site
    ok(call(client, token, "log", **FIRST["bodyweight"][0], date=said))
    assert held(uid)[0][0] == DAY - timedelta(days=back)
    assert day_of(client, token, date=said)["date"] == (DAY - timedelta(days=back)).isoformat()


@pytest.mark.parametrize("sent", ["2026-12-18", "2020-01-01", "last week", "2026-02-30"])
def test_every_refusal_of_a_day_says_today_and_its_weekday(site, sent):
    client, token, *_ = site
    for arguments in ({**FIRST["food"][0], "date": sent}, {"items": [{**FIRST["food"][0], "date": sent}]}):
        out = call(client, token, "log", **arguments)
        assert "error" in out and f"{DAY:%A} {TODAY}" in f"{out['message']} {out['fix']}", out


def test_a_bodyweight_lift_with_no_weight_is_written_as_zero_through_log_alone(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="lifts", parts=[{"movement": "pull up", "reps": 8}]))
    session = day_of(client, token)["sessions"][0]
    assert session["sets"][0]["weight_kg"] == 0
    # The same sets with no weight are refused as before by every other way in (rules.check_session's no_load).
    alone = services.log_lifts(uid, {"sets": [{"exercise": "Pull-Up", "reps": 8}]}, "claude")
    edited = call(client, token, "edit_entry", kind="lifts", entry_id=session["id"], revision=session["revision"],
                  sets=[{"exercise": "Pull-Up", "reps": 9}])
    brought = services.import_entries(uid, {"rows": [{"kind": "lifts", "date": TODAY, "sets": [
        {"exercise": "Pull-Up", "reps": 8}]}], "weight_unit": "kg"}, "claude")
    for out in (alone, edited):
        assert "error" in out and "weight" in out["message"], out
    assert "weight" in str(brought), brought
    from app import context_precision
    named = context_precision.record(uid, kind="set", on=TODAY, exercise="Pull-Up", session_id=session["id"],
                                     set_number=2, reps=8)
    assert "error" in named or "errors" in named, named
    assert raw(client, token, "get_log").count('"reps":8') == 1


# ---------------------------------------------------------------- a note said in details

HEARD, OTHER = "slept badly before it", "felt strong all the same"
READ = ("lifts", "bodyweight", "measurement", "cardio")  # food's own could be for any of its entries


def noted(kind, note=HEARD, **more) -> dict:
    """The first call of the kind with the note in details, where no field of that name is."""
    sent = FIRST[kind][0]
    return {**sent, "details": {**sent.get("details", {}), "notes": note}, **more}


def held_notes(answer, kind) -> list:
    day = answer["days"][0]
    rows = {"lifts": "sessions", "bodyweight": "readings", "measurement": "measurements", "cardio": "cardio"}[kind]
    return [entry["notes"] for entry in day[rows]]


@pytest.mark.parametrize("kind", READ)
def test_a_note_in_details_is_the_entrys_note_and_one_in_both_places_is_one(site, kind):
    client, token, *_ = site
    ok(call(client, token, "log", **noted(kind)))
    assert held_notes(ok(call(client, token, "get_log")), kind) == [HEARD]
    ok(call(client, token, "log", **noted(kind, notes=HEARD, date="yesterday")))
    assert held_notes(ok(call(client, token, "get_log", date="yesterday")), kind) == [HEARD]


@pytest.mark.parametrize("kind", FIRST)
def test_two_notes_that_differ_are_refused_and_so_is_one_in_a_foods_details(site, kind):
    client, token, *_ = site
    raw(client, token, "whoami")  # the account's row takes its sign-in's issuer on the first call
    before = everything()
    out = call(client, token, "log", **noted(kind, notes=OTHER))
    if kind != "food":
        assert "are one thing, sent with two values." in out["message"]
    else:
        assert out == call(client, token, "log", **noted(kind)) and "details.notes" in out["message"], out
    assert out["error"] == "invalid_field" and everything() == before


@pytest.fixture
def off(web_client):
    """A signed-in account on the surface with the switch off: (client, token, user id)."""
    client = web_client()
    sign_in(client)
    user = only_user()
    return client, sign(claims(sub=user.subject), seed=False), user.id


def refused_as_before(surface):
    client, token, uid = surface
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    raw(client, token, "whoami")
    before = everything()
    old = {"lifts": {"parts": [{"movement": "bench press", "weight_kg": 60, "reps": 8}]},
           "bodyweight": {"details": {"kg": 80}},
           "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}]}}
    for kind in FIRST:
        sent = {**noted(kind), **{k: v for k, v in old.get(kind, {}).items() if k == "parts"}}
        if kind == "bodyweight":
            sent["details"] = {"kg": 80, "notes": HEARD}
        out = call(client, token, "log", **sent)
        said = ("details.notes: notes goes at the top of log, beside kind." if kind in ("lifts", "cardio") else
                f"'details.notes' is not a field {sent['kind'] if kind != 'measurement' else kind} takes in details.")
        assert out["error"] == "invalid_field" and out["message"] == said, out
    assert everything() == before


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_a_surface_not_folded_refuses_a_note_in_details_for_every_kind(mixed):
    refused_as_before(mixed)


@pytest.mark.old_side
def test_with_the_switch_off_a_note_in_details_is_refused_for_every_kind(off):
    refused_as_before(off)
