"""The owner's calls and feedback pages (contract owner-pages.md, package OP2): /owner/calls, /owner/feedback and
POST /owner/feedback/delete, the accounts page's one Entries count, and the owner's three gone from MCP.

The clock is fixed (db.utcnow), so no test depends on the real date. The web side signs in through the fake provider
seam of tests/test_web.py: its person's subject is the owner's when OWNER_USER_ID names it.
"""

import html
import re
from datetime import timedelta
from pathlib import Path

import pytest
from markupsafe import escape
from sqlalchemy import func, select

from app import calllog, db, services, web
from app.models import CallLog, Feedback
from app.services import consent, feedback, owner

from . import text_rules as tr
from .conftest import claims, rpc, sign
from .test_owner_accounts import (  # noqa: F401 - fixtures
    IMG, NOW, OWNER, SCRIPT, cells, fixed, log_one_of_each, not_found, owner_client, table_rows,
)
from .test_web import NO_WEB, post, seam, sign_in, web_client  # noqa: F401 - fixtures

PAGES = ("/owner/calls", "/owner/feedback")
DELETE = "/owner/feedback/delete"


def count(model) -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(model))


def add_note(uid: int, text: str = "The chart is confusing.", age: timedelta = timedelta(hours=1), **parts) -> int:
    with db.session_scope() as s:
        note = Feedback(user_id=uid, text=text, topic=parts.pop("topic", None), dedupe_key=f"{uid}-{text}-{age}"[:64],
                        created_at=NOW - age, **{k: parts.get(k, "") for k in ("doing", "expected", "happened")})
        s.add(note)
        s.flush()
        return note.id


def add_call(uid: int | None, age: timedelta = timedelta(hours=1), **values) -> int:
    with db.session_scope() as s:
        row = CallLog(user_id=uid, function=values.pop("function", "get_log"), started_at=NOW - age, ms=7,
                      ok=values.pop("ok", True), result_bytes=1234, **values)
        s.add(row)
        s.flush()
        return row.id


def main_of(page: str) -> str:
    return page[page.index("<main"):page.index("</main>")]


def plain(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def lede(page: str) -> str:
    return plain(re.search(r'<p class="lede">(.*?)</p>', page, re.S).group(1))


def headers(table: str) -> list[str]:
    return [plain(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S)]


def cards(page: str) -> list[str]:
    return re.findall(r'<section class="panel whole".*?</section>', main_of(page), re.S)


# ---------------------------------------------------------------- who gets in

def as_other(web_client):
    client = web_client(owner_user_id="user_01SOMEONE_ELSE")
    sign_in(client)
    return client


def as_unset(web_client):
    client = web_client()  # OWNER_USER_ID unset
    sign_in(client)
    return client


@pytest.mark.parametrize("who", [as_other, as_unset], ids=["someone else", "no owner set"])
def test_the_three_routes_give_anyone_signed_in_but_the_owner_the_one_404_and_nothing_runs(web_client, make_user,
                                                                                           monkeypatch, fixed, who):
    note = add_note(make_user(email="bea@example.com").id)
    client = who(web_client)
    for name in ("owner_calls", "owner_feedback", "owner_delete_feedback"):
        monkeypatch.setattr(services, name, lambda *a, **k: pytest.fail("the service ran"))
    for path in (*PAGES, f"/owner/feedback?confirm={note}", "/owner/calls?account=1", "/owner/calls?no_account=1"):
        r = client.get(path)
        assert not_found(r) and "bea@example.com" not in r.text, path
    r = post(client, DELETE, ids=str(note))
    assert not_found(r)
    assert count(Feedback) == 1  # nothing deleted


def test_a_signed_out_visitor_gets_the_404_and_a_post_without_a_session_deletes_nothing(web_client, make_user,
                                                                                        fixed):
    note = add_note(make_user(email="bea@example.com").id)
    client = web_client(owner_user_id=OWNER)
    for path in PAGES:
        r = client.get(path)
        assert not_found(r) and "bea@example.com" not in r.text, path
    other = client.post("/owner/accounts/status", data={"account_id": "1"}).status_code  # the other owner POST
    assert client.post(DELETE, data={"ids": str(note)}).status_code == other == 403  # no session, so no form token
    assert count(Feedback) == 1


def test_a_non_owners_404_is_the_404_any_signed_in_page_gives(web_client, fixed):
    client = as_other(web_client)
    other = client.get("/foods/987654/edit")
    for path in PAGES:
        mine = client.get(path)
        assert mine.status_code == other.status_code == 404
        assert re.sub(r'value="[^"]*"', "", mine.text) == re.sub(r'value="[^"]*"', "", other.text)


def test_the_pages_are_off_without_web_sign_in(web_client, fixed):
    client = web_client(**NO_WEB, owner_user_id=OWNER)
    for path in PAGES:
        r = client.get(path)
        assert r.status_code == 503 and "not set up" in r.text, path
    other = client.post("/owner/accounts/status", data={"account_id": "1"}).status_code
    assert client.post(DELETE, data={"ids": "1"}).status_code == other == 403  # the form check first, as there


def test_the_rows_are_in_owner_pages_alone_get_alone_or_post_alone():
    rows = [(path, endpoint, methods) for path, endpoint, methods in web.OWNER_PAGES]
    assert rows[2:] == [("/owner/calls", web.owner_calls_page, ["GET"]),
                        ("/owner/feedback", web.owner_feedback_page, ["GET"]),
                        ("/owner/feedback/delete", web.owner_feedback_delete_page, ["POST"])]
    assert not {path for path, _, _ in web.PAGES} & {path for path, _, _ in web.OWNER_PAGES}
    from app import links
    assert not {"/owner/calls", "/owner/feedback"} & set(links._PATHS.values())


def test_without_box_1_the_owner_goes_to_the_choices_and_box_1_alone_opens_them(web_client, make_user, fixed):
    client = web_client(owner_user_id=OWNER)
    user = make_user(subject=OWNER, agreed=False, time_zone="UTC")
    sign_in(client, agree=False)
    for path in PAGES:
        r = client.get(path)
        assert r.status_code == 303 and r.headers["location"].endswith("/consent"), path
    consent.agree(user.id, ("terms",))
    for path in PAGES:
        assert client.get(path).status_code == 200, path


# ---------------------------------------------------------------- nothing is written by a read

def test_reads_and_heads_write_nothing(owner_client, make_user):
    uid = make_user(email="bea@example.com").id
    note = add_note(uid)
    add_call(uid)
    before = (count(CallLog), count(Feedback))
    for path in (*PAGES, f"/owner/calls?account={uid}", "/owner/calls?no_account=1", f"/owner/feedback?account={uid}",
                 f"/owner/feedback?confirm={note}", "/owner/feedback?saved=deleted"):
        assert owner_client.get(path).status_code == 200, path
        assert owner_client.head(path).status_code == 200, path
        assert (count(CallLog), count(Feedback)) == before, path
    status = owner_client.head("/owner/accounts/status").status_code  # what a HEAD of the other POST row gets
    assert owner_client.head(DELETE).status_code == status != 200 and count(Feedback) == 1


# ---------------------------------------------------------------- the calls page

def test_the_calls_page_draws_a_line_per_account_and_the_line_with_no_account(owner_client, make_user):
    bea = make_user(email="bea@example.com", name="Bea").id
    add_call(bea, timedelta(hours=2))
    add_call(bea, timedelta(hours=1), ok=False, error_code="invalid_field")
    add_call(bea, timedelta(hours=30))  # outside the window
    add_call(None, timedelta(hours=3))
    page = owner_client.get("/owner/calls").text
    assert lede(page) == "Calls in the last 24 hours."
    [table] = re.findall(r"<table.*?</table>", main_of(page), re.S)
    assert headers(table) == ["Account", "Calls", "Failed", "Last call"]
    rows = table_rows(table)
    assert [cells(r) for r in rows] == [
        {"Account": f"bea@example.com Account {bea}", "Calls": "2", "Failed": "1", "Last call": "Wed 10 Jun 16:30"},
        {"Account": "No account", "Calls": "1", "Failed": "0", "Last call": "Wed 10 Jun 14:30"}]  # in Asia/Kolkata
    assert f'href="/owner/calls?account={bea}"' in rows[0] and 'href="/owner/calls?no_account=1"' in rows[1]
    assert count(CallLog) == 4  # the owner's own page load wrote no call


def test_one_account_s_calls_and_the_calls_with_no_account(owner_client, make_user):
    bea = make_user(email="bea@example.com").id
    add_call(bea, timedelta(hours=2), function="log", caller="claude", outcome="written", tried="details{kg} kind",
             notes="kind=bodyweight", request_id="r0000000000000001")
    add_call(bea, timedelta(hours=1), function="get_trends", caller="claude", ok=False, error_code="internal_error",
             outcome="failed", step="crash", frame="services/trends.py:12 get_trends")
    add_call(None, timedelta(hours=1), function="whoami", ok=False, error_code="consent_required", outcome="refused",
             step="account")
    page = owner_client.get(f"/owner/calls?account={bea}").text
    assert lede(page) == f"Account {bea}: calls in the last 24 hours."
    [table] = re.findall(r"<table.*?</table>", main_of(page), re.S)
    assert headers(table) == ["When", "Function", "Caller", "Outcome", "Error", "Step", "Line", "Sent", "Notes", "ms",
                              "Size", "Request"]
    assert [cells(r) for r in table_rows(table)] == [
        {"Account": "Wed 10 Jun 16:30", "Function": "get_trends", "Caller": "claude", "Outcome": "Failed",
         "Error": "internal_error", "Step": "crash", "Line": "services/trends.py:12 get_trends", "Sent": "",
         "Notes": "", "ms": "7", "Size": "1,234", "Request": ""},
        {"Account": "Wed 10 Jun 15:30", "Function": "log", "Caller": "claude", "Outcome": "Written", "Error": "",
         "Step": "", "Line": "", "Sent": "details{kg} kind", "Notes": "kind=bodyweight", "ms": "7", "Size": "1,234",
         "Request": "r0000000000000001"}]  # newest first
    nobody = owner_client.get("/owner/calls?no_account=1").text
    assert lede(nobody) == "Calls with no account, in the last 24 hours."
    [only] = table_rows(re.search(r"<table.*?</table>", main_of(nobody), re.S).group(0))
    assert (cells(only)["Function"], cells(only)["Outcome"]) == ("whoami", "Refused")
    both = owner_client.get(f"/owner/calls?account={bea}&no_account=1").text  # no_account first, as the service
    assert lede(both) == lede(nobody)


@pytest.mark.parametrize("value", ["abc", "0", "1.5", "-3", "", "99999999999", "%C2%B2"])
def test_an_address_value_that_is_not_a_whole_number_is_taken_as_left_out(owner_client, make_user, value):
    bea = make_user(email="bea@example.com").id
    add_call(bea)
    add_note(bea)
    overview = owner_client.get("/owner/calls").text
    for path in (f"/owner/calls?account={value}", f"/owner/calls?no_account={value}"):
        page = owner_client.get(path)
        assert page.status_code == 200 and lede(page.text) == "Calls in the last 24 hours.", path
        assert table_rows(main_of(page.text)) == table_rows(main_of(overview)), path
    every = owner_client.get("/owner/feedback").text
    for path in (f"/owner/feedback?account={value}", f"/owner/feedback?confirm={value}"):
        page = owner_client.get(path)
        assert page.status_code == 200 and cards(page.text) == cards(every), path


def test_no_calls_in_the_window_says_so(owner_client, make_user):
    bea = make_user().id
    for path in ("/owner/calls", f"/owner/calls?account={bea}", "/owner/calls?no_account=1"):
        page = owner_client.get(path).text
        assert "No calls in this window." in page and "<table" not in main_of(page), path


def test_the_calls_page_shows_up_to_200(owner_client, make_user):
    bea = make_user().id
    with db.session_scope() as s:
        s.add_all(CallLog(user_id=bea, function="get_log", started_at=NOW - timedelta(minutes=i + 1), ms=1, ok=True,
                          result_bytes=1) for i in range(owner.LIMIT[1] + 1))
    page = owner_client.get(f"/owner/calls?account={bea}").text
    assert len(table_rows(main_of(page))) == owner.LIMIT[1] == 200


def test_each_outcome_calllog_gives_is_drawn_in_words(owner_client, make_user):
    given = {calllog.outcome(None, False), calllog.outcome({"error": "x"}, False), calllog.outcome({}, False),
             calllog.outcome({}, True), calllog.outcome({"duplicate": True}, True),
             calllog.outcome({"dry_run": True}, True), calllog.outcome({}, True, repeat=True)}
    assert given | {None} == set(web.OWNER_OUTCOME_WORDS)  # None: running, or the process stopped under it
    bea = make_user().id
    for n, outcome in enumerate(web.OWNER_OUTCOME_WORDS):
        add_call(bea, timedelta(minutes=n + 1), outcome=outcome)
    page = owner_client.get(f"/owner/calls?account={bea}").text
    drawn = [cells(r)["Outcome"] for r in table_rows(main_of(page))]
    assert drawn == list(web.OWNER_OUTCOME_WORDS.values())
    assert all(re.fullmatch(r"[A-Z][a-z]+( [a-z]+)?", word) for word in drawn)


# ---------------------------------------------------------------- the feedback page

def test_the_feedback_page_lists_the_newest_50_each_with_its_parts_and_the_calls_around_it(owner_client, make_user):
    bea = make_user(email="bea@example.com").id
    ids = [add_note(bea, f"Note {i}", timedelta(hours=60 - i)) for i in range(feedback.LIMIT_SHOWN[1])]
    newest = add_note(bea, "Lunch went missing.\n\nIt was dal.", timedelta(minutes=30), topic="food",
                      doing="Logging lunch", expected="It saved", happened="Nothing")
    add_call(bea, timedelta(minutes=33), function="log", outcome="written")  # 3 minutes before the note
    page = owner_client.get("/owner/feedback").text
    assert lede(page) == f"{feedback.LIMIT_SHOWN[1] + 1} notes" == "51 notes"
    shown = cards(page)
    assert len(shown) == feedback.LIMIT_SHOWN[1] == 50
    assert f'id="note-{ids[0]}"' not in page and f'id="note-{newest}"' in shown[0]  # newest first, the oldest left
    first = shown[0]
    assert plain(re.search(r"<h2[^>]*>(.*?)</h2>", first, re.S).group(1)) == "Wed 10 Jun 17:00"
    assert f"Account {bea}, bea@example.com" in plain(first) and "Topic: food" in plain(first)
    assert re.findall(r"<p>(.*?)</p>", first)[:2] == ["Lunch went missing.", "It was dal."]
    for label, words in (("Doing", "Logging lunch"), ("Expected", "It saved"), ("Happened", "Nothing")):
        assert f'<p class="small">{label}</p><p>{words}</p>' in first
    fold = re.search(r"<details>.*?</details>", first, re.S).group(0)
    assert "Calls around it" in fold and [cells(r)["Function"] for r in table_rows(fold)] == ["log"]
    assert "More calls than shown" not in fold
    assert f'href="/owner/feedback?confirm={newest}"' in first and ">Delete</a>" in first
    assert "<details>" not in shown[1]  # a note with no calls around it has no fold


def test_more_calls_than_shown_when_around_is_cut(owner_client, make_user):
    bea = make_user().id
    add_note(bea, age=timedelta(hours=1))
    for i in range(feedback.AFTER_MOST + 1):
        add_call(bea, timedelta(hours=1) - timedelta(seconds=i + 1))
    assert "More calls than shown" in owner_client.get("/owner/feedback").text


def test_one_account_s_notes(owner_client, make_user):
    bea, cy = make_user(email="bea@example.com").id, make_user(email="cy@example.com").id
    mine, theirs = add_note(bea, "Bea's"), add_note(cy, "Cy's")
    page = owner_client.get(f"/owner/feedback?account={bea}").text
    assert lede(page) == "1 note" and f'id="note-{mine}"' in page and f'id="note-{theirs}"' not in page
    assert f'href="/owner/feedback?account={bea}&amp;confirm={mine}"' in page
    assert lede(owner_client.get("/owner/feedback?account=987654").text) == "0 notes"


def test_the_confirm_step_draws_that_note_alone_with_the_words_the_form_and_keep_it(owner_client, make_user):
    bea = make_user(email="bea@example.com").id
    note, other = add_note(bea, "Delete me"), add_note(bea, "Keep me", timedelta(hours=2))
    page = owner_client.get(f"/owner/feedback?confirm={note}").text
    [card] = cards(page)
    assert f'id="note-{note}"' in card and "Keep me" not in page
    assert "Delete this note for good? This cannot be undone." in plain(card)
    [form] = re.findall(r"<form\b.*?</form>", card, re.S)
    assert 'method="post" action="/owner/feedback/delete"' in form
    assert f'<input type="hidden" name="ids" value="{note}">' in form
    assert form.count('name="csrf_token"') == 1 and 'name="key"' not in form
    assert re.findall(r'name="([^"]+)"', form) == ["csrf_token", "ids"]
    assert ">Delete for good</button>" in form and '<a class="secondary" href="/owner/feedback">Keep it</a>' in form
    assert form.index("Keep it") < form.index("Delete for good")
    kept = owner_client.get(f"/owner/feedback?account={bea}&confirm={note}").text
    assert '<a class="secondary" href="/owner/feedback?account=' + str(bea) + '">Keep it</a>' in kept
    assert len(cards(owner_client.get("/owner/feedback?confirm=987654").text)) == 2  # no such note: the list
    assert count(Feedback) == 2 and other


def test_the_post_deletes_one_note_for_good_and_leaves_no_trace(owner_client, make_user):
    bea = make_user(email="bea@example.com").id
    note, other = add_note(bea, "Delete me"), add_note(bea, "Keep me", timedelta(hours=2))
    calls = count(CallLog)
    r = post(owner_client, DELETE, ids=str(note))
    assert r.status_code == 303 and r.headers["location"] == "/owner/feedback?saved=deleted"
    with db.session_scope() as s:
        assert list(s.scalars(select(Feedback.id))) == [other]
    assert count(CallLog) == calls  # no call-log row, no note (C4)
    after = owner_client.get(r.headers["location"]).text
    assert '<p class="ok">Note deleted.</p>' in after and f'id="note-{note}"' not in after
    again = post(owner_client, DELETE, ids=str(note))
    assert again.headers["location"] == "/owner/feedback?saved=gone"
    assert "That note was already gone, so nothing changed." in owner_client.get(again.headers["location"]).text
    for bad in ("abc", "", "0", "1.5"):  # never a note: nothing deleted
        assert post(owner_client, DELETE, ids=bad).headers["location"] == "/owner/feedback?saved=gone"
    assert post(owner_client, DELETE).headers["location"] == "/owner/feedback?saved=gone"
    assert count(Feedback) == 1


def test_the_post_without_a_form_token_is_refused_and_deletes_nothing(owner_client, make_user):
    note = add_note(make_user().id)
    for data in ({"ids": str(note)}, {"ids": str(note), "csrf_token": "wrong"}):
        assert owner_client.post(DELETE, data=data).status_code == 403
    assert count(Feedback) == 1


def test_markup_in_a_note_an_email_and_a_call_is_escaped(owner_client, make_user):
    bea = make_user(email=f"{SCRIPT}@example.com").id
    note = add_note(bea, f"{SCRIPT} {IMG}", doing=IMG, expected=SCRIPT, happened=IMG, topic="other")
    add_call(bea, timedelta(minutes=62), tried=SCRIPT, notes=IMG, frame=SCRIPT, request_id=IMG[:16])
    for path in ("/owner/feedback", f"/owner/feedback?confirm={note}", "/owner/calls", f"/owner/calls?account={bea}"):
        page = owner_client.get(path).text
        for raw in (SCRIPT, IMG, IMG[:16]):
            assert raw not in page, (path, raw)
    page = owner_client.get("/owner/feedback").text
    assert escape(f"{SCRIPT} {IMG}") in page and escape(f"{SCRIPT}@example.com") in page
    assert escape(f"{SCRIPT}@example.com") in owner_client.get("/owner/calls").text


# ---------------------------------------------------------------- the accounts page, and the links between

def test_the_accounts_page_has_one_entries_count_and_links_each_count(owner_client, make_user):
    bea = make_user(email="bea@example.com").id
    log_one_of_each(bea)
    line = next(a for a in services.owner_accounts()["accounts"] if a["account_id"] == bea)
    assert line["entries"] == 5 and not {"lift_sessions", "bodyweights", "measurements", "food_entries",
                                         "cardio_entries"} & set(line)
    page = owner_client.get("/owner/accounts").text
    for label in ("Lift sessions", "Weigh-ins", "Measurements", "Food entries", "Cardio sessions"):
        assert label not in main_of(page), label
    [table] = re.findall(r"<table.*?</table>", page, re.S)[:1]
    assert headers(table).count("Entries") == 1
    assert f'href="/owner/calls?account={bea}"' in page and f'href="/owner/feedback?account={bea}"' in page
    assert not hasattr(web, "OWNER_COUNTS")


@pytest.mark.parametrize("path, here", [("/owner/accounts", "Accounts"), ("/owner/calls", "Calls"),
                                        ("/owner/feedback", "Feedback")])
def test_each_owner_page_links_the_three_under_its_heading(owner_client, path, here):
    page = main_of(owner_client.get(path).text)
    nav = re.search(r'<nav class="segments" aria-label="Owner pages">(.*?)</nav>', page, re.S).group(1)
    assert re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', nav) == [
        ("/owner/accounts", "Accounts"), ("/owner/calls", "Calls"), ("/owner/feedback", "Feedback")]
    assert re.findall(r'aria-current="true">([^<]+)<', nav) == [here]
    assert page.index("</h1>") < page.index('aria-label="Owner pages"')


# ---------------------------------------------------------------- the words

def test_every_new_string_keeps_the_text_rules(owner_client, make_user):
    """The words this item writes: its constants, the two templates' own text, and each lede and line as drawn. A
    call's function name, a note's words and a count of 0 are data, not the page's words (C-6 draws a 0)."""
    for words in (*web.OWNER_OUTCOME_WORDS.values(), *web.FEEDBACK_DONE.values(),
                  *(label for label, _ in web.OWNER_LINKS)):
        assert tr.check(words, tr.PAGE) == [], words
    for name in ("owner_calls.html", "owner_feedback.html"):
        source = (Path(web.__file__).parent / "templates" / name).read_text("utf-8")
        found = [(p.text, f) for p in tr.template_text(source)
                 for f in tr.check(p.text, tr.TITLE if p.kind == "title" else tr.PAGE)]
        assert found == [], (name, found)
    bea = make_user(email="bea@example.com").id
    note = add_note(bea, "Plain words.", topic="food")
    drawn = [lede(owner_client.get(path).text) for path in (
        "/owner/calls", f"/owner/calls?account={bea}", "/owner/calls?no_account=1", "/owner/feedback",
        f"/owner/feedback?account={bea}", "/owner/feedback?account=987654")]
    assert drawn == ["Calls in the last 24 hours.", f"Account {bea}: calls in the last 24 hours.",
                     "Calls with no account, in the last 24 hours.", "1 note", "1 note", "0 notes"]
    confirm = plain(cards(owner_client.get(f"/owner/feedback?confirm={note}").text)[0])
    for words in (*drawn, "No calls in this window.", "Delete this note for good? This cannot be undone.",
                  "Calls around it", "More calls than shown", "Keep it", "Delete for good", "Topic: food"):
        assert tr.check(words, tr.PAGE) == [], words
    assert "Delete this note for good? This cannot be undone." in confirm and "Topic: food" in confirm


# ---------------------------------------------------------------- the three left MCP (C1, C5, C6)

def test_a_call_of_the_three_by_name_is_the_library_s_unknown_function_with_no_row(make_client, make_user):
    client = make_client(owner_user_id=OWNER)
    owner_token = sign(claims(sub=OWNER))
    note = add_note(make_user().id)
    before = count(CallLog)
    for name, arguments in (("owner_calls", {}), ("owner_feedback", {}), ("owner_delete_feedback", {"ids": [note]})):
        r = rpc(client, "tools/call", {"name": name, "arguments": arguments}, token=owner_token)
        result = r.json()["result"]
        assert result["isError"] is True and "structuredContent" not in result, (name, result)
        assert result["content"] == [{"type": "text", "text": f"Unknown tool: {name}"}], (name, result)
    assert count(CallLog) == before and count(Feedback) == 1
    from app import mcp_schemas, mcp_server
    for gone in ("OWNER_FUNCTIONS", "OWNER_ONLY", "is_owner"):
        assert not hasattr(mcp_server, gone), gone
    assert not [name for name in vars(mcp_schemas) if name.startswith("Owner") or name == "NoteAccount"]
    assert not {"owner_calls", "owner_feedback", "owner_delete_feedback"} & set(mcp_schemas.RESULTS)
    assert services.owner_feedback({"email": "bea@example.com"})["total"] == 1  # no email filter (C2): every note
