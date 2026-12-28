"""The pages of the first-time set-up (contract first-time-set-up.md, piece 5): /start, /your-ai, Settings' card How
Spotter answers, the line on Today, the first lines of /hi, and the way there from the choices page. Synthetic data only;
no network."""
import html
import re
from urllib.parse import unquote

import pytest
from sqlalchemy import event, func, select

from app import agent_text, db, services, wants, web
from app.models import CallLog
from app.services import account, consent, memory
from app.services import wants as kept
from app.want_store import PersonWant
from app.wants import QUESTIONS, Choice, Question

from . import text_rules as tr
from .test_consent_web import callback, send_boxes, web_client  # noqa: F401 - fixture: the policy settings filled
from .test_pages_text import page_findings, parse
from .test_web import NO_WEB, SITE, client, only_user, post, seam, session_of, sign_in  # noqa: F401 - fixtures

NAMES = tuple(question.name for question in QUESTIONS)
START, YOUR_AI, TODAY, SETTINGS = SITE + "/start", SITE + "/your-ai", SITE + "/today", SITE + "/settings"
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


def drawn(page: str, action: str = "/start") -> dict[str, tuple[list, list]]:
    """{a question's name: (the values offered, those chosen)}, as the page's form draws them."""
    out: dict = {}
    for radio in form_at(page, action).find_all("input"):
        if radio.attrs.get("type") == "radio":
            values, chosen = out.setdefault(radio.attrs["name"], ([], []))
            values.append(radio.attrs["value"])
            chosen += [radio.attrs["value"]] if "checked" in radio.attrs else []
    return out


def key_of(page: str, action: str = "/start") -> str:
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
    (("terms", "health", "assistant"), False, YOUR_AI), (("terms", "health"), False, START),
    (("terms", "health", "assistant"), True, TODAY), (("terms",), False, SETTINGS + "?saved=unchanged#choices"),
])
def test_the_choices_page_leads_to_the_questions_until_they_were_asked(client, boxes, asked, to):
    sign_in(client, agree=False)
    first = send_boxes(client, boxes[:1])
    assert first.headers["location"] == SETTINGS + "?saved=unchanged#choices"
    if asked:
        answer(**NOTHING)
    assert send_boxes(client, boxes).headers["location"] == to


def test_a_new_person_goes_from_the_choices_to_their_own_ai_with_the_questions_a_link_away(client):
    assert callback(client).headers["location"] == SITE + "/consent"
    assert send_boxes(client, ("terms", "health", "assistant")).headers["location"] == YOUR_AI
    assert 'href="/start"' in client.get("/your-ai").text
    page = client.get("/start")
    assert page.status_code == 200 and set(drawn(page.text)) == set(NAMES)


def test_a_link_opened_signed_out_is_still_where_the_sign_in_lands_with_questions_not_asked(client):
    sign_in(client)
    post(client, "/sign-out")
    state = re.search(r"state=([^&]+)", client.get("/sign-in/go", params={"view": "/view?show=body"}).headers["location"])[1]
    landed = client.get("/auth/callback", params={"code": "good", "state": state})
    assert landed.headers["location"] == SITE + "/view?show=body"


def test_the_questions_need_a_sign_in_and_the_first_two_boxes(client):
    assert client.get("/start").headers["location"] == SITE + "/sign-in"
    sign_in(client, agree=False)
    send_boxes(client, ("terms",))
    for r in (client.get("/start"), post(client, "/start", next_step="always")):
        assert r.status_code == 303 and r.headers["location"] == SITE + "/consent"
    assert held(only_user().id) == {}


# ---------------------------------------------------------------- /start

@pytest.mark.parametrize("before, sent, after, choice", [
    ({}, {}, NOTHING, "every one blank"),
    ({}, SOME, {**NOTHING, **SOME}, "two chosen"),
    ({}, {**SOME, "skip": "all"}, NOTHING, "Skip all"),
    ({"next_step": "when_asked", "detail": None}, {**SOME, "skip": "all"}, {**NOTHING, "next_step": "when_asked"}, "Skip all, one kept"),
    ({**NOTHING, **SOME}, {"next_step": "", "missed": "briefly"}, {**NOTHING, "missed": "briefly"}, "one taken back, one changed"),
], ids=lambda v: v if isinstance(v, str) else "")
def test_one_post_settles_every_question(client, before, sent, after, choice):
    sign_in(client)
    uid = answer(**before) if before else only_user().id
    r = post(client, "/start", **sent)
    assert r.status_code == 303 and r.headers["location"] == YOUR_AI + "?saved=answers"
    assert held(uid) == after


@pytest.mark.parametrize("sending, to", [(True, "/your-ai"), (False, "/today")])
def test_it_leads_on_to_the_ai_while_sending_to_it_is_on(client, sending, to):
    sign_in(client)
    uid = only_user().id
    if not sending:
        consent.take_back(uid, "assistant")
    r = post(client, "/start", **SOME)
    assert r.headers["location"] == f"{SITE}{to}?saved=answers"
    assert post(client, "/start", **SOME).headers["location"] == f"{SITE}{to}?saved=unchanged"
    page = client.get(client.get(r.headers["location"]).headers["location"] if to == "/today" else r.headers["location"])
    assert page.status_code == 200 and '<p class="ok">Your answers saved.</p>' in page.text


def test_nothing_is_chosen_for_someone_not_asked_and_an_answer_or_a_skip_is_for_someone_who_was(client):
    sign_in(client)
    choices = {q.name: [c.value for c in q.choices] for q in QUESTIONS}
    page = client.get("/start").text
    assert drawn(page) == {name: (values, []) for name, values in choices.items()}
    assert 'name="skip"' in page
    answer(next_step="always", detail=None)
    page = client.get("/start").text
    assert 'name="skip"' in page  # 1 was not asked yet
    assert drawn(page) == {**{name: (values, []) for name, values in choices.items()},
                           "next_step": ([*choices["next_step"], ""], ["always"]), "detail": ([*choices["detail"], ""], [""])}
    answer(missed=None)
    assert 'name="skip"' not in client.get("/start").text  # none is left to skip


def test_every_word_of_a_question_is_on_the_page_and_tied_to_its_choices(client):
    sign_in(client)
    form = form_at(client.get("/start").text, "/start")
    sets = form.find_all("fieldset")
    assert len(sets) == len(QUESTIONS)
    for question, field in zip(QUESTIONS, sets):
        assert field.find_all("legend")[0].text() == question.asks
        [line] = [n for n in field.iter() if n.attrs.get("id") == field.attrs["aria-describedby"]]
        assert line.text() == question.changes
        assert [label.text() for label in field.find_all("label", "choice")] == [f"{c.words} {c.does}" for c in question.choices]
    assert [b.text() for b in form.find_all("button")] == ["Save", "Skip all"]


@pytest.mark.parametrize("path, more, back", [("/start", {}, "/start"), ("/settings", {"card": "answers"}, "/settings")])
def test_a_value_no_choice_gives_keeps_nothing_and_leaves_what_was_chosen(client, path, more, back):
    sign_in(client)
    uid = answer(detail="takeaway")
    r = post(client, path, **more, next_step="always", missed="shout")
    assert r.status_code == 400 and web.ANSWERS_ERROR in r.text and "shout" not in r.text
    assert drawn(r.text, back)["next_step"][1] == ["always"]
    for radio in form_at(r.text, back).find_all("input"):
        if radio.attrs.get("type") == "radio":
            assert radio.attrs["aria-invalid"] == "true" and radio.attrs["aria-describedby"] == "answers-error"
    assert held(uid) == {"detail": "takeaway"}


@pytest.mark.parametrize("sent", [SOME, {"skip": "all"}], ids=["Save", "Skip all"])
def test_a_post_sent_twice_writes_once_and_lands_in_the_same_place(client, sent):
    sign_in(client)
    uid, key = only_user().id, key_of(client.get("/start").text)
    first, second = (post(client, "/start", **sent, key=key) for _ in range(2))
    assert first.headers["location"] == second.headers["location"] == YOUR_AI + "?saved=answers"
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(PersonWant).where(PersonWant.user_id == uid)) == len(NAMES)
        assert list(s.scalars(select(CallLog.outcome).where(CallLog.function == "update_settings").order_by(CallLog.id)))[-1] == "repeat"


def test_a_post_with_no_form_token_or_past_the_write_limit_keeps_nothing(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    assert client.post("/start", data=SOME).status_code == 403
    from app.services import common
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)
    assert post(client, "/start", **SOME).status_code == 429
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
    page = client.get("/start").text
    assert drawn(page)["tone"] == (["plain", "warm"], []) and "All 4 questions are optional" in page
    post(client, "/start", tone="warm")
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
    (True, "/your-ai", "Set up your AI"), (False, "/start", "Choose how Spotter answers you")])
def test_the_line_is_on_today_alone_while_a_question_was_not_asked(client, sending, href, words):
    sign_in(client)
    if not sending:
        consent.take_back(only_user().id, "assistant")
    today = client.get("/today").headers["location"]
    line = lambda address: [(a.attrs["href"], a.text()) for a in parse(client.get(address).text).find_all("a")  # noqa: E731
                            if a.attrs.get("href") in ("/start", "/your-ai")]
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


# ---------------------------------------------------------------- /your-ai, and the rule

def switches(page: str) -> dict[str, str]:
    return {row.find_all("span")[0].text(): row.find_all("strong")[0].text()
            for row in parse(page).find_all("li", "entry-line")}


def steps_of(page: str) -> str:
    [steps] = parse(page).find_all("ol", "steps")
    return steps.text()


def test_the_steps_are_the_same_for_everyone_and_a_visitor_reads_no_database(client):
    r, seen = statements(lambda: client.get("/your-ai"))
    assert r.status_code == 200 and seen == [] and switches(r.text) == {}
    out = steps_of(r.text)
    for words in (agent_text.PASTE_RULE, tr.squash(agent_text.SETUP_MESSAGE), f"ask you {len(account.FIRST_QUESTIONS) + len(QUESTIONS)} short questions",
                  "What did I do last time?", "choose always allow for reading",
                  f"this rule is {len(agent_text.PASTE_RULE)}.", SITE + "/mcp"):
        assert words in out, words
    sign_in(client)
    assert steps_of(client.get("/your-ai").text) == out


def test_it_draws_with_web_sign_in_off(web_client):  # noqa: F811
    r = web_client(**NO_WEB).get("/your-ai")
    assert r.status_code == 200 and agent_text.PASTE_RULE in tr.squash(html.unescape(r.text))


@pytest.mark.parametrize("taken, keep, share, shown", [
    (None, None, None, ("On", "On", "On")),  # until they choose, notes are as the boxes they ticked say
    (None, False, False, ("On", "Off", "Off")), (None, True, False, ("On", "On", "Off")),
    (None, True, True, ("On", "On", "On")), ("assistant", False, False, ("Off", "Off", "Off")),
    ("assistant", None, None, ("Off", "On", "Off")),
    ("health", None, None, ("Off", "Off", "Off")),  # the third box works only with the second
])
def test_signed_in_it_says_what_is_on_for_that_person(client, taken, keep, share, shown):
    sign_in(client)
    uid = only_user().id
    if keep is not None:
        assert "error" not in memory.set_choices(uid, keep=keep, share=share, revision=0)
    if taken:
        consent.take_back(uid, taken)
    page = client.get("/your-ai").text
    assert tuple(switches(page).values()) == shown
    assert ("your AI cannot read or log for you" in page) is (shown[0] == "Off")
    assert 'href="/settings#choices"' in page and 'href="/settings/context"' in page


def test_the_message_is_typed_in_by_each_link_and_copied_whole_and_only_the_person_sends_it(client):
    page = client.get("/your-ai").text
    links = [a for a in parse(page).find_all("a") if a.text().startswith("Open in ")]
    assert [a.text() for a in links] == [f"Open in {app}" for app, _ in web.OPEN_IN]
    for a, (_, start) in zip(links, web.OPEN_IN):
        address = a.attrs["href"]
        assert address.startswith(start) and unquote(address.removeprefix(start)) == agent_text.SETUP_MESSAGE
        assert len(address) < 2000 and re.fullmatch(r"[\x21-\x7e]+", address)  # longer ones were seen cut or refused
        assert a.attrs["target"] == "_blank" and a.attrs["rel"] == "noopener"
    held_words = re.search(r'id="setup-message">([^<]+)</code>', page)[1]
    assert html.unescape(held_words) == agent_text.SETUP_MESSAGE
    buttons = {b.attrs["data-copy-for"]: b for b in parse(page).find_all("button") if "data-copy-for" in b.attrs}
    assert set(buttons) == {"setup-message", "paste-rule"} and all("hidden" in b.attrs for b in buttons.values())
    assert page.index("copy.js") > page.index('data-copy-for="paste-rule"') > page.index('data-copy-for="setup-message"')


def test_the_message_is_one_line_that_asks_to_set_up_and_to_use_spotter_in_every_chat():
    assert agent_text.SETUP_MESSAGE == "Set up Spotter with me, and use it for my diet and exercise in all our chats."


def test_the_rule_is_one_block_on_both_pages_whole_with_no_script_and_its_button_waits_for_one(client):
    sign_in(client)
    blocks = []
    for path in ("/your-ai", "/settings/context"):
        page = client.get(path).text
        found = re.search(r'<code class="link-box wraps" id="paste-rule">.*?</code>\s*<div class="copy">.*?</div>\s*<script[^>]*></script>',
                          page, re.S)
        assert found and page.count("copy.js") == 1, path
        blocks.append(found.group())
    assert blocks[0] == blocks[1]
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


# ---------------------------------------------------------------- the checks every page here has

@pytest.mark.parametrize("state", ["new", "answered", "a skip"])
@pytest.mark.parametrize("path, main, tab", [("/start", {"page", "form-page"}, None), ("/your-ai", {"page", "privacy-page"}, None)])
def test_the_pages_keep_the_page_rules(client, path, main, tab, state):
    sign_in(client)
    uid = only_user().id
    if state != "new":
        answer(**(SOME if state == "answered" else NOTHING))
    page = client.get(path)
    assert "script-src 'self'" in page.headers["content-security-policy"] and "unsafe" not in page.headers["content-security-policy"]
    dom = parse(page.text)
    # The contract gives the choices' words and the rule word for word, so the rules read what is around them.
    given = [agent_text.PASTE_RULE, *(choice.words for question in QUESTIONS for choice in question.choices)]
    assert page_findings(path, page.text, given, uid) == []
    [shown] = dom.find_all("main")
    assert set(shown.classes) == main and not [a for a in dom.iter() if "aria-current" in a.attrs]
    assert [n.attrs for n in dom.find_all("script")] == ([{"src": "/static/copy.js"}] if path == "/your-ai" else [])
    ids = [n.attrs["id"] for n in dom.iter() if "id" in n.attrs]
    assert len(set(ids)) == len(ids)
    for node in dom.iter():
        assert "style" not in node.attrs and not any(name.startswith("on") for name in node.attrs)
        for name in ("aria-labelledby", "aria-describedby"):
            assert set((node.attrs.get(name) or "").split()) <= set(ids), node.attrs
        if node.tag == "input" and node.attrs.get("type") == "radio":
            assert [a for a in node.ancestors() if a.tag == "label"]
    assert len(dom.find_all("h1")) == 1


def test_the_questions_page_counts_toward_the_page_limit(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(web, "PAGE_LIMIT", 1)
    assert client.get("/start").status_code == 200
    assert client.get("/start").status_code == 429
    assert client.get("/your-ai").status_code == 200  # the same words for everyone, as /hi
