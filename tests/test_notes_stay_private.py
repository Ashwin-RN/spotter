"""No word of a private note leaves through any function. A person with a full record has notes that fit their lifts,
runs, food and weight: one of each kind, one ended, one deleted, one whose words were changed, and an aim they named as
what they work towards. Each holds words nobody else would say, in its text and in what it is about. Then sharing, or
keeping, goes off and every registered function is called: no such word is in an answer, a card, a refusal or a row of
the call log. With sharing on the same calls give them only where notes belong, which shows that the notes did fit.

CALLS is held against the server's own functions, so a new function fails here until it has a row. Through the app's own
MCP endpoint. Synthetic data only; no network."""

import json
import logging
from datetime import timedelta
from itertools import batched

import pytest
from sqlalchemy import select

from app import cards as card_page, db, mcp_server, pieces, services
from app.models import CallLog
from app.services import cards
from tests.conftest import claims, rpc, sign
from tests.live import revision_of
from tests.test_mcp import registered_tools
from tests.test_rebirth_memory import DAY, choose, notes, ok, raw, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

TODAY, LATER = DAY.isoformat(), (DAY + timedelta(days=60)).isoformat()
ODD = "qxz"  # in every word of a note here that must not leave, and in nothing that a call below sends


def ago(days: int) -> str:
    return (DAY - timedelta(days=days)).isoformat()


# The person's notes, by name: what log is sent.
NOTES = {
    "limit": {"text": "qxzlimit: no deep squats", "kind": "limit", "about": ["back squat", "knee", "qxzknee"],
              "lasts": "until changed"},
    "aim": {"text": "qxzaim: run with the children", "kind": "aim", "about": ["run", "qxzchildren"], "lasts": "until changed"},
    "trying": {"text": "qxztrying: dinner before 7", "kind": "trying", "about": ["food", "body weight", "qxzdinner"],
               "lasts": "until changed"},
    "fact": {"text": "qxzfact: a trip to the sea", "kind": "fact", "about": ["workouts", "qxztrip"], "lasts": "passing"},
    "ended": {"text": "qxzended: a sore heel", "kind": "limit", "about": ["run", "qxzheel"], "lasts": "until changed"},
    "deleted": {"text": "qxzdeleted: a bad week", "kind": "fact", "about": ["food", "qxzweek"], "lasts": "until changed"},
    "changed": {"text": "qxzbefore: late nights", "kind": "fact", "about": ["sleep", "qxznights"], "lasts": "until changed"},
}

QUESTIONS = ({"question": "How is my squat going, and what should I do next?", "about": ["back squat", "knee"]},
             {"question": "Why am I tired when I run?", "about": ["run", "sleep"]},
             {"question": "Am I eating enough?", "about": "food", "then": ago(20)},
             {"question": "How am I doing?"})


def calls(b) -> dict:
    """{function: the calls of it}, of the person's own record (b: the ids of it). Each change has a weigh-in of its own, and
    what reads the figures comes before what changes a note."""
    edited, together, removed, back = ({"kind": "bodyweight", "entry_id": entry} for entry in b["weigh_ins"])
    hidden = {"kind": "context", "entry_id": b["limit"], "revision": 1}
    gone = {"kind": "context", "entry_id": b["deleted"], "revision": 2}
    squat = {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight_kg": 105, "reps": 5}]}
    shown = ["lift squat" if name == "lift" else "run" if name == "activity" else name
             for name in (piece.name for piece in pieces.PIECES)]
    figures = [*({"show": list(names), "over": "all", "context": True} for names in batched(shown, 5)),
               {"show": ["progress", "trends", "day", "goals"], "context": True}, {"show": ["nothing of the kind"]},
               {"show": ["notes"]}, {"show": [f"notes:{TODAY}"]}, {"show": ["weight", "notes"]},
               *QUESTIONS, {"question": "Is it my knee?", "about": ["knee"], "card": False}]
    log = [squat, {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 31, "distance_km": 5}]},
           {"kind": "bodyweight", "details": {"kg": 79.4}},
           {"kind": "measurement", "details": {"kind": "sleep_hours", "value": 7}},
           {"kind": "climb", "details": {"scale": "V", "grade": "V4", "completed": True}},
           {"items": [{"kind": "food", "details": {"entries": [{"description": "Poha", "kcal": 250}]}}, squat]},
           {"kind": "context", "details": {"text": "Knees feel fine on the bike.", "kind": "fact", "about": ["knee", "run"],
                                           "lasts": "until changed"}},
           {"kind": "context", "details": {"text": "Knees again."}},  # what it is about is missing
           {"kind": "lifts", "parts": [{"movement": "Back Squat"}]}]  # refused
    log_reads = [{"days": 7}, {"date": TODAY}, {"before": TODAY}, {"date": "no day"}]
    return {
        "get_figures": figures, "whoami": [{}], "what_is_logged": [{}], "get_routines": [{}],
        "list_exercises": [{}, {"search": "squat"}, {"search": "knee"}],
        "guide": [{}, *({"topic": topic} for topic in ("log", "context", "plateau", "guides", "knee"))],
        "log": log, "write_log": log, "get_log": log_reads, "read_log": log_reads,
        "set_goal": [{"kind": "lift", "exercise": "Back Squat", "target_value": 150, "target_date": LATER},
                     {"amount_of": "protein", "target_value": 120}, {"text": "Feel better on stairs"}, {"kind": "no kind"}],
        "get_progress": [{}, {"context": True}, {"exercise": "Back Squat", "context": True}, {"plan": True},
                         {"exercise": "Outdoor Run", "context": True}, {"exercise": "climbing", "context": True}],
        "get_trends": [{}, {"context": True}], "get_goals": [{}, {"include_closed": True, "context": True}],
        "update_settings": [{"calorie_target_kcal": 2100}, {"time_zone": "nowhere"}],
        "edit_entry": [{**edited, "revision": 1, "kg": 79.9}, {**hidden, "text": "Any squat."}, {**hidden, "state": "done"},
                       {"items": [{**together, "revision": 1, "kg": 79.8}, {**hidden, "text": "Any squat."}]}],
        "delete_entry": [{**removed, "revision": 1}, hidden, {"about": "knee"}, {"about": ["run", "food"], "kind": "context"},
                         {"about": "sleep"}],
        "find_food": [{"query": "roti"}, {"query": "dinner"}],
        "save_food": [{"name": "Dal", "serving_label": "1 bowl", "kcal_per_serving": 180}],
        "import_entries": [{"rows": [{"kind": "bodyweight", "date": ago(90), "weight": 82}], "weight_unit": "kg"},
                           {"rows": [{"kind": "context", "date": ago(90), "notes": "An old note."}], "weight_unit": "kg"}],
        "set_look": [{"lead": "protein", "keep": True}], "send_feedback": [{"text": "The chart is small."}],
        "save_routine": [{"name": "Legs", "revision": b["routine_revision"],
                          "lifts": [{"exercise": "Back Squat", "sets": 3, "reps": 5}]}],
        "save_program": [{"name": "Base", "blocks": [{"weeks": 4, "days": [{"weekday": "monday", "routine": "Legs"}]}]}],
        "get_data": [*({"area": area} for area in ("lift_sets", "cardio", "weigh_ins", "measurements", "food", "goals", "climbs",
                                                   "context")),
                     {"area": "context", "view": "markdown"}, {"area": "context", "filters": {"query": "squats"}},
                     {"area": "context", "filters": {"about": "knee", "history": True}},
                     {"queries": [{"area": "weigh_ins"}, {"area": "context"}]}],
        "restore_entry": [{**back, "revision": 2}, gone, {**hidden, "undo_edit": True}],  # last: it brings a note back
    }


def recorded(client, token) -> dict:
    """A record every note above fits, and the notes, each saved by an assistant with sharing on: the ids of them."""
    def send(function, **arguments):
        return ok(json.loads(raw(client, token, function, **arguments)))
    for days in (28, 21, 14, 7, 1):
        send("log", kind="lifts", date=ago(days), parts=[{"movement": "Back Squat", "weight_kg": 100, "reps": 5}] * 3)
        send("log", kind="cardio", date=ago(days), parts=[{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}])
        send("log", kind="food", date=ago(days), details={"entries": [{"description": "Roti", "kcal": 300, "protein_g": 9}]})
        send("log", kind="measurement", date=ago(days), details={"kind": "sleep_hours", "value": 6})
        send("log", kind="bodyweight", date=ago(days), details={"kg": 80 + days / 10})
    weigh_ins = [send("log", kind="bodyweight", date=ago(days), details={"kg": 80})["id"] for days in (2, 3, 4, 5)]
    send("log", kind="climb", date=ago(3), details={"scale": "V", "grade": "V3", "completed": True})
    send("set_goal", kind="bodyweight", target_value=75, target_date=LATER)
    send("save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120)
    routine = send("save_routine", name="Legs", lifts=[{"exercise": "Back Squat", "sets": 3, "reps": 5}])
    ids = {name: send("log", kind="context", details=details)["id"] for name, details in NOTES.items()}
    send("edit_entry", kind="context", entry_id=ids["ended"], revision=1, state="resolved")
    send("delete_entry", kind="context", entry_id=ids["deleted"], revision=1)
    send("edit_entry", kind="context", entry_id=ids["changed"], revision=1, text="qxzafter: late nights again")
    send("delete_entry", kind="bodyweight", entry_id=weigh_ins[3], revision=1)
    send("update_settings", towards=[f"note:{ids['aim']}"])
    return {**ids, "weigh_ins": weigh_ins, "routine_revision": revision_of("routine", routine["id"])}


@pytest.fixture
def person(switched, web_client):  # noqa: F811
    """A signed-in person on a server that draws cards, with that record and sharing on."""
    options, clock = switched
    client = web_client(**options, cards=True)
    sign_in(client)
    user = only_user()
    uid, token = user.id, sign(claims(sub=user.subject), seed=False)
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    choose(uid, True, True)
    ids = recorded(client, token)
    clock[0] += timedelta(minutes=11)  # the writes above are no part of the calls' own 10 minutes
    assert notes(uid) == len(NOTES)
    return client, token, uid, ids


def answers(client, token, asked: dict) -> dict:
    """{function: [(what was sent, the whole reply as it goes over the wire)]}."""
    out = {}
    for function, each in asked.items():
        for sent in each:
            reply = rpc(client, "tools/call", {"name": function, "arguments": sent}, token=token)
            assert reply.status_code == 200, reply.text[-400:]
            assert ODD not in json.dumps(sent)
            out.setdefault(function, []).append((sent, reply.text))
    return out


def worked(text: str) -> bool:
    return not json.loads(text)["result"].get("isError")


def drawn(text: str) -> bool:
    """Whether a card's figures, and not the word for none, go along with a reply."""
    card = (json.loads(text)["result"].get("_meta") or {}).get(card_page.KEY)
    return bool(card) and card != cards.NOTHING


def call_log() -> str:
    with db.new_session() as s:
        return json.dumps([{c.name: getattr(row, c.name) for c in CallLog.__table__.columns}
                           for row in s.scalars(select(CallLog))], default=str)


def holding(out: dict) -> set[str]:
    return {function for function, each in out.items() for _, text in each if ODD in text.casefold()}


def test_every_registered_function_is_called(person):
    client, _, _, ids = person
    older = {"log", "get_log"}  # the names before write_log and read_log, which still answer
    assert set(calls(ids)) == set(registered_tools(client)) | {"write_log", "read_log"} and older <= set(calls(ids))


@pytest.mark.parametrize("keep, share", [(True, False), (False, False)], ids=["kept, not shared", "off"])
def test_no_word_of_a_private_note_is_in_any_answer_card_refusal_or_call_log_row(person, caplog, keep, share):
    client, token, uid, ids = person
    choose(uid, keep, share)
    caplog.set_level(logging.DEBUG)
    out = answers(client, token, calls(ids))
    for function, each in out.items():
        assert any(worked(text) for _, text in each), (function, each[0][1][:600])  # it was reached, not only refused
        for sent, text in each:
            assert ODD not in text.casefold(), (function, sent)
    assert {function for function, each in out.items() if any(drawn(text) for _, text in each)} >= set(mcp_server.CARDS)
    [beside] = [text for sent, text in out["get_figures"] if sent == {"show": ["weight", "notes"]}]
    assert [part["id"] for part in json.loads(beside)["result"]["_meta"][card_page.KEY]["card"]["parts"]] == ["weight"]
    assert any('"error"' in text for each in out.values() for _, text in each)
    listing = rpc(client, "tools/list", token=token).text + rpc(client, "resources/list", token=token).text
    can = rpc(client, "resources/read", {"uri": mcp_server.CAN_AND_CANT_URI}, token=token).text
    assert ODD not in listing + can
    assert ODD not in call_log() and ODD not in caplog.text


# Where notes belong: their own calls, the answers that take notes along, and a log, which says the notes that bear on it.
BELONG = {"log", "write_log", "get_data", "edit_entry", "delete_entry", "restore_entry", "get_figures", "get_progress",
          "get_trends", "get_goals", "get_routines"}


def test_with_sharing_on_the_same_calls_give_the_notes_where_they_belong_and_the_call_log_none(person, caplog):
    client, token, _, ids = person
    caplog.set_level(logging.DEBUG)
    out = answers(client, token, calls(ids))
    assert holding(out) == BELONG
    figures = " ".join(text for _, text in out["get_figures"])
    assert all(NOTES[name]["text"] in figures for name in ("limit", "aim", "trying", "fact"))
    assert all("qxzdeleted" not in text for function, each in out.items() if function != "restore_entry" for _, text in each)
    assert ODD not in call_log() and ODD not in caplog.text
