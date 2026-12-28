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


def form_at(page: str, action: str):
    [form] = [f for f in parse(page).find_all("form") if (f.attrs.get("action") or "").split("#")[0] == action
              and f.find_all("fieldset", "choices") and any(i.attrs.get("name") in NAMES for i in f.find_all("input"))]
    return form


def drawn(page: str, action: str = "/settings") -> dict[str, tuple[list, list]]:
    """{a question's name: (the values offered, those chosen)}, as the page's form draws them."""
    out: dict = {}
    for radio in form_at(page, action).find_all("input"):
        if radio.attrs.get("type") == "radio":
            values, chosen = out.setdefault(radio.attrs["name"], ([], []))
            values.append(radio.attrs["value"])
            chosen += [radio.attrs["value"]] if "checked" in radio.attrs else []
    return out


def key_of(page: str, action: str = "/settings") -> str:
    return next(i.attrs["value"] for i in form_at(page, action).find_all("input") if i.attrs.get("name") == "key")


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
    assert drawn(client.get("/settings").text) == {name: (values, []) for name, values in choices.items()}
    answer(next_step="always", detail=None)
    assert drawn(client.get("/settings").text) == {**{name: (values, []) for name, values in choices.items()},
                           "next_step": ([*choices["next_step"], ""], ["always"]), "detail": ([*choices["detail"], ""], [""])}


def test_every_word_of_a_question_is_on_the_page_and_tied_to_its_choices(client):
    sign_in(client)
    form = form_at(client.get("/settings").text, "/settings")
    sets = form.find_all("fieldset")
    assert len(sets) == len(QUESTIONS)
    for question, field in zip(QUESTIONS, sets):
        assert field.find_all("legend")[0].text() == question.asks
        [line] = [n for n in field.iter() if n.attrs.get("id") == field.attrs["aria-describedby"]]
        assert line.text() == question.changes
        assert [label.text() for label in field.find_all("label", "choice")] == [f"{c.words} {c.does}" for c in question.choices]
    assert [b.text() for b in form.find_all("button")] == ["Save answers"]


def test_a_value_no_choice_gives_keeps_nothing_and_leaves_what_was_chosen(client):
    sign_in(client)
    uid = answer(detail="takeaway")
    r = post(client, "/settings", card="answers", next_step="always", missed="shout")
    assert r.status_code == 400 and web.ANSWERS_ERROR in r.text and "shout" not in r.text
    assert drawn(r.text)["next_step"][1] == ["always"]
    for radio in form_at(r.text, "/settings").find_all("input"):
        if radio.attrs.get("type") == "radio":
            assert radio.attrs["aria-invalid"] == "true" and radio.attrs["aria-describedby"] == "answers-error"
    assert held(uid) == {"detail": "takeaway"}


def test_a_post_sent_twice_writes_once_and_lands_in_the_same_place(client):
    sign_in(client)
    uid, key = only_user().id, key_of(client.get("/settings").text)
    first, second = (post(client, "/settings", card="answers", **SOME, key=key) for _ in range(2))
    assert first.headers["location"] == second.headers["location"] == SETTINGS + "?saved=answers#answers"
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(PersonWant).where(PersonWant.user_id == uid)) == len(NAMES)
        assert list(s.scalars(select(CallLog.outcome).where(CallLog.function == "update_settings").order_by(CallLog.id)))[-1] == "repeat"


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
    assert drawn(client.get("/settings").text)["tone"] == (["plain", "warm"], [])
    post(client, "/settings", card="answers", tone="warm")
    settings_page = client.get("/settings").text
    assert drawn(settings_page, "/settings")["tone"] == (["plain", "warm", ""], ["warm"])
    assert 'Spotter goes by "Plain".' in html.unescape(settings_page)
    assert held(only_user().id) == {**NOTHING, "tone": "warm"}


# ---------------------------------------------------------------- Settings

def test_the_settings_card_changes_an_answer_takes_one_back_and_says_what_a_skip_means(client):
    sign_in(client)
    uid = answer(**{**NOTHING, **SOME})
    page = client.get("/settings").text
    offered = drawn(page, "/settings")
    assert (offered["next_step"][1], offered["missed"][1], offered["detail"][1]) == (["always"], ["push"], [""])
    for line in ('Spotter goes by "No, only my numbers".', 'Spotter goes by "Full detail".', 'Spotter goes by "Briefly, at the end".'):
        assert line in html.unescape(page)
    r = post(client, "/settings", card="answers", next_step="", missed="straight", detail="key_numbers")
    assert r.status_code == 303 and r.headers["location"] == SETTINGS + "?saved=answers#answers"
    assert held(uid) == {**NOTHING, "missed": "straight", "detail": "key_numbers"}
    [card] = [n for n in parse(client.get("/settings?saved=answers").text).iter() if n.attrs.get("id") == "answers"]
    assert "Your answers saved." in card.text()
    again = post(client, "/settings", card="answers", missed="straight", detail="key_numbers")
    assert again.headers["location"] == SETTINGS + "?saved=unchanged#answers"


# ---------------------------------------------------------------- Today

@pytest.mark.parametrize("sending, href, words", [
    (True, "/setup", "Set up your AI"), (False, "/settings#answers", "Choose how Spotter answers you")])
def test_the_line_is_on_today_alone_while_a_question_was_not_asked(client, sending, href, words):
    sign_in(client)
    if not sending:
        consent.take_back(only_user().id, "assistant")
    today = client.get("/today").headers["location"]
    line = lambda address: [(a.attrs["href"], a.text()) for a in parse(client.get(address).text).find_all("a")  # noqa: E731
                            if a.attrs.get("href") in ("/setup", "/settings#answers")]
    assert line(today) == [(href, f"{words}: 3 questions")]
    assert line("/day/2026-01-05") == []
    answer(detail="takeaway", missed=None)
    assert line(today) == [(href, f"{words}: 1 question")]
    answer(next_step=None)
    assert line(today) == []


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
    assert not any("person_want" in statement for statement in seen) and web.today_state not in trips


# ---------------------------------------------------------------- the line to send, and the rule

def test_the_message_is_one_line_that_asks_to_set_up_and_to_use_spotter_in_every_chat():
    assert agent_text.SETUP_MESSAGE == "Set up Spotter with me, and use it for my diet and exercise in all our chats."


def test_the_rule_is_one_block_whole_with_no_script_and_its_button_waits_for_one(client):
    sign_in(client)
    page = client.get("/settings/context").text
    blocks = re.findall(r'<code class="link-box wraps" id="paste-rule">.*?</code>\s*<div class="copy">.*?</div>\s*<script[^>]*></script>',
                        page, re.S)
    assert len(blocks) == 1 and page.count("copy.js") == 1 and 'href="/setup#forgets"' in page
    assert html.unescape(re.search(r">([^<]+)</code>", blocks[0])[1]) == agent_text.PASTE_RULE
    [button] = parse(blocks[0]).find_all("button")
    assert "hidden" in button.attrs and button.attrs["type"] == "button"
    assert button.attrs["data-copy-for"] == "paste-rule"
    assert f'id="{button.attrs["data-copy-said"]}" role="status"' in blocks[0]
    assert client.get("/static/copy.js").status_code == 200


def test_the_first_lines_of_the_hi_page_say_the_line_that_sets_the_ai_up(client):
    """2026-12-27: First day opens on the one line to say. The rule to paste stands on Set up, where its last lines lead."""
    page = parse(client.get("/hi").text)
    [head] = page.find_all(cls="opening")
    assert [n.text() for n in head.find_all("code")] == ["Set up Spotter with me, and use it for my diet and exercise in all our chats."]
    [on] = page.find_all("p", "next")
    assert [a.attrs["href"] for a in on.find_all("a")] == ["/setup"] and 'id="paste-rule"' in client.get("/setup").text
