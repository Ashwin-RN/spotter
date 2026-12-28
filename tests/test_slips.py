"""A set far above everything lifted before waits for the person's yes (contract figures-phase-1, 1i): said, edited and sent
among others through the app's own MCP endpoint with every store switched, answered there and on the day's page. Synthetic
data only; no network."""
import html
import json
import re
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import agent_text, calllog, db, fitness_store, services, web, web_auth, weight_store
from app.services import account, consent, lifts, slips, weight
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_inputs import FORM_NUMBER, FORM_TEXT
from tests.test_rebirth_memory import DAY, NOW, ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures


def sets(*kgs, reps=5, lift="squat"):
    return [{"movement": lift, "weight": kg, "reps": reps} for kg in kgs]


def log(send, parts, n=0, **more):
    return send("log", kind="lifts", date=ago(n), parts=parts, **more)


def kept(uid) -> list[tuple]:
    """Every live set of the person: (lift, kg), in the order of the days and their sets."""
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.new_session() as s:
        rows = s.scalars(select(Set).join(Session).where(Session.user_id == uid, Session.deleted_at.is_(None))
                         .order_by(Session.date, Session.id, Set.id)).all()
        return [(row.exercise.name, row.weight_kg) for row in rows]


def waiting(uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(weight_store.pending).where(weight_store.pending.c.user_id == uid))


def yes(send, held):
    return send("log", **held["log_if_yes"])


def no(send, held):
    return send("log", **held["log_if_no"])


@pytest.fixture
def squats(send):
    """A person whose heaviest squat is 71 kg, 10 days ago."""
    ok(log(send, sets(60, 71), 10))
    return send


# ---------------------------------------------------------------- what the contract is about

def test_171_typed_for_71_is_in_no_best_goal_chart_figure_count_or_export_until_the_yes(squats):
    send = squats
    ok(send("set_goal", kind="lift", exercise="Back Squat", target_value=100, target_date=(DAY + timedelta(days=60)).isoformat()))
    before = {name: ok(send(name, **arguments)) for name, arguments in READS.items()}
    out = log(send, sets(171))
    assert out["error"] == "ask_first" and len(out["held"]) == 1
    assert kept(send.uid) == [("Back Squat", 60), ("Back Squat", 71)]
    assert {name: ok(send(name, **arguments)) for name, arguments in READS.items()} == before
    assert "171" not in json.dumps(before) and "171" not in exported(send.uid)

    done = ok(yes(send, out["held"][0]))
    assert (done["kind"], done["session"]["sets"][0]["weight_kg"]) == ("lift_session", 171)
    assert any("171 kg" in best["text"] for best in done["new_bests"])
    after = {name: json.dumps(ok(send(name, **arguments))) for name, arguments in READS.items()}
    assert "171" in after["get_progress"] and after["get_figures"] != json.dumps(before["get_figures"])
    assert "171" in exported(send.uid) and waiting(send.uid) == 0


READS = {"get_progress": {"exercise": "Back Squat"}, "get_goals": {}, "get_trends": {},
         "get_figures": {"show": ["Back Squat"], "over": "3m"},
         "get_data": {"area": "lift_sets", "from_date": ago(30)}, "what_is_logged": {}}


def exported(uid) -> str:
    """Every file of the person's own copy of their data, as one text."""
    return "\n".join(str(text) for text in services.export_data(uid)["files"].values())


def test_the_answer_alone_says_what_waits_why_what_to_ask_and_the_whole_call_for_each_answer(squats):
    out = log(squats, sets(171))
    [held] = out["held"]
    assert held["what"] == "Back Squat 1 \u00d7 5 at 171 kg on Thu 17 Dec"
    assert "71 kg" in held["why"] and "far above" in held["why"]
    for words in ("171 kg", "lb", "log_if_yes", "log_if_no", "ask once"):
        assert words in held["ask"]
    for name, action in (("log_if_yes", "confirm"), ("log_if_no", "cancel")):
        call = held[name]
        assert call["kind"] == "lifts" and set(call) == {"kind", "details", "key"}
        assert call["details"]["action"] == action and call["details"]["proposal"]
    assert held["what"] in out["message"] and held["ask"] == out["fix"]


def test_the_other_sets_are_saved_and_the_answer_says_which_wait(squats):
    out = ok(log(squats, sets(70, 171, 72)))
    assert [x["weight_kg"] for x in out["session"]["sets"]] == [70, 72]
    assert [x["set_number"] for x in out["session"]["sets"]] == [1, 3]
    assert "Not saved yet" in out["summary"] and "171 kg" in out["held"][0]["what"]
    done = ok(yes(squats, out["held"][0]))
    assert done["id"] == out["id"] and [x["weight_kg"] for x in done["session"]["sets"]] == [70, 171, 72]


def test_a_no_writes_nothing_and_the_right_number_is_logged_after_it(squats):
    [held] = log(squats, sets(171))["held"]
    assert ok(no(squats, held))["cancelled"] is True
    assert waiting(squats.uid) == 0 and yes(squats, held)["error"] == "proposal_expired"
    ok(log(squats, sets(71)))
    assert kept(squats.uid) == [("Back Squat", 60), ("Back Squat", 71), ("Back Squat", 71)]


# ---------------------------------------------------------------- what waits, and what does not

@pytest.mark.parametrize("had, sent, waits", [
    ([71], 106.5, False), ([71], 107, True),      # over 1.5 times, not at it
    ([6], 9, False), ([6], 10, True), ([6], 16, True), ([6], 17, True),  # small weights too: no least step in kg
    ([0], 20, False),                              # no weight above 0 yet: nothing to judge by
    ([71, 120], 171, False)])                      # the heaviest counts, not the last
def test_the_line_is_over_one_and_a_half_times_the_heaviest(send, had, sent, waits):
    ok(log(send, sets(*had), 5))
    out = log(send, sets(sent))
    assert (out.get("error") == "ask_first") is waits
    assert len(kept(send.uid)) == len(had) + (not waits)


def test_a_lift_with_no_history_in_the_last_365_days_does_not_wait(send):
    ok(log(send, sets(171), 400))
    ok(log(send, sets(50), 366))
    ok(log(send, sets(171)))
    ok(log(send, sets(100, lift="bench")))
    assert waiting(send.uid) == 0


def test_a_first_session_judges_the_next_even_in_one_call(send):
    items = [{"kind": "lifts", "parts": sets(71)}, {"kind": "lifts", "parts": sets(171)}]
    out = ok(send("log", items=items))
    assert kept(send.uid) == [("Back Squat", 71)] and len(out["held"]) == 1


def test_less_help_on_an_assisted_lift_a_band_and_wild_reps_do_not_wait(send):
    ok(log(send, sets(-40, lift="Assisted Pull-Up"), 5))
    ok(log(send, sets(-5, lift="Assisted Pull-Up")))
    ok(log(send, [{"movement": "Band Pull-Apart", "reps": 5}], 5))
    ok(log(send, [{"movement": "Band Pull-Apart", "reps": 50}]))
    assert waiting(send.uid) == 0


def test_a_hold_and_a_carry_wait_by_their_weight(send):
    for lift, more in (("Plank", {"time_s": 60}), ("Farmer's Carry", {"distance_m": 40})):
        ok(log(send, [{"movement": lift, "weight": 20, **more}], 5))
        assert log(send, [{"movement": lift, "weight": 120, **more}])["error"] == "ask_first"
        ok(log(send, [{"movement": lift, "weight": 20, **{k: 9 * v for k, v in more.items()}}]))


def test_a_dumbbell_pair_counted_as_one_is_asked_as_such(send):
    ok(log(send, sets(24, lift="Dumbbell Bench Press"), 5))
    [held] = log(send, sets(48, lift="Dumbbell Bench Press"))["held"]
    assert "48 kg in each hand" in held["ask"] and "both hands together" in held["ask"]


def test_pounds_taken_as_kg_wait_and_a_person_of_pounds_reads_pounds(send):
    ok(send("update_settings", weight_unit="lb"))
    ok(log(send, [{"movement": "squat", "weight_lb": 155, "reps": 5}], 5))
    [held] = log(send, [{"movement": "squat", "weight_kg": 155, "reps": 5}])["held"]
    assert "341.72 lb" in held["what"] or "341.7 lb" in held["what"]
    assert "155 lb" in held["why"] and "number in kg" in held["ask"]


def test_a_page_an_import_and_an_undo_are_not_held(squats):
    ok(lifts.log_lifts(squats.uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 171, "reps": 5}]}, "web"))
    assert waiting(squats.uid) == 0 and ("Back Squat", 171) in kept(squats.uid)


# ---------------------------------------------------------------- an edit

def edit(send, out, parts, **more):
    return send("edit_entry", kind="lift_session", entry_id=out["id"], revision=out["session"]["revision"], sets=parts, **more)


def as_sets(*kgs, lift="Back Squat"):
    return [{"exercise": lift, "weight_kg": kg, "reps": 5} for kg in kgs]


def test_an_edit_with_a_wild_set_waits_whole_and_the_session_stays_as_it_was_until_the_yes(squats):
    was = ok(log(squats, sets(60, 65)))
    out = edit(squats, was, as_sets(60, 171, 70), notes="felt good")
    stands = ok(squats("get_log", date=ago(0)))["days"][0]["sessions"][0]
    assert out["error"] == "ask_first" and [x["weight_kg"] for x in stands["sets"]] == [60, 65] and stands["notes"] == ""
    done = ok(yes(squats, out["held"][0]))
    assert [x["weight_kg"] for x in done["after"]["sets"]] == [60, 171, 70] and done["after"]["notes"] == "felt good"
    back = ok(squats("restore_entry", kind="lift_session", entry_id=was["id"], undo_edit=True, revision=done["after"]["revision"]))
    assert [x["weight_kg"] for x in back["entry"]["sets"]] == [60, 65]


def test_an_edit_that_only_makes_one_set_wild_changes_nothing_until_the_yes(squats):
    was = ok(log(squats, sets(71)))
    out = edit(squats, was, as_sets(171))
    assert out["error"] == "ask_first" and kept(squats.uid)[-1] == ("Back Squat", 71)
    assert ok(squats("get_log", date=ago(0)))["days"][0]["sessions"][0]["revision"] == was["session"]["revision"]
    ok(yes(squats, out["held"][0]))
    assert kept(squats.uid)[-1] == ("Back Squat", 171) and len(kept(squats.uid)) == 3


def test_an_edit_to_another_lift_with_only_a_wild_set_swaps_them_at_the_yes(squats):
    was = ok(log(squats, sets(60, lift="bench")))
    out = edit(squats, was, as_sets(171))
    assert out["error"] == "ask_first" and kept(squats.uid)[-1] == ("Bench Press", 60)
    assert ok(yes(squats, out["held"][0]))["after"]["sets"][0]["exercise"] == "Back Squat"
    assert kept(squats.uid)[-1] == ("Back Squat", 171) and len(kept(squats.uid)) == 3


def test_a_weight_the_session_already_holds_is_not_asked_about_again(squats):
    [held] = log(squats, sets(171))["held"]
    done = ok(yes(squats, held))
    ok(log(squats, sets(150), 0))
    assert waiting(squats.uid) == 0
    was = ok(squats("get_log", date=ago(0)))["days"][0]["sessions"][0]
    ok(squats("edit_entry", kind="lift_session", entry_id=done["id"], revision=was["revision"], sets=as_sets(171, 151)))
    assert waiting(squats.uid) == 0


def test_a_yes_to_an_edit_whose_session_has_moved_on_writes_nothing_and_says_how_it_stands(squats):
    was = ok(log(squats, sets(60, 65)))
    out = edit(squats, was, as_sets(60, 171, 70))
    now = ok(squats("edit_entry", kind="lift_session", entry_id=was["id"], revision=was["session"]["revision"], sets=as_sets(62, 66)))
    assert "held" not in now
    late = yes(squats, out["held"][0])
    assert late["error"] == "stale_revision" and [x["weight_kg"] for x in late["entry"]["sets"]] == [62, 66]
    assert kept(squats.uid)[2:] == [("Back Squat", 62), ("Back Squat", 66)] and waiting(squats.uid) == 0


def test_a_yes_to_an_edit_of_a_deleted_session_says_so_and_writes_nothing(squats):
    was = ok(log(squats, sets(60)))
    out = edit(squats, was, as_sets(171))
    ok(services.delete_entry(squats.uid, "lift_session", was["id"], "web"))
    assert "held" not in ok(squats("get_log", date=ago(0)))["days"][0]
    late = yes(squats, out["held"][0])
    assert late["error"] == "proposal_expired" and "deleted" in late["message"]
    assert len(kept(squats.uid)) == 2


# ---------------------------------------------------------------- waiting

def test_it_waits_with_no_end_through_the_sweep_and_a_change_of_choices(squats, monkeypatch):
    [held] = log(squats, sets(171), 1)["held"]
    later = NOW + timedelta(days=3)
    monkeypatch.setattr(db, "utcnow", lambda: later)
    calllog._delete_expired(later)
    with db.session_scope() as s:
        weight.invalidate(s, squats.uid)  # a note choice, a right or the sharing changed
    assert waiting(squats.uid) == 1
    [day] = ok(squats("get_log", date=ago(1)))["days"]
    assert day["held"] == [held] and "Not saved yet" in day["summary"]
    done = ok(yes(squats, held))
    assert done["session"]["date"] == ago(1) and "held" not in ok(squats("get_log", date=ago(1)))["days"][0]


def test_the_same_sets_sent_again_are_the_same_question_and_one_yes_saves_them_once(squats):
    first, second = log(squats, sets(171)), log(squats, sets(171))
    assert first["held"][0]["log_if_yes"] == second["held"][0]["log_if_yes"] and "already waiting" in second["held"][0]["note"]
    assert waiting(squats.uid) == 1
    ok(yes(squats, second["held"][0]))
    ok(yes(squats, second["held"][0]))  # the same call again: its first answer
    assert kept(squats.uid).count(("Back Squat", 171)) == 1


def test_a_kept_answer_sent_again_no_longer_asks_what_was_answered(squats):
    first = ok(log(squats, sets(70, 171), key="the-same-call"))
    assert ok(log(squats, sets(70, 171), key="the-same-call")) == first
    ok(no(squats, first["held"][0]))
    again = ok(log(squats, sets(70, 171), key="the-same-call"))
    assert "held" not in again and "Not saved yet" not in again["summary"] and again["id"] == first["id"]


def test_each_kind_of_yes_answers_its_own(squats):
    for n in range(1, 6):
        ok(squats("log", kind="bodyweight", date=ago(n), details={"kg": 80}))
    weigh = squats("log", kind="bodyweight", details={"kg": 95})
    [held] = log(squats, sets(171))["held"]
    lift = held["log_if_yes"]["details"]["proposal"]
    for kind, token, right in (("lifts", weigh["proposal"], "bodyweight"), ("bodyweight", lift, "lifts")):
        wrong = squats("log", kind=kind, key="an-answer-" + kind, details={"action": "confirm", "proposal": token})
        assert wrong["error"] == "invalid_confirmation" and f"kind {right}" in wrong["fix"]
    ok(squats("log", kind="bodyweight", key="the-weigh-in", details={"action": "confirm", "proposal": weigh["proposal"]}))
    assert waiting(squats.uid) == 1
    ok(yes(squats, held))


@pytest.mark.parametrize("more", [{"parts": sets(171)}, {"date": ago(1)}, {"notes": "x"}])
def test_an_answer_carries_nothing_else(squats, more):
    [held] = log(squats, sets(171))["held"]
    assert squats("log", **{**held["log_if_yes"], **more})["error"] == "invalid_confirmation"
    assert waiting(squats.uid) == 1


def test_an_answer_that_is_refused_leaves_the_question(squats):
    ok(log(squats, sets(*[70] * 59)))
    out = ok(log(squats, [*sets(70), *sets(171)]))
    full = yes(squats, out["held"][0])
    assert full["error"] == "sets_count_out_of_range" and waiting(squats.uid) == 1


def test_another_person_cannot_answer_it(squats, make_user):
    [held] = log(squats, sets(171))["held"]
    other = make_user(time_zone="UTC")
    consent.agree(other.id, consent.BOXES)
    out = weight.resolve(other.id, held["log_if_yes"]["details"]["proposal"], "confirm", "claude", "lifts")
    assert out["error"] == "proposal_expired" and waiting(squats.uid) == 1 and kept(other.id) == []


# ---------------------------------------------------------------- several entries in one call

def test_among_several_entries_the_rest_is_written_and_no_other_question_is_lost(squats):
    items = [{"kind": "lifts", "parts": sets(171)}, {"kind": "lifts", "parts": sets(70, 180), "date": ago(1)},
             {"kind": "food", "details": {"entries": [{"description": "rice", "kcal": 300}]}},
             {"kind": "lifts", "parts": sets(60, lift="bench")}]
    out = ok(squats("log", items=items))
    assert [r.get("waiting", False) for r in out["results"]] == [True, False, False, False]
    assert len(out["held"]) == 1 and "171 kg" in out["held"][0]["what"] and "180 kg" in out["held"][0]["what"]
    assert out["held"][0]["what"] in out["summary"]
    assert kept(squats.uid)[2:] == [("Back Squat", 70), ("Bench Press", 60)]
    done = ok(yes(squats, out["held"][0]))
    assert done["results"][0]["id"] == out["results"][3]["id"]  # into the day's session, which was not there when it was asked
    assert kept(squats.uid).count(("Back Squat", 171)) == kept(squats.uid).count(("Back Squat", 180)) == 1


def test_a_refused_call_of_several_keeps_no_question(squats):
    items = [{"kind": "lifts", "parts": sets(171)}, {"kind": "food", "details": {"entries": [{"description": "rice", "kcal": -5}]}}]
    assert "error" in squats("log", items=items)
    assert waiting(squats.uid) == 0


def test_an_item_of_edits_waits_the_same_way(squats):
    was = ok(log(squats, sets(60, 65)))
    out = ok(squats("edit_entry", items=[{"kind": "lift_session", "entry_id": was["id"], "revision": was["session"]["revision"],
                                          "sets": as_sets(62, 180)}]))
    assert len(out["held"]) == 1 and out["results"][0]["waiting"] is True and "undo" not in out
    assert kept(squats.uid)[2:] == [("Back Squat", 60), ("Back Squat", 65)]


# ---------------------------------------------------------------- the day's page, and the end of the record

def words(answer):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(answer.text)).split())


def form(answer):
    return re.search(r'action="(/day/[^"]+/sets)"', answer.text)[1], re.search(r'name="proposal" value="([^"]+)"', answer.text)[1]


def test_the_day_page_shows_it_with_a_yes_and_a_no(squats):
    client = squats.client
    assert "Is this right?" not in client.get(f"/day/{ago(0)}").text
    log(squats, sets(171))
    page = client.get(f"/day/{ago(0)}")
    assert "Back Squat 1 \u00d7 5 at 171 kg on Thu 17 Dec" in words(page) and "This is not saved yet." in words(page)
    assert "Yes, save it" in words(page) and "No, leave it out" in words(page)
    address, token = form(page)
    done = post(client, address, proposal=token, action="confirm")
    after = client.get(done.headers["location"])
    assert "Sets saved." in words(after) and "Is this right?" not in after.text and "171" in words(after)
    assert post(client, address, proposal=token, action="confirm").status_code == 409
    assert kept(squats.uid).count(("Back Squat", 171)) == 1


def test_a_no_on_the_day_page_leaves_it_out(squats):
    log(squats, sets(171))
    address, token = form(squats.client.get(f"/day/{ago(0)}"))
    done = post(squats.client, address, proposal=token, action="cancel")
    assert "Those sets are not saved." in words(squats.client.get(done.headers["location"]))
    assert waiting(squats.uid) == 0 and len(kept(squats.uid)) == 2


def test_a_malformed_post_from_the_card_saves_nothing_and_the_question_waits(squats):
    log(squats, sets(171))
    address, token = form(squats.client.get(f"/day/{ago(0)}"))
    before = kept(squats.uid)
    for bad in (*FORM_TEXT, *FORM_NUMBER, ""):
        for data in ({"proposal": bad, "action": "confirm"}, {"proposal": token, "action": bad}):
            r = post(squats.client, address, **data)
            assert r.status_code in (400, 409), (data, r.status_code)
    assert post(squats.client, "/day/never/sets", proposal=token, action="confirm").status_code == 404
    assert (kept(squats.uid), waiting(squats.uid)) == (before, 1)


@pytest.mark.parametrize("how", ["stop keeping my health data", "delete the account"])
def test_it_goes_with_the_health_data_and_with_the_account(squats, monkeypatch, how):
    async def none(subject):
        """No identity provider is asked in a test."""
    monkeypatch.setattr(web_auth, "delete_identity", none)
    log(squats, sets(171))
    assert waiting(squats.uid) == 1
    if how == "delete the account":
        assert account.delete_account(squats.uid)["deleted"] is True
    else:
        web.stop_health(squats.uid)
    assert waiting(squats.uid) == 0


def test_the_words_an_assistant_reads_give_the_rule_its_own_numbers():
    said = agent_text.SET_WAITS
    assert f"{slips.TIMES} times" in said and f"{slips.DAYS} days" in said and " kg" not in said
    assert len(agent_text.INSTRUCTIONS) < 4096
