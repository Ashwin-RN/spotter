"""What a person says happened (contract figures-phase-3, 3a): an illness, a trip, a race, a training block, a change in their
days. Logged, read back on every surface, changed, undone, taken out, exported, erased and cleaned up, with what is yet to
come. Synthetic data in the switched stores. No network, no clock but the test's."""
import csv
import io
import json
import re
from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import agent_text, calllog, db, fitness_store, log_shape, mcp_schemas, services, shape_store, shapes, web, web_auth
from app.models import CallLog, User
from app.services import account, entries, happened, page_reads
from tests import signed_in, text_rules
from tests.test_day_facts import send  # noqa: F401 - a fixture
from tests.test_day_page import words
from tests.test_pieces_areas import Diary, diary  # noqa: F401 - a fixture among them
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import DAY, NOW, choose, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_spells import NEVER
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures


def ago(n: int):
    return DAY - timedelta(days=n)


def log(uid, about, word="", n=0, until=None, by="claude", **more):
    return happened.log(uid, shapes.EVENT, {"about": about, "word": word, "date": ago(n).isoformat(), **(
        {"until": ago(until).isoformat()} if until is not None else {}), **more}, by)


def said(uid, *args, **more) -> int:
    return ok(log(uid, *args, **more))["id"]


def score(uid, n=0, value=7, **more) -> int:
    return ok(happened.log(uid, shapes.NUMBER, {"about": "energy", "value": value, "date": ago(n).isoformat(), **more}, "claude"))["id"]


def rows(uid=None, model=shape_store.DayFact):
    with db.new_session() as s:
        query = select(model).order_by(model.id)
        return list(s.scalars(query if uid is None else query.where(model.user_id == uid)))


def over(uid, first, last):
    with db.new_session() as s:
        return [row.id for row in shape_store.over(s, uid, first, last)]


# ================================================================ kept as 3a says

def test_every_kind_is_kept_in_its_columns_and_a_one_day_one_ends_the_day_it_began(person):
    for kind in shapes.of(shapes.EVENT):
        out = ok(log(person, kind.name, "Lisbon ", 3))
        [row] = [row for row in rows(person) if row.id == out["id"]]
        assert (row.shape, row.name, row.word, row.on_date) == ("event", kind.name, "Lisbon", ago(3))
        assert row.until == (ago(3) if kind.one_day else None)
        assert [row.value, row.unit, row.moment, row.method, row.place] == [None] * 5
        assert out["summary"] == (f"{kind.label}: Lisbon, " + ("Mon 14 Dec." if kind.one_day else "from 14 Dec, no last day said."))
        assert out["entry"]["until"] == (ago(3).isoformat() if kind.one_day else None)
    assert [kind.name for kind in shapes.of(shapes.EVENT)] == ["ill", "away", "race", "block", "routine"]


def test_the_words_are_kept_as_written_and_may_be_empty_and_a_kind_has_other_names(person):
    assert ok(log(person, "Trip", "  Côte d'Azur, with Ana  ", 9, 2))["entry"]["word"] == "Côte d'Azur, with Ana"
    assert ok(log(person, "illness"))["summary"] == "Ill, from 17 Dec, no last day said."
    assert ok(log(person, "block", "started 5 mg", 1))["entry"]["word"] == "started 5 mg"  # read by no rule


@pytest.mark.parametrize("sent, code, field", [
    ({"about": "ill", "until": "2026-12-01"}, "invalid_date", "until"),            # before its first day
    ({"about": "ill", "until": "Thursday"}, "invalid_date", "until"),              # which Thursday is not said
    ({"about": "ill", "until": "2028-01-01"}, "date_in_future", "until"),
    ({"about": "race", "until": "2026-12-18"}, "invalid_field", "until"),          # of one day
    ({"about": "ill", "date": "2027-12-20"}, "date_in_future", None), ({"about": "ill", "date": "2024-12-01"}, "date_too_old", None),
    ({"word": "flu"}, "missing_field", "about"), ({"about": "wedding"}, "not_kept", "about"),
    ({"about": "ill", "word": "x" * 201}, "invalid_field", "word")])
def test_what_is_not_one_thing_is_refused_and_nothing_is_written(person, sent, code, field):
    out = happened.log(person, "event", sent, "claude")
    assert out["error"] == code and out.get("field") == field and rows(person) == [], out


def test_the_last_day_reads_today_and_yesterday(person):
    assert ok(log(person, "ill", "flu", 5, **{"until": None}))["entry"]["until"] is None
    out = happened.log(person, "event", {"about": "ill", "word": "a cold", "date": ago(5).isoformat(), "until": "yesterday"}, "claude")
    assert ok(out)["entry"]["until"] == ago(1).isoformat() and out["summary"] == "Ill: a cold, 12 to 16 Dec."


def test_the_same_event_and_first_day_is_a_repeat_whatever_its_case_and_says_what_it_left(person):
    first = said(person, "ill", "Flu", 4)
    again = ok(log(person, "ill", "flu", 4, 1, notes="slept badly"))
    assert (again["duplicate"], again["id"]) == (True, first) and len(rows(person)) == 1
    assert again["summary"] == ("Already logged: Ill: Flu, from 13 Dec, no last day said. Its until was not changed: edit_entry does "
                                "that. The note sent with it was not added: add it with edit_entry.")
    assert ok(log(person, "ill", "Flu", 4, allow_repeat=True))["duplicate"]  # one event has one entry
    others = {said(person, "ill", "flu", 3), said(person, "away", "flu", 4), said(person, "ill", "", 4)}
    assert len(others | {first}) == 4


# ================================================================ the events that touch a period

def test_over_gives_what_touches_a_period_and_live_would_miss(person, make_user):
    flu, nights, race = said(person, "ill", "flu", 40, 36), said(person, "routine", "nights", 90), said(person, "race", "10 km", 30)
    gone, theirs = said(person, "ill", "a cold", 38, 37), said(make_user(time_zone="UTC").id, "ill", "measles", 38, 37)
    ok(services.delete_entry(person, "event", gone, "web", revision=1))
    held = [over(person, ago(a), ago(b)) for a, b in ((100, 91), (95, 90), (50, 41), (50, 40), (36, 31), (35, 31), (31, 30), (5, 0))]
    assert held == [[], [nights], [nights], [nights, flu], [nights, flu], [nights], [nights, race], [nights]]
    assert over(person, None, None) == [nights, flu, race] and theirs not in over(person, None, None)
    assert over(person, None, ago(60)) == [nights] and over(person, ago(35), None) == [nights, race]
    with db.new_session() as s:
        assert [row.id for row in shape_store.live(s, person, shapes.EVENT, ago(38), ago(37))] == []


# ================================================================ every surface, through the call

@pytest.fixture
def tell(send):
    """tell(about, word, n, until): an event logged through log."""
    def told(about, word="", n=0, until=None, **more):
        details = {"about": about, **({"word": word} if word else {}), **({"until": ago(until).isoformat()} if until is not None else {})}
        return ok(send("log", kind="event", date=ago(n).isoformat(), details=details, **more))
    return told


def test_an_event_is_logged_read_changed_undone_and_taken_out_through_the_calls(send, tell):
    out = tell("ill", "flu", 5, notes="in bed")
    held = send.day(5)["events"]
    assert [(x["id"], x["shown"], x["dates"], x["notes"]) for x in held] == [
        (out["id"], "Ill: flu", "from 12 Dec, no last day said", "in bed")]
    ended = ok(send("edit_entry", kind="event", entry_id=out["id"], revision=1, until=ago(2).isoformat()))
    assert ended["changed"] == ["until"] and ended["summary"] == "Logged event changed: until set to Tue 15 Dec."
    assert [bool(send.day(n).get("events")) for n in range(7)] == [False, False, True, True, True, True, False]
    assert send.day(3)["summary"] == "Ill: flu, 12 to 15 Dec."
    cleared = ok(send("edit_entry", kind="event", entry_id=out["id"], revision=2, until=None))
    assert cleared["after"]["until"] is None
    back = ok(send("restore_entry", kind="event", entry_id=out["id"], revision=3, undo_edit=True))
    assert back["entry"]["until"] == ago(2).isoformat()
    # An event has no preview (notebook.md, E2 and E5): its revision drops it at once, wherever deletes are confirmed.
    for in_chat, revision in ((False, 4), (True, 6)):
        with db.session_scope() as s:
            s.get(User, send.uid).delete_in_chat = in_chat
        wrong = send("delete_entry", kind="event", entry_id=out["id"], revision=revision - 1)
        assert wrong["error"] == "stale_revision" and send.day(3)["events"][0]["id"] == out["id"]
        gone = ok(send("delete_entry", kind="event", entry_id=out["id"], revision=revision))
        assert (gone["deleted"], gone["dry_run"], gone["summary"]) == (True, False, "Ill: flu, 12 to 15 Dec.")
        assert "confirm" not in gone and "links" not in gone and "events" not in send.day(3)
        ok(send("restore_entry", kind="event", entry_id=out["id"], revision=revision + 1))
        assert send.day(3)["events"][0]["id"] == out["id"]


def test_it_ended_and_it_moved_are_edits_that_keep_the_days_in_order(person):
    flu, race = said(person, "ill", "flu", 5, 2), said(person, "race", "10 km", 5)

    def edit(entry_id, **changes):
        return services.edit_entry(person, "event", entry_id, changes, "claude")
    assert edit(flu, date=ago(1).isoformat())["error"] == edit(flu, until=ago(6).isoformat())["error"] == "invalid_date"
    assert ok(edit(flu, date=ago(1).isoformat(), until=ago(0).isoformat()))["after"]["until"] == ago(0).isoformat()
    moved = ok(edit(race, date=(DAY + timedelta(days=30)).isoformat()))
    assert moved["after"]["until"] == moved["after"]["date"] == "2027-01-16"
    assert edit(race, until=ago(0).isoformat())["error"] == "invalid_field"
    assert ok(edit(flu, word="Influenza"))["after"]["word"] == "Influenza"
    assert edit(flu, state="rest")["error"] == "invalid_field"


def test_several_events_go_in_one_call(send):
    out = ok(send("log", items=[{"kind": "event", "details": {"about": "ill", "word": "flu"}, "date": ago(5).isoformat()},
                                {"kind": "event", "details": {"about": "away", "word": "Lisbon"}},
                                {"kind": "number", "details": {"about": "mood", "value": 6}}]))
    assert [row["summary"] for row in out["results"]] == [
        "Ill: flu, from 12 Dec, no last day said.", "Away: Lisbon, from 17 Dec, no last day said.", "Mood 6 of 10, Thu 17 Dec."]
    assert send("log", kind="event", parts=[{"movement": "squat"}], details={"about": "ill"})["field"] == "parts"
    assert send("log", kind="event", details={"about": "ill", "colour": "red"})["field"] == "details.colour"


def test_an_event_logged_through_log_is_found_by_bench_around_it(send, tell):
    book = Diary(send.uid)
    for n in range(1, 61, 2):
        book.lift(ago(n), ("Bench Press", 80 if n > 30 else 90, 5))
    book.save()
    trip = tell("away", "Lisbon", 34, 28)
    out = ok(send("get_figures", show=["bench around Lisbon"]))
    [result] = out["results"]
    assert result["show"] == f"lift:bench-press~around:event-{trip['id']}" and "note" not in out
    assert result["says"][0] == "Bench Press around Lisbon, 13 to 19 Nov: 11.7 kg higher after than before."
    assert any("80 kg" in x or "93.3 kg" in x for x in result["says"])
    assert "Lisbon" not in json.dumps(out["links"])  # a link holds ids, never their words
    page = send.client.get(out["links"]["view"].partition("testserver")[2] or out["links"]["view"])
    assert page.status_code == 200 and "Lisbon" in words(page)


def test_events_are_read_over_a_period_and_of_one_day_by_get_figures_and_the_page(send, tell):
    assert ok(send("get_figures", show=["events"]))["results"][0]["says"] == [
        "Events: Nothing said yet of an illness, a trip, a race, a training block or a change in the days."]
    tell("ill", "flu", 40, 36), tell("routine", "night shifts", 200), tell("away", "Lisbon", 5, 2)
    tell("race", "Leeds marathon", -88)
    says = ok(send("get_figures", show=["events"], over="4w"))["results"][0]["says"]
    assert says == ["Events: 2 in these 4 weeks, and 1 to come.", "Race: Leeds marathon, Mon 15 Mar 2027, 88 days to go.",
                    "Away: Lisbon, 12 to 15 Dec.", "Routine: night shifts, from 31 May, no last day said."]
    of_a_day = ok(send("get_figures", show=["events"], from_date=ago(3).isoformat(), to_date=ago(3).isoformat()))["results"][0]["says"]
    assert of_a_day == ["Away: Lisbon, 12 to 15 Dec."]
    page = send.client.get("/view?show=events&over=1y")
    assert page.status_code == 200 and "Ill: flu, 7 to 11 Nov" in words(page)
    assert ok(send("get_figures", show=["illnesses"]))["results"][0]["show"] == "events"


def test_get_data_has_an_area_of_events_by_their_days(send, tell):
    flu, race = tell("ill", "Flu", 40, 36), tell("race", "Leeds", -30)
    tell("away", "Lisbon", 5, 2)
    out = ok(send("get_data", area="events", from_date=ago(38).isoformat(), to_date=ago(30).isoformat()))
    assert [row[:5] for row in out["rows"]] == [[ago(40).isoformat(), flu["id"], "ill", "Flu", ago(36).isoformat()]]
    out = ok(send("get_data", area="events", filters={"word": "FLU"}, from_date=ago(60).isoformat()))
    assert len(out["rows"]) == 1
    out = ok(send("get_data", area="events", filters={"about": "race"}))  # no range holds a day to come: it is said where it is
    assert out["rows"] == [] and out["note"].endswith("The last one is on Sat 16 Jan 2027.") and race["id"]
    [area] = [a for a in ok(send("what_is_logged"))["areas"] if a["area"] == "events"]
    assert (area["entries"], area["last_28d"], area["prior_28d"], area["last"]) == (3, 1, 1, "2027-01-16")


# ================================================================ yet to come

def test_one_to_come_is_kept_marked_and_counted_down_to(send, tell):
    out = tell("race", "Leeds", -88)
    assert out["summary"] == "Race: Leeds, Mon 15 Mar 2027, 88 days to go."
    days = ok(send("get_log"))["days"]
    assert [day["date"] for day in days] == ["2027-03-15", DAY.isoformat()] and "events" not in days[1]
    assert days[0]["events"][0]["days_to_go"] == 88
    assert tell("ill", "tooth out", -1)["summary"] == "Ill: tooth out, from 18 Dec, no last day said, 1 day to go."
    assert ok(send("get_log", date=DAY.isoformat()))["days"][0].get("events") is None
    assert send("log", kind="number", date=ago(-1).isoformat(), details={"about": "energy", "value": 7})["error"] == "date_in_future"


def test_every_reader_that_lists_days_holds_an_event_a_year_ahead(send, tell):
    """Each answer of a record, before and after an event 300 days ahead is said: none of its figures move, and where the event
    is listed it is on its own day alone."""
    book = Diary(send.uid)
    for n in range(0, 60, 2):
        book.lift(ago(n), ("Bench Press", 80, 5)), book.eat(ago(n), 2000), book.weigh(ago(n), 80)
    book.save()
    asks = {"trends": ("get_trends", {}), "goals": ("get_goals", {}), "progress": ("get_progress", {"exercise": "bench press"}),
            "figures": ("get_figures", {"show": ["bench", "food", "weight", "workouts", "trends", "day", "food by workouts"]}),
            "year": ("get_figures", {"show": ["workouts"], "over": "all"}), "days": ("get_data", {"area": "days"}),
            "said": ("get_data", {"area": "days_said"}), "past": ("get_log", {"date": ago(3).isoformat(), "days": 7}),
            "level": ("get_figures", {"show": ["why has my bench stalled"]})}
    before = {name: ok(send(function, **sent)) for name, (function, sent) in asks.items()}
    race = tell("race", "Leeds", -300)
    after = {name: ok(send(function, **sent)) for name, (function, sent) in asks.items()}
    assert {name for name in asks if before[name] != after[name]} == set()
    ahead = (DAY + timedelta(days=300)).isoformat()
    page = send.client.get(f"/day/{ahead}")
    assert page.status_code == 200 and "Race: Leeds" in words(page) and "300 days to go" in words(page)
    for address in ("/today", "/progress", "/goals", "/view", "/view?show=body", "/view?show=trends", f"/day/{ago(3).isoformat()}"):
        shown = send.client.get(address, follow_redirects=True)
        assert shown.status_code == 200 and "Leeds" not in words(shown), address
    assert race["id"] == [row for row in ok(send("get_log"))["days"] if row["date"] == ahead][0]["events"][0]["id"]
    with db.new_session() as s:
        user = s.get(User, send.uid)
        from app.services import fields
        assert fields.first_day(s, user, today=DAY) == ago(58)


# ================================================================ the pages

def test_the_day_page_shows_what_happened_and_deletes_it_with_no_form(site):
    client, _, uid, _ = site
    flu, energy = said(uid, "ill", "flu", 3, 1, notes="in <b>bed</b>"), score(uid, 2, moment="before")
    page = client.get(f"/day/{ago(2).isoformat()}").text
    held = signed_in.panel(page, "Also logged")
    ill, number = "Ill: flu", "Energy 7 of 10, before training"
    assert signed_in.rows(held) == {ill: "", number: ""} and held.find_all("form") == []
    assert signed_in.text(signed_in.row(held, ill)) == "Ill: flu 14 to 16 DecNotes in <b>bed</b>Delete"  # as typed
    assert "in &lt;b&gt;bed&lt;/b&gt;" in page and "<b>bed" not in page
    assert signed_in.text(signed_in.row(held, number)) == f"{number} Delete"
    assert [[a.attrs["href"] for a in signed_in.row(held, one).find_all("a")] for one in (ill, number)] == [
        [f"/entries/event/{flu}/delete"], [f"/entries/number/{energy}/delete"]]
    for kind, entry_id, name in (("event", flu, "Event"), ("number", energy, "Number")):
        asked = client.get(f"/entries/{kind}/{entry_id}/delete")
        assert asked.status_code == 200 and client.get(f"/entries/{kind}/{entry_id}/edit").status_code == 404
        gone = post(client, f"/entries/{kind}/{entry_id}/delete", revision=1)
        day = client.get(gone.headers["location"])
        assert gone.status_code == 303 and f"{name} deleted." in words(day)
        assert post(client, f"/entries/{kind}/{entry_id}/restore", revision=re.search(
            r'name="revision" value="(\d+)"', day.text)[1]).status_code == 303
    assert len([row for row in rows(uid) if row.deleted_at is None]) == 2


def test_an_open_one_is_on_its_first_day_and_on_today_and_on_no_other(person):
    said(person, "routine", "nights", 3)
    days = ok(services.get_log(person, days=5))["days"]
    assert [bool(day.get("events")) for day in days] == [True, False, False, True, False]


# ================================================================ one person's alone

def test_one_person_never_reaches_anothers(send, make_user):
    other = make_user(time_zone="UTC").id
    flu, grip = said(other, "ill", "measles", 3, 1), ok(happened.log(other, "number", {
        "about": "test", "word": "grip", "value": 50, "unit": "kg"}, "claude"))["id"]
    for kind, entry_id, change in (("event", flu, {"word": "x"}), ("number", grip, {"value": 1})):
        for function, more in (("edit_entry", change), ("delete_entry", {}), ("restore_entry", {})):
            assert send(function, kind=kind, entry_id=entry_id, revision=1, **more)["error"] == "not_found"
        assert send.client.get(f"/entries/{kind}/{entry_id}/delete").status_code == 404
    assert "events" not in send.day(2) and ok(send("get_data", area="events"))["rows"] == []
    for show in (f"weight~around:event-{flu}", f"test:{grip}", "grip", "events"):
        assert not re.search("measles|50 kg|grip", json.dumps(send("get_figures", show=[show])["results"] if show != "grip" else []))
    assert services.get_entry(send.uid, "number", flu)["error"] == "not_found"  # an id of one shape is never another's


# ================================================================ exported, erased, cleaned up

def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def fill(uid):
    """An event and a number, each changed once, and a second event that is taken out."""
    flu, energy, gone = said(uid, "ill", "=flu", 5, 2, notes="in bed"), score(uid, 1), said(uid, "away", "Lisbon", 9, 7)
    ok(services.edit_entry(uid, "event", flu, {"until": ago(3).isoformat()}, "claude"))
    ok(services.edit_entry(uid, "number", energy, {"value": 8}, "claude"))
    ok(services.delete_entry(uid, "event", gone, "web", revision=1))
    return flu, energy, gone


def versions(uid) -> dict:
    kept = fitness_store.revisions
    with db.new_session() as s:
        return dict(s.execute(select(kept.c.kind, func.count()).where(kept.c.user_id == uid).group_by(kept.c.kind)).all())


def test_the_export_holds_both_the_deleted_ones_and_the_versions(person):
    fill(person)
    files = ok(services.export_data(person))["files"]
    held = table(files["day_facts.csv"])
    assert [(r["kind"], r["about"], r["state"], r["date"], r["until"], r["value"], r["deleted_at"] != "") for r in held] == [
        ("event", "ill", "'=flu", ago(5).isoformat(), ago(3).isoformat(), "", False),
        ("number", "energy", "", ago(1).isoformat(), "", "8", False),
        ("event", "away", "Lisbon", ago(9).isoformat(), ago(7).isoformat(), "", True)]
    assert {r["kind"] for r in table(files["fitness_revisions.csv"])} == {"event", "number"}
    assert "event: about is" in files["README.txt"] and "number:" in files["README.txt"]


@pytest.mark.parametrize("erase", [account.purge, account.delete_account])
def test_stop_keeping_and_delete_my_account_take_them_and_their_versions_and_no_one_elses(person, make_user, monkeypatch, erase):
    asked = []
    monkeypatch.setattr(web_auth, "delete_identity", lambda *args, **more: asked.append(args))
    other = make_user(time_zone="UTC").id
    fill(person), fill(other)
    before = versions(other)
    assert versions(person) == before == {"event": 1, "number": 1} and web.holds_health_data(person) is True
    assert erase(person)["rows"]["day_fact"] == 3
    assert rows(person) == [] and versions(person) == {}
    assert len(rows(other)) == 3 and versions(other) == before


def test_the_clean_up_takes_versions_after_90_days_and_never_what_was_said(person, switched, monkeypatch):
    fill(person)
    switched[1][0] = NOW + timedelta(days=calllog.VERSION_DAYS + 1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    monkeypatch.setattr(calllog, "_swept", None)
    monkeypatch.setattr(calllog, "_finish_deletes", lambda: None)
    calllog.sweep()
    assert versions(person) == {} and len(rows(person)) == 3


def test_an_event_alone_is_a_record_and_claims_nothing(person):
    assert account.account_empty(person) == {"empty": True}
    said(person, "ill", "flu", 5, 2)
    assert account.account_empty(person) == {"empty": False} and web.holds_health_data(person) is True
    found = page_reads.asked(person, ["weight around flu"])
    text = json.dumps(page_reads.answer(person, *found))
    assert "No weigh-ins logged yet" in text and "tends" not in text


# ================================================================ words, and what is never written down

def test_no_sentence_gives_a_reason_and_each_keeps_the_text_rules(person):
    said(person, "ill", "flu", 5, 2), said(person, "routine", "nights", 90), said(person, "race", "Leeds", -30), score(person)
    texts = [text for row in rows(person) for text in (happened.sentence(row, DAY), happened.said(row))]
    texts += [log(person, "wedding")["message"], log(person, "race", "x", 5, 2)["message"], *(kind.meaning for kind in shapes.KINDS)]
    held = page_reads.answer(person, *page_reads.asked(person, ["events", "energy"]))
    texts += [x for row in held["results"] for x in row["says"]]
    for text in texts:
        assert not NEVER.search(text) and "\u2014" not in text, text


def test_the_call_log_names_the_fields_and_never_what_was_said(send, tell):
    flu = tell("ill", "flu", 1, notes="sore")
    ok(send("edit_entry", kind="event", entry_id=flu["id"], revision=1, until=DAY.isoformat()))
    ok(send("log", kind="number", details={"about": "test", "word": "grip", "value": 50, "unit": "kg"}))
    with db.new_session() as s:
        tried = list(s.scalars(select(CallLog.tried).where(CallLog.function.in_(("log", "edit_entry"))).order_by(CallLog.id)))
    assert not re.search("flu|sore|grip", " ".join(tried))
    assert tried == ["date details{about,word} kind notes", "entry_id kind=event revision until",
                     "details{about,unit,value,word} kind"]


# ================================================================ one row a kind

def test_one_more_kind_of_either_shape_is_one_more_row(person, monkeypatch):
    injury = shapes.Kind("camp", shapes.EVENT, "Camp", "a training camp", finds=("training camp",))
    calm = replace(shapes.named("mood", shapes.NUMBER), name="calm", label="Calm", finds=())
    monkeypatch.setattr(shapes, "KINDS", (*shapes.KINDS, injury, calm))
    monkeypatch.setitem(happened.SCORES, "calm", calm)
    assert ok(log(person, "training camp", "Font Romeu", 3, 1))["summary"] == "Camp: Font Romeu, 14 to 16 Dec."
    assert ok(happened.log(person, "number", {"about": "calm", "value": 6}, "claude"))["summary"] == "Calm 6 of 10, Thu 17 Dec."


def test_the_door_the_reader_and_the_schemas_take_both_shapes():
    assert set(log_shape.SHAPE_DETAILS) == set(shapes.SHAPES) == set(mcp_schemas.SHAPE_ARGUMENTS) == set(shapes.SHAPES) & set(entries._deletable())
    for shape in happened.KINDS:
        assert set(log_shape.SHAPE_DETAILS[shape]) <= set(mcp_schemas.SHAPE_ARGUMENTS[shape].model_fields)
        assert set(happened.CHANGES[shape].fields) == set(entries.editable(shape))
        guide = agent_text.guide_answer({"topic": shape}, None)
        assert tuple(guide["details"]["properties"]) == log_shape.SHAPE_DETAILS[shape]
        assert guide["details"]["properties"]["about"]["enum"] == [kind.name for kind in shapes.of(shape)]


# ================================================================ 3i: what it costs an assistant to read

def _texts(value) -> list[str]:
    if isinstance(value, dict):
        return [x for one in value.values() for x in _texts(one)]
    return [x for one in value for x in _texts(one)] if isinstance(value, list) else [value] if isinstance(value, str) else []


def test_what_log_guide_and_get_figures_say_of_the_two_shapes_is_at_most_700_characters(send):
    """The words added for events and numbers, not the names and marks of the JSON round them."""
    tools = listed(send.client, send.token)
    log_kind = tools["log"]["inputSchema"]["properties"]["kind"]["description"]
    show = tools["get_figures"]["inputSchema"]["properties"]["show"]
    in_log = [", event or number", log_kind[log_kind.index("Or event"):log_kind.index(" Leave out with items")]]
    in_figures = [", energy, mood, events or a test by its name"]
    assert in_log[0] in tools["log"]["description"] and in_figures[0] in json.dumps(show)
    guides = {}
    for shape in happened.KINDS:
        answer = ok(send("guide", topic=shape))
        fields = answer["details"]["properties"]
        guides[shape] = [answer["how"], *(field["description"] for field in fields.values()),
                         *([answer["top"]["date"]] if shape == shapes.EVENT else [])]
        assert sum(map(len, guides[shape])) <= 700
    in_topic_log = [row["records"] for row in ok(send("guide", topic="log"))["kinds"] if row["kind"] in happened.KINDS]
    assert len(in_topic_log) == 2
    assert sum(map(len, [*in_log, *in_figures, *in_topic_log, *guides["event"], *guides["number"]])) <= 700
    # and log's schema lists none of their fields, which guide alone gives
    details = next(o for o in tools["log"]["inputSchema"]["properties"]["details"]["anyOf"] if o.get("type") == "object")
    assert not {"word", "moment", "method"} & set(details["properties"])


def test_what_guide_says_keeps_the_text_rules():
    for shape in happened.KINDS:
        for text in _texts(agent_text.guide_answer({"topic": shape}, None)):
            assert not text_rules.check_words(text) and "\u2014" not in text, text
