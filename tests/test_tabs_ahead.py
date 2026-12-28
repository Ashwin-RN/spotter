"""The tabs that load ahead (contract signed-in-look.md, decision 22): which pages may ask Spotter's own address, that nothing of it
is kept, and that an answer fetched ahead is no visit. And the 2 places that took one amount for another: the amounts' form of a page
opened a while ago, and the count of what a delete takes. Made-up data, no network."""

import re
import time

import pytest

from app import db, services, site, web
from app.models import User
from tests.test_pages_text import parse
from tests.test_web import client, only_user, plant_session, post, seam, session_of, sign_in, today_of, web_client  # noqa: F401 - fixtures

STRICT = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; "
          "frame-ancestors 'none'")
AHEAD = {"Spotter-Ahead": "1"}
DAY = 24 * 3600


def tabs() -> list[str]:
    return [f"/day/{today_of(only_user()).isoformat()}", "/progress", "/goals", "/settings"]


def may_ask(answer) -> bool:
    """Whether the page may ask for the others, by its policy, which is one of the 2 there are; its script is told the same."""
    policy = answer.headers["content-security-policy"]
    assert policy in (STRICT, STRICT + "; connect-src 'self'")
    assert (policy != STRICT) == bool(re.search(r"<body[^>]* data-ahead[ >]", answer.text))
    return policy != STRICT


def test_the_4_tabs_alone_may_ask_spotters_own_address(client):
    assert not any(may_ask(client.get(path)) for path in ("/", "/hi", "/faq", "/setup", "/sign-in", "/nothing-here"))
    sign_in(client)
    services.log_lifts(only_user().id, {"sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "claude")
    assert {path: may_ask(client.get(path)) for path in tabs()} == dict.fromkeys(tabs(), True)
    others = ["/", "/hi", "/foods", "/routines", "/progress/back-squat", "/settings/delete", "/settings/stop-health", "/consent",
              "/nothing-here"]
    assert {path: may_ask(client.get(path)) for path in others} == dict.fromkeys(others, False)
    assert client.get(site.FILES["tabs.js"]).headers["content-security-policy"] == STRICT


def test_the_answer_to_a_form_and_a_person_still_setting_up_ask_nothing(client):
    sign_in(client)
    refused = [post(client, "/goals", kind="lift"), post(client, "/settings/targets", calorie_target_kcal="abc")]
    assert [r.status_code for r in refused] == [400, 400] and not any(may_ask(r) for r in refused)
    with db.session_scope() as s:
        s.get(User, only_user().id).time_zone = None
    assert not any(may_ask(client.get(path)) for path in tabs())


def test_with_the_health_data_taken_back_settings_asks_nothing(client):
    sign_in(client)
    assert post(client, "/settings/stop-health").status_code in (200, 303)
    shown = client.get("/settings")
    assert shown.status_code == 200 and not may_ask(shown)


def test_an_answer_ahead_is_the_page_itself_and_is_never_kept(client):
    sign_in(client)
    for path in tabs():
        ahead, opened = client.get(path, headers=AHEAD), client.get(path)
        assert ahead.headers["cache-control"] == opened.headers["cache-control"] == "no-store", path
        key = re.compile(r'name="key" value="[^"]*"|data-today-lasts="\d+"')  # a write key and the seconds left are each answer's own
        assert key.sub("", ahead.text) == key.sub("", opened.text), path
    script = client.get(site.FILES["tabs.js"]).text
    assert not re.search(r"localStorage|sessionStorage|indexedDB|caches\b|serviceWorker|document\.cookie", script)
    assert "cache: 'no-store'" in script and "redirect: 'manual'" in script


def test_an_answer_ahead_is_no_visit_and_does_not_lengthen_the_sign_in(client):
    sign_in(client, keep=True)
    past = int(time.time()) - 2 * DAY
    plant_session(client, {**session_of(client), web.SIGNED_IN_AT: past, web.LAST_VISIT: past})
    for path in tabs():
        assert "set-cookie" not in client.get(path, headers=AHEAD).headers, path
    assert session_of(client)[web.LAST_VISIT] == past
    assert client.get("/foods", headers=AHEAD).headers["set-cookie"]  # on any other address the header says nothing
    assert session_of(client)[web.LAST_VISIT] > past


def test_a_session_past_its_400_days_or_signed_out_gets_nothing_ahead(client):
    sign_in(client)
    good = session_of(client)
    plant_session(client, {**good, web.SIGNED_IN_AT: int(time.time()) - 401 * DAY, web.LAST_VISIT: int(time.time()) - 401 * DAY})
    assert [client.get(path, headers=AHEAD).status_code for path in tabs()] == [303] * 4
    plant_session(client, good)
    assert client.get("/goals", headers=AHEAD).status_code == 200
    post(client, "/sign-out")
    plant_session(client, good)  # the same cookie on another device
    assert [client.get(path, headers=AHEAD).status_code for path in tabs()] == [303] * 4


def test_answers_ahead_are_counted_beside_the_page_limit(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(web, "PAGE_LIMIT", 3)
    assert [client.get("/goals", headers=AHEAD).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert [client.get("/goals").status_code for _ in range(4)] == [200, 200, 200, 429]
    assert client.get("/foods", headers=AHEAD).status_code == 429  # no way round the limit on another address


# ---------------------------------------------------------------- the amounts' form, and what a delete takes

def form_of(page: str) -> dict[str, str]:
    """What the amounts' form sends when it is saved untouched."""
    [form] = [f for f in parse(page).find_all("form") if (f.attrs.get("action") or "").startswith("/settings/targets")]
    fields = [f for f in form.find_all("input") if f.attrs.get("type") != "checkbox" or "checked" in f.attrs]
    return {f.attrs["name"]: f.attrs.get("value") or ("on" if f.attrs.get("type") == "checkbox" else "") for f in fields}


@pytest.fixture
def opened(client):
    """(the client, the amounts' form as it was opened): then the assistant changes the calories and the switch."""
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"calorie_target_kcal": 2000, "protein_target_g": 100}, "web")
    sent = form_of(client.get("/goals").text)
    services.update_settings(uid, {"calorie_target_kcal": 2400, "add_back_exercise_kcal": True}, "claude")
    return client, sent


def kept() -> tuple:
    user = only_user()
    return user.calorie_target_kcal, user.protein_target_g, user.add_back_exercise_kcal


def test_a_form_opened_before_a_change_puts_back_nothing_it_was_not_asked_to(opened):
    client, sent = opened
    assert client.post("/settings/targets", data={**sent, "protein_target_g": "130"}).status_code == 303
    assert kept() == (2400, 130, True)


def test_nor_does_it_once_it_was_sent_back_with_an_error(opened):
    client, sent = opened
    refused = client.post("/settings/targets", data={**sent, "protein_target_g": "abc"})
    assert refused.status_code == 400
    again = form_of(refused.text)
    assert (again["calorie_target_kcal"], again["protein_target_g"]) == ("2000", "abc")
    assert client.post("/settings/targets", data={**again, "protein_target_g": "130"}).status_code == 303
    assert kept() == (2400, 130, True)


def test_a_field_the_person_did_change_is_saved_over_the_newer_one(opened):
    client, sent = opened
    client.post("/settings/targets", data={**sent, "calorie_target_kcal": "", "add_back_exercise_kcal": "on"})
    assert kept() == (None, 100, True)


def test_a_delete_counts_goals_and_amounts_apart(client):
    sign_in(client)
    uid = only_user().id
    line = "Amounts of steps, sleep and water"
    assert dict(web._delete_counts(uid))["Goals"] == 0 and line not in dict(web._delete_counts(uid))
    services.update_settings(uid, {"calorie_target_kcal": 2000}, "web")
    for thing, each_day in (("sleep", 8), ("water", 2000), ("steps", 10000)):
        assert "error" not in services.set_goal(uid, {"amount_of": thing, "target_value": each_day}, "claude")
    assert "error" not in services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "target_value": 100}, "claude")
    counts = dict(web._delete_counts(uid))
    assert (counts["Goals"], counts[line]) == (1, 3)
