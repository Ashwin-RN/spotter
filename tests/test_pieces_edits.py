"""A change of several entries and its undo, and a change that comes too late (contract page, T7): through the app's own
MCP endpoint, every store switched. Synthetic data only; no network."""

import pytest

from app import services
from app.services import entries
from tests.conftest import claims, sign
from tests.test_calls_runner import change, everything, lift, meal, refused_items, rice, run_of, scale, tape
from tests.test_notes_surface import climb, day_rows
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_memory import DAY, choose, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SETS = [{"exercise": "Back Squat", "weight_kg": 105, "reps": 5}]
FIELDS = {"lift_session": {"sets": SETS}, "bodyweight": {"notes": "after breakfast"}, "measurement": {"value": 85},
          "food_entry": {"kcal": 250}, "cardio_entry": {"minutes": 35}, "climb": {"attempts": 4}}


@pytest.fixture
def held(site):
    """An entry of each kind, and send(function, **arguments): (send, {kind: id})."""
    client, token, uid, _ = site
    out = ok(call(client, token, "log", items=[lift(), scale(80), tape(84), meal(rice()), run_of()]))
    ids = {r["kind"]: r["id"] if "id" in r else r["ids"][0] for r in out["results"]}
    ids["climb"] = climb(uid)

    def send(function, **arguments):
        return call(client, token, function, **arguments)
    send.uid, send.client, send.token = uid, client, token
    return send, ids


def shown(send) -> dict:
    """Every entry of the day as get_log gives it, less its revision and times."""
    gone = ("revision", "updated_at", "logged_by", "source", "edited")

    def bare(x):
        if isinstance(x, dict):
            return {k: bare(v) for k, v in x.items() if k not in gone}
        return [bare(v) for v in x] if isinstance(x, list) else x
    return bare(day_rows(ok(send("get_log"))))


def test_one_call_changes_every_kind_and_its_undo_puts_back_exactly_that(held):
    send, ids = held
    # An earlier change of one, which the undo must leave.
    ok(send("edit_entry", kind="measurement", entry_id=ids["measurement"], revision=1, value=84.5))
    before = shown(send)
    revisions = {k: 2 if k == "measurement" else 1 for k in ids}
    sent = [change(k, i, revisions[k], **FIELDS[k]) for k, i in ids.items()]
    sent.append(change("food_entry", ok(send("log", **meal(rice(500))))["ids"][0], kcal=500))  # changes nothing
    before = shown(send)
    out = ok(send("edit_entry", items=sent, key="change-of-every-kind"))
    assert [r["changed"] for r in out["results"]] == [True] * 6 + [False] and len(out["undo"]) == 6
    assert {u["entry_id"] for u in out["undo"] if u["kind"] == "food_entry"} == {ids["food_entry"]}
    after = shown(send)
    assert all(after[k] != before[k] for k in before)
    undone = ok(send("restore_entry", items=out["undo"]))
    assert len(undone["results"]) == 6 and shown(send) == before
    again = ok(send("edit_entry", items=sent, key="change-of-every-kind"))
    assert again == out and shown(send) == before  # the call sent again changes nothing


@pytest.mark.parametrize("wrong", ["refused", "stale"])
def test_one_wrong_item_at_any_place_changes_nothing(held, wrong):
    send, ids = held
    good = [change(k, ids[k], **FIELDS[k]) for k in ("bodyweight", "food_entry", "cardio_entry")]
    if wrong == "stale":
        ok(send("edit_entry", kind="measurement", entry_id=ids["measurement"], revision=1, value=90))
    bad = change("measurement", ids["measurement"], value=9999 if wrong == "refused" else 86)
    before = everything()
    for place in range(4):
        out = send("edit_entry", items=[*good[:place], bad, *good[place:]])
        assert refused_items(out) == [place] and everything() == before
    if wrong == "stale":
        [e] = out["errors"]
        assert e["error"] == "stale_revision" and e["entry"]["value"] == 90 and e["revision"] == 2
        ok(send("edit_entry", items=[*good, {**bad, "revision": e["revision"]}]))
        assert shown(send)["measurement"][0]["value"] == 86


@pytest.mark.parametrize("many", [False, True], ids=["alone", "items"])
def test_an_undo_that_comes_too_late_never_invites_itself(held, many):
    send, ids = held
    out = ok(send("edit_entry", items=[change("measurement", ids["measurement"], value=85)]))
    ok(send("edit_entry", kind="measurement", entry_id=ids["measurement"], revision=2, value=86))
    [undo] = out["undo"]
    late = send("restore_entry", **({"items": [undo]} if many else undo))
    refusal = late["errors"][0] if many else late
    assert refusal["error"] == "stale_revision" and refusal["entry"]["value"] == 86
    assert refusal["message"].endswith(entries.CHANGED_SINCE_UNDO[0]) and entries.CHANGED_SINCE_UNDO[1] in late["fix"]
    assert "with this revision" not in str(late) and shown(send)["measurement"][0]["value"] == 86


@pytest.mark.parametrize("function", ["edit_entry", "delete_entry"])
def test_a_change_or_a_delete_that_comes_too_late_answers_with_the_entry_as_it_stands(held, function):
    send, ids = held
    ok(send("edit_entry", kind="food_entry", entry_id=ids["food_entry"], revision=1, kcal=250))
    late = {"kind": "food_entry", "entry_id": ids["food_entry"], "revision": 1}
    fields = {"kcal": 260} if function == "edit_entry" else {}
    out = send(function, **late, **fields)
    assert (out["error"], out["revision"], out["entry"]["kcal"]) == ("stale_revision", 2, 250)
    assert f"{out['message']} {out['fix']}" == " ".join(entries.CHANGED_SINCE)
    ok(send(function, **{**late, "revision": out["revision"]}, **fields))


STALE_NOTE = {"error": "stale_revision", "message": "This note changed.",
              "fix": "Read it again with get_data before making a change."}
NOT_SHARED = {"error": "not_allowed", "message": "This account does not let the assistant do this with notes.",
              "fix": "Only the person can change this, on Settings."}


@pytest.mark.parametrize("share, answer", [(True, STALE_NOTE), (False, NOT_SHARED)], ids=["shared", "private"])
def test_a_stale_note_answers_as_it_always_did_and_never_with_its_text(site, share, answer):
    """A refusal's words are followed, so a note's own words are never in one: a read of notes alone gives them."""
    client, token, uid, _ = site
    choose(uid, True, True)
    note = ok(call(client, token, "log", kind="context", details={"text": "Knee is sore", "about": ["body"],
                                                                    "lasts": "until changed"}))
    choose(uid, True, share)
    for function, more in (("edit_entry", {"text": "x"}), ("restore_entry", {"undo_edit": True}), ("restore_entry", {}),
                           ("delete_entry", {})):
        for kind in ("context", "note"):
            assert call(client, token, function, kind=kind, entry_id=note["id"], revision=7, **more) == answer


def test_another_accounts_entry_is_as_one_that_never_was(held, make_user):
    send, ids = held
    other = make_user(time_zone="UTC")
    token = sign(claims(sub=other.subject), seed=False)
    for function, more in (("edit_entry", {"notes": "x"}), ("restore_entry", {"undo_edit": True}), ("delete_entry", {})):
        for kind, i in ids.items():
            def answer(entry_id):
                return raw(send.client, token, function, kind=kind, entry_id=entry_id, revision=1, **more)
            assert answer(i) == answer(i + 5000).replace(str(i + 5000), str(i)), (function, kind)
    for function in ("edit_entry", "restore_entry"):
        out = [raw(send.client, token, function, items=[change(k, i + far, notes="x") if function == "edit_entry" else
                                                        change(k, i + far) for k, i in ids.items()]) for far in (0, 5000)]
        assert "105" not in out[0] and len(out[0]) == len(out[1])


def test_the_persons_own_page_for_an_entry_that_changed_is_as_it_was(held):
    """The web's own refusal of an old revision keeps its words: the entry as it stands is for an assistant."""
    send, ids = held
    ok(send("edit_entry", kind="measurement", entry_id=ids["measurement"], revision=1, value=85))
    out = services.edit_entry(send.uid, "measurement", ids["measurement"], {"value": 86, "revision": 1}, "web")
    assert out["error"] == "stale_revision" and "entry" not in out and "It changed since" not in str(out)
    assert "85" in page_of(send.client, f"/day/{DAY.isoformat()}")
