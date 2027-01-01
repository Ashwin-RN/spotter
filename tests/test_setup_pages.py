"""The first-time set-up on the web (contract first-time-set-up.md, pieces 5 and 6): Settings' card How Spotter answers, the
line on Today, the first lines of /hi, the rule to paste, and the way on from the choices page. Synthetic data only; no
network."""
import html
import re

import pytest
from sqlalchemy import event, func, select

from app import agent_text, db, services, wants, web
from app.models import CallLog
from app.services import account, consent
from app.services import wants as kept
from app.want_store import PersonWant
from app.wants import QUESTIONS, Choice, Question

from . import signed_in
from .test_consent_web import callback, send_boxes, web_client  # noqa: F401 - fixture: the policy settings filled
from .test_pages_text import parse
from .test_web import SITE, client, only_user, post, seam, session_of, sign_in  # noqa: F401 - fixtures

NAMES = tuple(question.name for question in QUESTIONS)
SET_UP, TODAY, SETTINGS = SITE + "/setup", SITE + "/today", SITE + "/settings"
SOME = {"next_step": "always", "missed": "push"}
NOTHING = dict.fromkeys(NAMES)


def held(user_id: int) -> dict:
    """{name: the value kept, or None for a skip}, for the questions asked."""
    with db.new_session() as s:
        return {row.name: row.answer for row in s.scalars(select(PersonWant).where(PersonWant.user_id == user_id))}


def answer(**values) -> int:
    uid = only_user().id
    out = services.update_settings(uid, values, "web")
    assert "error" not in out and "errors" not in out, out
    return uid


def form_at(page: str, name: str):
    """The form of one question on Settings: the one that says it asks it."""
    [form] = [f for f in signed_in.panel(page, "Your AI").find_all("form") if signed_in.sends(f).get("asks") == name]
    return form


def drawn(page: str) -> dict[str, tuple[list, list]]:
    """{a question's name: (the values offered, those chosen)}, as each question's own form draws them, in the page's order."""
    out: dict = {}
    for question in web.QUESTIONS:
        radios = [i for i in form_at(page, question.name).find_all("input") if i.attrs.get("type") == "radio"]
        assert {radio.attrs["name"] for radio in radios} == {question.name}
        out[question.name] = ([r.attrs["value"] for r in radios], [r.attrs["value"] for r in radios if "checked" in r.attrs])
    return out


def pressed(page: str, name: str, value: str | None) -> dict:
    """What a question's own form sends with this answer chosen, None for nothing chosen, its form token left out."""
    form = signed_in.sends(form_at(page, name))
    assert (form.pop("button"), form.pop("to")) == ("Save", "post /settings#answers") and form.pop("csrf_token")
    assert re.fullmatch(r"[\w-]{22}", form["key"]) and (form["card"], form["asks"]) == ("answers", name)
    return form if value is None else {**form, name: value}


def statements(fn) -> tuple[object, list[str]]:
    seen: list[str] = []
    note = lambda conn, cursor, statement, *_: seen.append(statement)  # noqa: E731
    event.listen(db.get_engine(), "before_cursor_execute", note)
    try:
        return fn(), seen
    finally:
        event.remove(db.get_engine(), "before_cursor_execute", note)


# ---------------------------------------------------------------- the way there

@pytest.mark.parametrize("boxes, asked, to", [
    (("terms", "health", "assistant"), False, SET_UP), (("terms", "health"), False, TODAY),
    (("terms", "health", "assistant"), True, TODAY), (("terms",), False, SETTINGS + "?saved=unchanged#choices"),
])
def test_the_choices_page_leads_to_set_up_until_the_questions_were_asked(client, boxes, asked, to):
    sign_in(client, agree=False)
    first = send_boxes(client, boxes[:1])
    assert first.headers["location"] == SETTINGS + "?saved=unchanged#choices"
    if asked:
        answer(**NOTHING)
    assert send_boxes(client, boxes).headers["location"] == to


def test_a_new_person_goes_from_the_choices_to_set_up(client):
    assert callback(client).headers["location"] == SITE + "/consent"
    assert send_boxes(client, ("terms", "health", "assistant")).headers["location"] == SET_UP
    assert client.get("/setup").status_code == 200


def test_a_link_opened_signed_out_is_still_where_the_sign_in_lands_with_questions_not_asked(client):
    sign_in(client)
    post(client, "/sign-out")
    state = re.search(r"state=([^&]+)", client.get("/sign-in/go", params={"view": "/view?show=body"}).headers["location"])[1]
    landed = client.get("/auth/callback", params={"code": "good", "state": state})
    assert landed.headers["location"] == SITE + "/view?show=body"


def test_the_questions_need_a_sign_in_and_the_first_two_boxes(client):
    assert client.get("/settings").headers["location"] == SITE + "/sign-in"
    sign_in(client, agree=False)
    send_boxes(client, ("terms",))
    assert "answers-title" not in client.get("/settings").text
    r = post(client, "/settings", card="answers", next_step="always")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/consent"
    assert held(only_user().id) == {}


# ---------------------------------------------------------------- the questions, on Settings' card

@pytest.mark.parametrize("before, sent, after, choice", [
    ({}, {}, NOTHING, "every one blank"),
    ({}, SOME, {**NOTHING, **SOME}, "two chosen"),
    ({**NOTHING, **SOME}, {"next_step": "", "missed": "briefly"}, {**NOTHING, "missed": "briefly"}, "one taken back, one changed"),
], ids=lambda v: v if isinstance(v, str) else "")
def test_one_post_settles_every_question(client, before, sent, after, choice):
    sign_in(client)
    uid = answer(**before) if before else only_user().id
    r = post(client, "/settings", card="answers", **sent)
    assert r.status_code == 303 and r.headers["location"] == SETTINGS + "?saved=answers#answers"
    assert held(uid) == after


def test_nothing_is_chosen_for_someone_not_asked_and_an_answer_or_a_skip_is_for_someone_who_was(client):
    sign_in(client)
    choices = {q.name: [c.value for c in q.choices] for q in QUESTIONS}
    page = client.get("/settings").text
    assert drawn(page) == {name: (values, []) for name, values in choices.items()}
    rows = lambda page: signed_in.rows(signed_in.panel(page, "Your AI"))  # noqa: E731
    names = {q.name: web.answer_row(q)[0] for q in QUESTIONS}
    assert {name: rows(page)[said] for name, said in names.items()} == dict.fromkeys(NAMES, "Not set")
    answer(next_step="always", detail=None)
    page = client.get("/settings").text
    assert drawn(page) == {**{name: (values, []) for name, values in choices.items()},
                           "next_step": ([*choices["next_step"], ""], ["always"]), "detail": ([*choices["detail"], ""], [""])}
    assert (rows(page)[names["detail"]], rows(page)[names["missed"]]) == ("Not set", "Not set")


def test_every_word_of_a_question_is_on_the_page_and_tied_to_its_choices(client):
    sign_in(client)
    page = client.get("/settings").text
    for question in QUESTIONS:
        form = form_at(page, question.name)
        [field] = form.find_all("fieldset")
        assert field.find_all("legend")[0].text() == question.asks
        [line] = [n for n in field.iter() if n.attrs.get("id") == field.attrs["aria-describedby"]]
        assert line.text() == question.changes
        assert [label.text() for label in field.find_all("label", "choice")] == [f"{c.words} {c.does}" for c in question.choices]
        assert [b.text() for b in form.find_all("button")] == ["Save"]
    asked = [f for f in signed_in.main(page).find_all("form") if "asks" in signed_in.sends(f)]
    assert [signed_in.sends(f)["asks"] for f in asked] == list(NAMES)  # a form each, and no other


def test_a_value_no_choice_gives_keeps_nothing_and_leaves_what_was_chosen(client):
    sign_in(client)
    uid = answer(detail="takeaway")

    def refused(page: str) -> dict:
        """{a question's name: (what is chosen, whether its row is open, whether every choice is tied to the error)}"""
        out = {}
        for question in QUESTIONS:
            row = signed_in.row(signed_in.panel(page, "Your AI"), web.answer_row(question)[0])
            radios = [i for i in row.find_all("input") if i.attrs.get("type") == "radio"]
            tied = {(i.attrs.get("aria-invalid"), i.attrs.get("aria-describedby")) for i in radios}
            assert tied in ({("true", "answers-error")}, {(None, None)})
            assert ([signed_in.text(p) for p in row.find_all("p", "error")] == [web.ANSWERS_ERROR]) == ((None, None) not in tied)
            out[question.name] = (drawn(page)[question.name][1], "open" in row.attrs, (None, None) not in tied)
        return out

    # One question's own form, with a value it does not offer: said in its row, and the rest stand as they are kept.
    r = post(client, "/settings", **pressed(client.get("/settings").text, "missed", "shout"))
    assert r.status_code == 400 and "shout" not in r.text
    assert refused(r.text) == {"next_step": ([], False, False), "detail": (["takeaway"], False, False),
                               "missed": ([], True, True)}
    # Several at once: what was chosen for each is kept on the page.
    r = post(client, "/settings", card="answers", asks=["next_step", "missed"], next_step="always", missed="shout")
    assert r.status_code == 400 and "shout" not in r.text
    assert refused(r.text)["next_step"][0] == ["always"] and held(uid) == {"detail": "takeaway"}


def test_a_post_sent_twice_writes_once_and_lands_in_the_same_place(client):
    sign_in(client)
    uid, form = only_user().id, pressed(client.get("/settings").text, "missed", "push")

    def sent_twice(rows: int, **sent) -> None:
        first, second = (post(client, "/settings", **sent) for _ in range(2))
        assert first.headers["location"] == second.headers["location"] == SETTINGS + "?saved=answers#answers"
        with db.new_session() as s:
            assert s.scalar(select(func.count()).select_from(PersonWant).where(PersonWant.user_id == uid)) == rows
            log = select(CallLog.outcome).where(CallLog.function == "update_settings").order_by(CallLog.id)
            assert list(s.scalars(log))[-1] == "repeat"

    sent_twice(1, **form)  # its own question's row, and no other's
    assert held(uid) == {"missed": "push"}
    # A post that names no question answers every one of them.
    sent_twice(len(NAMES), card="answers", **SOME, key=pressed(client.get("/settings").text, "missed", None)["key"])


def test_a_post_with_no_form_token_or_past_the_write_limit_keeps_nothing(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    assert client.post("/settings", data={**SOME, "card": "answers"}).status_code == 403
    from app.services import common
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)
    assert post(client, "/settings", card="answers", **SOME).status_code == 429
    assert held(uid) == {}


# ---------------------------------------------------------------- a fourth question

def test_a_fourth_question_shows_and_is_kept_with_no_change_to_a_page(client, monkeypatch):
    fourth = Question("tone", "How should it sound?", "The words around your numbers.", (
        Choice("plain", "Plain", "Short words.", "They like plain words."),
        Choice("warm", "Warm", "A friendly word too.", "They like a friendly word.")), "plain")
    more = (*QUESTIONS, fourth)
    for module in (wants, kept, account, web):
        monkeypatch.setattr(module, "QUESTIONS", more)
    monkeypatch.setitem(wants.BY_NAME, "tone", fourth)
    monkeypatch.setitem(account.SETTABLE, "tone", account._want(fourth))
    sign_in(client)
    page = client.get("/settings").text
    assert drawn(page)["tone"] == (["plain", "warm"], [])
    assert post(client, "/settings", **pressed(page, "tone", "warm")).status_code == 303
    settings_page = client.get("/settings").text
    assert drawn(settings_page)["tone"] == (["plain", "warm", ""], ["warm"])
    assert 'Spotter goes by "Plain".' in html.unescape(settings_page)
    assert held(only_user().id) == {"tone": "warm"}
    post(client, "/settings", card="answers", tone="warm")  # a post that names no question answers every one
    assert held(only_user().id) == {**NOTHING, "tone": "warm"}


# ---------------------------------------------------------------- Settings

def test_settings_changes_an_answer_takes_one_back_and_says_what_a_skip_means(client):
    sign_in(client)
    uid = answer(**{**NOTHING, **SOME})
    page = client.get("/settings").text
    offered = drawn(page)
    assert (offered["next_step"][1], offered["missed"][1], offered["detail"][1]) == (["always"], ["push"], [""])
    for name, line in (("next_step", 'Spotter goes by "No, only my numbers".'), ("detail", 'Spotter goes by "Full detail".'),
                       ("missed", 'Spotter goes by "Briefly, at the end".')):
        assert line in signed_in.text(form_at(page, name))
    now = {**NOTHING, **SOME}
    for name, value, kept_as in (("next_step", "", None), ("missed", "straight", "straight"),
                                 ("detail", "key_numbers", "key_numbers")):
        r = post(client, "/settings", **pressed(client.get("/settings").text, name, value))
        assert r.status_code == 303 and r.headers["location"] == SETTINGS + "?saved=answers#answers"
        now[name] = kept_as
        assert held(uid) == now  # the others are left as they were
    page = client.get("/settings?saved=answers").text
    # The saved line stands right over the list the address leads to.
    assert re.search(r'<p class="ok">Your answers saved\.</p>\s*<div class="list on" id="answers">', page)
    again = post(client, "/settings", **pressed(page, "missed", "straight"))
    assert again.headers["location"] == SETTINGS + "?saved=unchanged#answers"


# ---------------------------------------------------------------- Today

@pytest.mark.parametrize("sending, href, words", [
    (True, "/setup", "Set up your AI"), (False, "/settings#answers", "Choose how Spotter answers you")])
def test_the_line_is_on_today_alone_while_a_question_was_not_asked(client, sending, href, words):
    """With nothing logged the invitation says how many there are, and once there is an entry, a line of its own and a row of
    More. Each goes when the last is answered or skipped."""
    sign_in(client)
    if not sending:
        consent.take_back(only_user().id, "assistant")
    today = client.get("/today").headers["location"]

    def said(address: str) -> tuple[str, list]:
        page = signed_in.main(client.get(address).text)
        [lead] = [signed_in.text(p) for p in page.find_all("p", "lead")] or [""]
        return lead, [(a.attrs["href"], signed_in.text(a)) for a in page.find_all("a") if words in a.text()]

    steps = (({}, "3 questions"), ({"detail": "takeaway", "missed": None}, "1 question"), ({"next_step": None}, None))
    # Nothing is logged yet.
    for answered, asks in steps:
        if answered:
            answer(**answered)
        if sending:
            then = f"It asks you {asks}. Then tell" if asks else "Then tell"
            assert said(today) == (f"Send this to your AI. {then} it what you eat, lift or do.", [])
        else:
            assert said(today) == ("Sending to your AI is off. You can add things by hand below.",
                                   [(href, f"{words}: {asks}")] if asks else [])
        assert said("/day/2026-01-05")[1] == []
    with db.session_scope() as s:  # none of them asked, as a new person's
        s.query(PersonWant).delete()
    assert post(client, f"{today.removeprefix(SITE)}/weigh-in", kg="80").status_code == 303
    for answered, asks in steps:
        if answered:
            answer(**answered)
        assert said(today) == ("", [(href, f"{words}: {asks}")] if asks else [])
        assert said("/day/2026-01-05")[1] == []


def test_the_line_costs_today_one_short_read_in_the_trip_that_was_there_and_another_day_nothing(client, monkeypatch):
    sign_in(client)
    today = client.get("/today").headers["location"]
    trips = []
    run = web._db
    monkeypatch.setattr(web, "_db", lambda function, *args: (trips.append(function), run(function, *args))[1])
    _, seen = statements(lambda: client.get(today))
    assert sum("person_want" in statement for statement in seen) == 1
    assert trips.count(web.today_state) == 1 and services.account_empty not in trips and web.held_wants not in trips
    trips.clear()
    _, seen = statements(lambda: client.get("/day/2026-01-05"))
    assert sum("person_want" in statement for statement in seen) == trips.count(web.record_look) == 1  # the look the page wears
    assert web.today_state not in trips and web.held_wants not in trips


# ---------------------------------------------------------------- the line to send, and the rule

def test_the_message_is_one_line_that_asks_to_set_up_and_to_use_spotter_in_every_chat():
    assert agent_text.SETUP_MESSAGE == "Set up Spotter with me, and use it for my diet and exercise in all our chats."


def test_the_rule_is_one_block_whole_with_no_script_and_its_button_waits_for_one(client):
    sign_in(client)
    page = client.get("/settings/context").text
    blocks = re.findall(r'<div class="copy"><code id="paste-rule">.*?</code><button[^>]*>Copy</button></div>', page, re.S)
    assert len(blocks) == 1 and page.count("/static/site/page.js") == 1 and 'href="/setup#forgets"' in page
    assert html.unescape(re.search(r">([^<]+)</code>", blocks[0])[1]) == agent_text.PASTE_RULE
    [button] = parse(blocks[0]).find_all("button")
    assert "hidden" in button.attrs and button.attrs["type"] == "button"
    assert button.attrs["data-copy-for"] == "paste-rule"
    assert button.attrs["aria-label"] == "Copy the rule" and button.attrs["aria-live"] == "polite"
    assert client.get("/static/site/page.js").status_code == 200


def test_the_first_lines_of_the_hi_page_say_the_line_that_sets_the_ai_up(client):
    """2026-12-27: First day opens on the one line to say. The rule to paste stands on Set up, where its last lines lead."""
    page = parse(client.get("/hi").text)
    [head] = page.find_all(cls="opening")
    assert [n.text() for n in head.find_all("code")] == ["Set up Spotter with me, and use it for my diet and exercise in all our chats."]
    [on] = page.find_all("p", "next")
    assert [a.attrs["href"] for a in on.find_all("a")] == ["/setup"] and 'id="paste-rule"' in client.get("/setup").text
