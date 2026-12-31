"""Something a person takes or does, over the app's own MCP endpoint: logged, told apart from what it holds, changed, deleted and
brought back (app/services/taken.py). Every name and figure is made up. No network; in-process clients only."""
import json
import re

import pytest
from sqlalchemy import func, select

from app import db, formatting, thing_store
from app.models import User
from app.services import cards, entries
from app.thing_store import Amount, Tally, Thing
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

UNKNOWN = [{"name": "Zorbium", "amount": None, "unit": "mg"}]


def holds(amount, unit: str = "mg", name: str = "Zorbium", source: str | None = "label") -> list[dict]:
    return [{"name": name, "amount": amount, "unit": unit, **({"from": source} if source else {})}]


@pytest.fixture
def send(site):  # noqa: F811
    http, token, uid, _ = site

    def sent(function: str = "write_log", **arguments) -> dict:
        return json.loads(raw(http, token, function, **arguments))
    sent.uid = uid
    return sent


@pytest.fixture
def take(send):
    def one(name: str = "Zorb pill", count=None, *, more: dict | None = None, **details) -> dict:
        return send(kind="taken", details={"name": name, **({} if count is None else {"count": count}), **details}, **(more or {}))
    return one


def every(model, uid) -> list:
    with db.new_session() as s:
        rows = s.scalars(select(model).where(model.user_id == uid).order_by(model.id)).all()
        s.expunge_all()
        return rows


def total(uid, entry_id: int) -> list[tuple]:
    """What an entry holds: (value, source, as said, its unit, per)."""
    with db.new_session() as s:
        return [(a.value, a.source, a.said_value, a.said_unit, a.said_per) for a in thing_store.amounts_of(s, [s.get(Tally, entry_id)])[entry_id]]


# ---------------------------------------------------------------- logging one

def test_a_name_alone_logs_nothing_and_says_so(send, take):
    for name in ("Zorb pill", "Zorb pill"):  # one nobody has, and then one they have
        out = take(name)
        assert (out["error"], out["message"]) == ("missing_field", "No count was sent for Zorb pill.")
        assert out["fix"] == "Nothing was saved. Send details.count if they said how many they took. Otherwise ask."
        ok(take(name, 1)) if not every(Tally, send.uid) else None
    assert len(every(Tally, send.uid)) == 1
    out = take("Quell pill", holds=UNKNOWN)  # what it holds, with no figure, is no news of it either
    assert out["error"] == "missing_field" and [thing.name for thing in every(Thing, send.uid)] == ["Zorb pill"]


def test_2_pills_are_kept_with_what_is_not_known(send, take):
    out = ok(take("Zorb pill", 2, form="pill", holds=UNKNOWN))
    assert out["kind"] == "taken" and out["duplicate"] is False
    assert (out["entry"]["name"], out["entry"]["count"], out["entry"]["form"]) == ("Zorb pill", 2, "pill")
    assert out["summary"].startswith("Logged Zorb pill, 2 × pill, ")
    assert total(send.uid, out["id"]) == [(None, "none", None, None, None)]
    assert out["note"].startswith(
        "How much Zorbium 1 × pill holds is not known. Ask once for the product or its label. If they cannot say, do not leave it: "
        "send your estimate of a usual one, kind taken, the same name, holds with from: estimate and no count, so that nothing is "
        "logged twice. Say in your reply that it is an estimate.")
    again = ok(take("zorb pills", 1))  # the next one: asked before, and the form is the thing's own
    assert again["entry"]["form"] == "pill" and again["note"] == (
        "How much Zorbium 1 × pill holds is still not known, and they were asked before. Send your estimate of a usual one now: kind "
        "taken, the same name, holds with from: estimate and no count. Say in your reply that it is an estimate.")


def test_what_a_pill_holds_can_be_sent_with_no_second_log(send, take):
    first, second = ok(take("Zorb pill", 2, form="pill", holds=UNKNOWN)), ok(take("Zorb pill", 1))
    out, on = ok(take("Zorb pill", holds=holds(100, source="estimate"))), every(Tally, send.uid)[0].date
    assert out["summary"] == ("Nothing more was logged. Kept: what 1 × pill of Zorb pill holds. 2 logged before, on "
                              f"{formatting.day(on, on)}, now have it too. Tell them. "
                              "It holds 100 mg of Zorbium, estimated.")
    assert "note" not in out and out["kind"] == "thing"
    assert len(every(Tally, send.uid)) == 2
    assert [total(send.uid, x["id"])[0][:2] for x in (first, second)] == [(200, "estimate"), (100, "estimate")]
    # logging only adds: a figure where there is one is refused, by the id and revision an edit takes
    refused = take("Zorb pill", holds=holds(400))
    thing = next(row for row in every(Thing, send.uid) if row.name == "Zorb pill")
    assert (refused["error"], refused["message"]) == (
        "already_known", f"Zorb pill (id {thing.id}) already holds 100 mg Zorbium.")
    assert refused["fix"] == (f"Nothing was saved. Only if the person gave a different amount: edit_entry, kind thing, entry_id {thing.id}, "
                              f"revision {thing.revision}, with the new amount in holds.")
    assert every(Thing, send.uid)[0].revision == thing.revision


def test_a_figure_sent_with_a_count_is_learned_where_none_was_known_and_else_is_that_entry_s_own(send, take):
    first = ok(take("Zorb pill", 2, holds=UNKNOWN))
    second = ok(take("Zorb pill", 2, holds=holds(200), per=2, more={"date": "yesterday"}))
    assert total(send.uid, second["id"]) == [(200, "label", 200, "mg", 2)] and total(send.uid, first["id"])[0][0] == 200
    on = every(Tally, send.uid)[0].date
    assert f"1 logged before, on {formatting.day(on, on)}, now has it too. Tell them." in second["note"]
    other = ok(take("Zorb pill", 2, holds=holds(400, source="said")))  # of 1, so both of them hold it
    assert total(send.uid, other["id"]) == [(800, "said", 400, "mg", None)]
    assert other["summary"].endswith(": 800 mg of Zorbium (400 mg for 1).")
    third = ok(take("Zorb pill", 3))
    assert total(send.uid, third["id"])[0][0] == 300  # 1 of it still holds 100


def test_the_answer_says_the_figure_and_unit_as_they_were_sent(send, take):
    ok(take("Zorb pill", 1, holds=holds(5, "mg")))
    out = ok(take("Quell drops", 1, form="drop", holds=holds(50, "mcg")))  # kept in mg, and said as it was sent too
    assert total(send.uid, out["id"]) == [(0.05, "label", 50, "mcg", None)]
    assert out["summary"].endswith(": 0.05 mg of Zorbium (50 mcg for 1).")
    out = ok(take("Vexa tablet", 3, form="tablet", holds=holds(200, "mg", source="web"), per=2))
    assert out["summary"].endswith(": 300 mg of Zorbium (200 mg per 2), estimated.")
    assert ok(take("Plain pill", 1, holds=holds(7, "mg")))["summary"].endswith(": 7 mg of Zorbium.")


def test_a_figure_with_no_mark_is_an_estimate_and_a_mark_with_no_figure_is_not_known(send, take):
    assert total(send.uid, ok(take("Zorb pill", 1, holds=holds(9, source=None)))["id"])[0][:2] == (9, "estimate")
    assert total(send.uid, ok(take("Quell pill", 1, holds=holds(None)))["id"])[0][:2] == (None, "none")


def test_no_answer_judges_an_amount(send, take):
    said = [ok(take("Zorb pill", count, holds=holds(amount))) for count, amount in ((1, 0), (900, 90_000))]
    said.append(ok(take("Zorb pill", holds=holds(5_000_000, name="Quell"))))
    words = " ".join(f"{out['summary']} {out.get('note', '')}" for out in said).casefold()
    assert not re.search(r"\b(dose|dosage|high|low|too (much|many|little|few)|safe|limit|recommended|should|enough|daily|normal|usual)\b", words), words


def test_a_food_s_own_numbers_on_a_pill_are_left_out_and_named(send, take):
    out = ok(take("Fish pill", 1, holds=[*holds(300, name="Zorbium"), *holds(10, "kcal", "Calories"), *holds(1, "g", "fat")]))
    assert "10 kcal and 1 g fat were left out. Spotter counts these only on food entries." in out["note"]
    assert len(total(send.uid, out["id"])) == 1


def test_a_multivitamin_is_1_entry_and_not_20_rows(send, take):
    many = [one for n in range(20) for one in holds(n + 1, name=f"Vita{'abcdefghijklmnopqrst'[n]}")]
    out = ok(take("Morning multi", 1, form="tablet", holds=many))
    assert out["summary"].endswith(": 20 things in it.") and len(total(send.uid, out["id"])) == 20 and "holds" not in out["entry"]
    assert out["note"].startswith("New: Morning multi, Vitaa, ") and "The person also has" not in out["note"]
    assert len(every(Tally, send.uid)) == 1


def test_a_new_name_is_kept_and_the_answer_says_which_they_have(send, take):
    assert ok(take("Zorb", 1))["note"] == "New: Zorb."
    assert "note" not in ok(take("Zorb", 2))
    assert ok(take("Quell", 1))["note"] == ("New: Quell. The person also has Zorb. If it could be one of these, ask them. Only on their yes, "
                                            "join the 2 names: edit_entry, kind thing.")
    out = ok(take("Vexa", 1, holds=holds(1)))
    assert out["note"] == ("New: Vexa and Zorbium. The person also has Zorb and Quell. If any new one could be one they have, ask them. "
                           "Only on their yes, join those 2 names: edit_entry, kind thing.")


@pytest.mark.parametrize("details, field", [
    ({"name": "", "count": 1}, "name"), ({"name": "Zorb", "count": -1}, "count"), ({"name": "Zorb", "count": "two"}, "count"),
    ({"name": "Zorb", "count": 1, "holds": holds("lots")}, "amount"), ({"name": "Zorb", "count": 1, "holds": holds(5, "")}, "unit"),
    ({"name": "Zorb", "count": 1, "holds": holds(5, source="guess")}, "from"), ({"name": "Zorb", "count": 1, "dose": 5}, "dose"),
    ({"name": "Zorb", "count": 1, "holds": holds(5), "per": 0}, "per")])
def test_a_wrong_field_is_named_and_nothing_is_left_behind(send, details, field):
    out = send(kind="taken", details=details)
    assert "error" in out and field in out["message"], out
    assert every(Thing, send.uid) == every(Tally, send.uid) == every(Amount, send.uid) == []


# ---------------------------------------------------------------- the same again, and several

def test_a_key_sent_twice_logs_one_pill(send, take):
    first = ok(take("Zorb", 2, more={"key": "zorb-key-1"}))
    again = ok(take("Zorb", 2, more={"key": "zorb-key-1"}))
    assert again["id"] == first["id"] and len(every(Tally, send.uid)) == 1


def test_the_same_again_with_no_key_is_a_repeat_until_the_person_says_otherwise(send, take):
    first = ok(take("Zorb", 2))
    again = ok(take("zorb", 2))
    assert (again["duplicate"], again["id"]) == (True, first["id"]) and again["summary"].startswith("Already logged: Zorb, 2 ×, ")
    assert ok(take("Zorb", 1))["duplicate"] is False
    with_a_figure = ok(take("Zorb", 2, holds=holds(100)))  # it says no other than the first one, which has none
    assert with_a_figure["duplicate"] is True and total(send.uid, first["id"]) == []
    assert with_a_figure["note"].endswith("How much Zorbium it holds was not saved. Send holds again with no count.")
    assert ok(take("Zorb", holds=holds(100)))["kind"] == "thing" and total(send.uid, first["id"])[0][0] == 200
    assert ok(take("Zorb", 2, more={"allow_repeat": True}))["duplicate"] is False and len(every(Tally, send.uid)) == 3


def test_the_same_count_with_another_figure_is_no_repeat(send, take):
    first = ok(take("Zorb", 2, holds=holds(0.1, "g")))
    assert ok(take("Zorb", 2, holds=holds(100, "mg")))["duplicate"] is True  # the same figure, in other words
    other = ok(take("Zorb", 2, holds=holds(400, "mg")))
    assert other["duplicate"] is False and other["id"] != first["id"]


def test_a_call_of_several_says_as_much_as_a_call_of_one(send, take):
    pills = [{"kind": "taken", "details": {"name": "Zorb pill", "count": 2, "form": "pill", "holds": UNKNOWN}},
             {"kind": "bodyweight", "details": {"kg": 80}}]
    out = ok(send(items=pills))
    row = out["results"][0]
    assert row["kind"] == "taken" and row["summary"].startswith("Zorb pill, 2 × pill, ") and "2 entries written" in out["summary"]
    assert row["note"].startswith("How much Zorbium 1 × pill holds is not known.")
    out = ok(send(items=[{"kind": "taken", "details": {"name": "Zorb pill", "holds": holds(100)}}]))
    assert out["results"][0]["kind"] == "thing" and out["results"][0]["changed"] is True
    assert out["results"][0]["summary"].startswith("Nothing more was logged. Kept: what 1 × pill of Zorb pill holds.")
    out = ok(send(items=[{"kind": "taken", "details": {"name": "Quell"}}, {"kind": "bodyweight", "details": {"kg": 81}}]))
    assert out["results"][0]["waiting"] is True and "No count was sent for Quell." in out["results"][0]["summary"]
    assert "Nothing was saved" not in out["results"][0]["note"]


# ---------------------------------------------------------------- changing, deleting and bringing back

def test_its_day_form_and_note_are_changed_and_undone(send, take):
    out = ok(take("Zorb", 2, form="pill", more={"notes": "with lunch"}))
    changed = ok(send("edit_entry", kind="taken", entry_id=out["id"], revision=out["entry"]["revision"], details={"form": "scoop"},
                      notes="late", date="yesterday"))
    assert changed["changed"] == ["date", "form", "notes"] and changed["after"]["form"] == "scoop"
    assert changed["after"]["count"] == 2 and changed["after"]["date"] < DAY.isoformat()
    back = ok(send("restore_entry", kind="taken", entry_id=out["id"], revision=changed["after"]["revision"], undo_edit=True))
    assert back["entry"]["form"] == "pill" and back["entry"]["date"] == DAY.isoformat() and back["kind"] == "taken"
    assert back["summary"] == "Something you took or did: the edit was undone."


def test_its_form_is_taken_at_the_top_too_cleared_by_null_and_no_other_field_is_dropped(send, take):
    out = ok(take("Zorb", 2, form="pill"))
    at = {"kind": "taken", "entry_id": out["id"]}
    scoop = ok(send("edit_entry", **at, revision=1, form="scoop"))
    assert scoop["after"]["form"] == "scoop"
    none = ok(send("edit_entry", **at, revision=2, details={"form": None}))
    assert none["after"]["form"] is None and none["summary"].startswith("Something you took or did changed: form 'scoop' cleared")
    for wrong in ({"details": {"dose": 3}}, {"kcal": 3}):
        assert "error" in send("edit_entry", **at, revision=3, **wrong), wrong
    several = ok(send("edit_entry", items=[{**at, "revision": 3, "details": {"form": "drop"}}]))
    assert "drop" in json.dumps(several)


def test_one_logged_by_mistake_goes_and_comes_back_with_what_it_holds(send, take):
    out = ok(take("Zorb", 2, holds=holds(100)))
    gone = ok(send("delete_entry", kind="taken", entry_id=out["id"], revision=out["entry"]["revision"]))
    assert gone["deleted"] is True and "Zorb, 2 ×" in gone["summary"]
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(Tally).where(Tally.deleted_at.is_(None))) == 0
        revision = s.get(Tally, out["id"]).revision
    back = ok(send("restore_entry", kind="taken", entry_id=out["id"], revision=revision))
    assert back["entry"]["holds"] == [{"name": "Zorbium", "amount": 200, "unit": "mg", "from": "label", "as_said": "100 mg for 1"}]


def test_a_card_takes_no_pill_for_a_food(site, take, send):  # noqa: F811
    _, _, uid, _ = site
    out = ok(take("Zorb", 2, holds=holds(100)))
    with db.new_session() as s:
        since = s.get(Tally, out["id"]).created_at
        assert s.get(User, uid) is not None
    drawn = cards.of(uid, "log", out, since)
    assert [part["id"].split(":")[0] for part in drawn["card"]["parts"]] == ["thing"], drawn
    assert entries.get_entry(uid, "taken", out["id"])["entry"]["name"] == "Zorb"


def test_the_guide_says_how(site, send):  # noqa: F811
    page = send("guide", topic="taken")
    assert page["topic"] == "taken" and set(page["details"]["properties"]) == {"name", "count", "form", "holds", "per"}
    assert set(page["details"]["properties"]["holds"]["items"]["properties"]) == {"name", "amount", "unit", "one_is", "from"}
    http, token, _, _ = site
    call(http, token, "log", kind="taken", details={"name": "Zorb", "count": 1})  # the answer fits what is published
