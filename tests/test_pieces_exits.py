"""The ways back to a page of the record (the page contract, section 8 and T10). An entry changed, deleted or brought back
from such a page carries the page's link in one hidden field, back, and every exit of every page it goes through lands on
that link again, at the entry. One function decides it (web.landing). With no back, or one that cannot be read, every
address, form and page is as it was. Every store switched here but where a test says so. Synthetic data only; no
network; in-process clients only."""

import re
from datetime import date, timedelta
from html import unescape
from urllib.parse import parse_qsl, urlsplit

import pytest

from app import db, pieces, services, web
from app.services import common
from tests.test_notes_entries import _mixed_person, climb, eat, log_run, log_waist, log_weight
from tests.test_pieces_sign_in import longest_link
from tests.test_rebirth_agent_surface import mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import SITE, client, only_user, post, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

BACK = "/view?show=body&over=1y"
TODAY = DAY.isoformat()
EARLIER = (DAY - timedelta(days=30)).isoformat()
BAD = ("https://elsewhere.example/view?show=body", "//elsewhere.example/view", "/today", "/view?show=<script>alert(1)",
       "/view?show=nothing-known", "/view?on=2026-12-18", "javascript:alert(1)", "/view/../settings", "/view#top", "",
       "/view?show=body\r\nx: y")
KINDS = tuple(web.EDIT_FIELDS)
FIELD = {"bodyweight": ("kg", "80.5"), "measurement": ("value", "81"), "lift_session": ("notes", "felt strong"),
         "food_entry": ("kcal", "510"), "cardio_entry": ("minutes", "31")}


# ---------------------------------------------------------------- helpers

def made(uid, kind: str) -> int:
    if kind == "bodyweight":
        return ok(log_weight(uid))["id"]
    if kind == "measurement":
        return ok(log_waist(uid))["id"]
    if kind == "food_entry":
        return ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch"}))["ids"][0]
    if kind == "cardio_entry":
        return ok(log_run(uid))["id"]
    if kind == "climb":
        return climb(uid)
    return ok(services.log_lifts(uid, {"sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 8}]}, "claude"))["id"]


def estimate(uid) -> int:
    return ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch", "estimated": True, "portion": "a bowl"}))["ids"][0]


def now_at(uid, kind: str, entry_id: int) -> str:
    """The entry's revision as it stands."""
    return str(services.get_entry(uid, kind, entry_id)["entry"]["revision"])


def form_of(html: str, action: str) -> dict:
    """The drawn values of the form with this address, as a browser sends them, its token and key left out."""
    form = re.search(rf'<form[^>]*action="{re.escape(action)}".*?</form>', html, re.S).group(0)
    out = {}
    for tag in re.findall(r"<input[^>]*>", form):
        held = dict(re.findall(r'(\w+)="([^"]*)"', tag))
        out[held["name"]] = unescape(held.get("value", ""))
    for name, text in re.findall(r'<textarea[^>]*name="(\w+)"[^>]*>(.*?)</textarea>', form, re.S):
        out[name] = unescape(text).strip()
    for name, inside in re.findall(r'<select[^>]*name="(\w+)"[^>]*>(.*?)</select>', form, re.S):
        chosen = re.search(r'<option value="([^"]*)" selected', inside)
        out[name] = unescape(chosen.group(1)) if chosen else ""
    return {k: v for k, v in out.items() if k not in ("csrf_token", "key")}


def bare(html: str) -> str:
    """A page without what differs at every drawing: each form's key."""
    return re.sub(r'name="key" value="[^"]*"', 'name="key"', html)


def place(kind: str, entry_id) -> str:
    return f"{kind.replace('_', '-')}-{entry_id}"


def landed(r) -> tuple[str, dict, str]:
    """(the address without its marks, the marks, the place on the page) a redirect goes to."""
    assert r.status_code == 303, (r.status_code, r.text[-600:])
    parts = urlsplit(r.headers["location"])
    marks = {k: v for k, v in parse_qsl(parts.query) if k in ("saved", "deleted", "restored")}
    rest = "&".join(q for q in parts.query.split("&") if q and q.split("=")[0] not in marks)
    return f"{parts.scheme}://{parts.netloc}{parts.path}" + (f"?{rest}" if rest else ""), marks, parts.fragment


def with_back(back) -> dict:
    return {} if back is None else {"back": back}


def ways(html: str) -> list[tuple[str, str]]:
    """The links inside the page's own part: (address, words)."""
    main = html.split("<main", 1)[1].split("</main>", 1)[0]
    return [(unescape(href), re.sub(r"\s+", " ", words).strip())
            for href, words in re.findall(r'<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', main, re.S)]


def leads(r, status: int, back, kind: str, entry_id) -> None:
    """A page that says why nothing was done: its one way on is the link, or Today as before."""
    assert r.status_code == status, (r.status_code, r.text[-600:])
    if back is None:
        assert ways(r.text) == [("/today", "Today")] and "/view" not in r.text
    else:
        assert ways(r.text) == [(f"{BACK}#{place(kind, entry_id)}", "Back")]


def no_more_writes(monkeypatch) -> None:
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)


either = pytest.mark.parametrize("back", [None, BACK], ids=["no back", "back"])


# ---------------------------------------------------------------- the seams

def test_the_kinds_a_page_acts_on_are_the_edited_ones_and_a_climb_when_folded(site):
    assert web.page_kinds() == (*web.EDIT_FIELDS, "climb") and "climb" not in web.EDIT_FIELDS


@pytest.mark.old_side
def test_with_the_switch_off_a_page_acts_on_the_edited_kinds_alone(client):
    assert web.page_kinds() == tuple(web.EDIT_FIELDS)
    assert web.landing(BACK, DAY, ("saved", "food_entry")) == f"{SITE}/day/{TODAY}?saved=food_entry"


def test_landing_builds_the_address_from_what_the_list_read(site):
    assert web.landing(None, DAY, ("saved", "food_entry")) == f"{SITE}/day/{TODAY}?saved=food_entry"
    assert web.landing(None, None, None) == f"{SITE}/today"
    assert web.landing("/view", None, None) == f"{SITE}/view"
    assert web.landing(BACK, None, ("saved", "unchanged")) == f"{SITE}{BACK}&saved=unchanged"
    assert web.landing("/view?over=1Y&next=//elsewhere.example&show=body&saved=x", DAY, ("deleted", "climb:4:1")) \
        == f"{SITE}{BACK}&deleted=climb:4:1"
    for bad in BAD:
        assert web.landing(bad, DAY, ("saved", "climb"), today=DAY) == f"{SITE}/day/{TODAY}?saved=climb", bad


@pytest.mark.parametrize("link, days", [
    # each: the days ago that the page shows, then those it does not
    ("/view", ([0], [1, 300])), ("/view?on=2026-12-10", ([7], [0, 6, 8])), ("/view?show=body", ([0, 83], [84])),
    ("/view?show=body&on=2026-12-01,2026-12-10", ([7, 16], [6, 17, 0])), ("/view?show=waist&over=4w", ([0, 27], [28])),
    ("/view?show=waist&over=16w", ([111], [112])), ("/view?show=waist&over=2026-12-01", ([16], [17])),
    ("/view?show=waist&over=all", ([0, 5000], [])), ("/view?show=goals", ([0, 5000], [])),
    ("/view?show=day,waist", ([0, 83], [84])), ("/view?show=food:2026-12-10", ([7], [0, 6])),
    ("/view?show=food:2026-12-10,sleep&over=1w", ([7, 0, 6], [8])), ("/view?show=body,-waist&over=1w", ([0], [7])),
    ("/view?q=food,by:day,from:2026-12-01,to:2026-12-10", ([7, 16], [6, 17])), ("/view?q=food,by:day", ([0, 83], [84])),
    ("/view?q=food,by:day,from:2026-12-01", ([0, 16], [17])),
])
def test_a_day_the_link_does_not_show_goes_to_that_day_s_own_page(site, link, days):
    shown, not_shown = days
    for ago in shown:
        on = DAY - timedelta(days=ago)
        assert web.landing(link, on, None, today=DAY) == SITE + link, ago
    for ago in not_shown:
        on = DAY - timedelta(days=ago)
        assert web.landing(link, on, None, today=DAY) == f"{SITE}/day/{on.isoformat()}", ago


# ---------------------------------------------------------------- edit

@either
@pytest.mark.parametrize("kind", KINDS)
def test_an_edit_lands_on_the_link_at_the_entry(site, kind, back):
    client, _, uid, _ = site
    entry_id = made(uid, kind)
    address, at = f"/entries/{kind}/{entry_id}/edit", place(kind, entry_id)
    page = client.get(address, params=with_back(back))
    sent = form_of(page.text, address)
    assert page.status_code == 200 and sent.get("back") == back
    out = [(f"{back}#{at}", "Back"), (f"{back}#{at}", "Cancel")] if back else [
        (f"/day/{TODAY}", "Today"), (f"/day/{TODAY}", "Cancel")]
    assert ways(page.text) == out
    home = (SITE + BACK, at) if back else (f"{SITE}/day/{TODAY}", "")
    where, marks, fragment = landed(post(client, address, **sent))  # nothing changed
    assert ((where, fragment), marks) == (home, {"saved": "unchanged"})
    name, value = FIELD[kind]
    where, marks, fragment = landed(post(client, address, **{**sent, name: value}))
    assert ((where, fragment), marks) == (home, {"saved": f"{kind}:{entry_id}:{now_at(uid, kind, entry_id)}"})


@either
def test_an_edit_the_service_finds_nothing_to_change_in(site, monkeypatch, back):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    monkeypatch.setattr(services, "edit_entry", lambda *args, **kwargs: {"error": "nothing_to_change", "message": "x"})
    where, marks, _ = landed(post(client, f"/entries/food_entry/{entry_id}/edit", kcal="501",
                                  revision=now_at(uid, "food_entry", entry_id), **with_back(back)))
    assert (where, marks) == (SITE + (BACK if back else f"/day/{TODAY}"), {"saved": "unchanged"})


@pytest.mark.parametrize("link, first, last", [
    ("/view?q=food,by:day&on=2026-12-01,2026-12-10", date(2026, 12, 1), date(2026, 12, 10)),
    ("/view?q=food,by:day&over=4w", DAY - timedelta(days=27), DAY),
    ("/view?q=food,by:day", DAY - timedelta(days=83), DAY),
    ("/view?q=food,by:day,from:2026-12-05&on=2026-12-01,2026-12-10", date(2026, 12, 5), date(2026, 12, 10)),
    ("/view?q=food,by:day,from:2026-12-02,to:2026-12-04&over=4w", date(2026, 12, 2), date(2026, 12, 4)),
], ids=["certain-days", "a-period", "the-page-s-own-period", "its-own-first-day", "its-own-days"])
def test_a_question_with_no_days_of_its_own_shows_the_page_s(site, link, first, last):
    link = web.kept_view(link, DAY)
    for on, shown in ((first, True), (last, True), (first - timedelta(days=1), False), (last + timedelta(days=1), False)):
        assert web.landing(link, on, None, today=DAY) == (SITE + link if shown else f"{SITE}/day/{on.isoformat()}"), on


@pytest.mark.parametrize("kind", KINDS)
def test_an_edit_to_a_day_the_link_does_not_show_goes_to_that_day(site, kind):
    client, _, uid, _ = site
    entry_id = made(uid, kind)
    address = f"/entries/{kind}/{entry_id}/edit"
    sent = form_of(client.get(address, params={"back": "/view?on=2026-12-17"}).text, address)
    where, marks, fragment = landed(post(client, address, **{**sent, "date": EARLIER}))
    assert (where, fragment) == (f"{SITE}/day/{EARLIER}", "") and marks["saved"].startswith(f"{kind}:{entry_id}")


@either
def test_an_edit_that_is_refused(site, monkeypatch, back):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    address = f"/entries/food_entry/{entry_id}/edit"
    sent = form_of(client.get(address, params=with_back(back)).text, address)
    wrong = post(client, address, **{**sent, "kcal": "a lot"})
    assert wrong.status_code == 400 and form_of(wrong.text, address).get("back") == back  # and the next save lands too
    r = post(client, address, **{**sent, "kcal": "510", "revision": "99"})
    leads(r, 409, back, "food_entry", entry_id)
    assert ("Go back to the page and open it again." if back else "Go back to the day and open it again.") in r.text
    leads(post(client, address, **{**{k: v for k, v in sent.items() if k != "revision"}, "kcal": "510"}), 409, back,
          "food_entry", entry_id)
    no_more_writes(monkeypatch)
    leads(post(client, address, **{**sent, "kcal": "510"}), 429, back, "food_entry", entry_id)


# ---------------------------------------------------------------- confirm an estimate

@either
def test_confirming_an_estimate(site, monkeypatch, back):
    client, _, uid, _ = site
    entry_id = estimate(uid)
    address, more = f"/entries/food_entry/{entry_id}/confirm", with_back(back)
    home = (SITE + BACK, place("food_entry", entry_id)) if back else (f"{SITE}/day/{TODAY}", "")
    leads(post(client, address, **more), 409, back, "food_entry", entry_id)  # no revision
    leads(post(client, address, revision="99", **more), 409, back, "food_entry", entry_id)
    revision = now_at(uid, "food_entry", entry_id)
    with monkeypatch.context() as m:
        no_more_writes(m)
        leads(post(client, address, revision=revision, **more), 429, back, "food_entry", entry_id)
    with monkeypatch.context() as m:
        m.setattr(services, "edit_entry", lambda *args, **kwargs: {"error": "something_else", "message": "x"})
        leads(post(client, address, revision=revision, **more), 400, back, "food_entry", entry_id)
    where, marks, at = landed(post(client, address, revision=revision, **more))
    assert ((where, at), marks) == (home, {"saved": "confirmed"})
    where, marks, at = landed(post(client, address, revision=revision, **more))  # nothing left to confirm
    assert ((where, at), marks) == (home, {"saved": "unchanged"})


# ---------------------------------------------------------------- delete, undo, restore

@either
@pytest.mark.parametrize("kind", (*KINDS, "climb"))
def test_a_delete_and_its_undo_land_on_the_link(site, kind, back):
    client, _, uid, _ = site
    entry_id = made(uid, kind)
    address, more = f"/entries/{kind}/{entry_id}/delete", with_back(back)
    page = client.get(address, params=more)
    sent = form_of(page.text, address)
    assert sent.get("back") == back
    before = "/settings/climbing" if kind == "climb" else f"/day/{TODAY}"
    assert ways(page.text) == [(f"{BACK}#{place(kind, entry_id)}" if back else before, "Keep it")]
    leads(post(client, address, **{**sent, "revision": "99"}), 409, back, kind, entry_id)
    leads(post(client, address, **more), 409, back, kind, entry_id)
    r = post(client, address, **sent)
    where, marks, at = landed(r)
    if kind == "climb" and not back:
        assert r.headers["location"] == "/settings/climbing?deleted=1"
        found = f"climb:{entry_id}:2"
    else:
        found = marks["deleted"]
        assert (where, at) == ((SITE + BACK, place(kind, entry_id)) if back else (f"{SITE}/day/{TODAY}", ""))
    strip = web.day_strip({"deleted": found})
    assert strip["undo"] == (kind, str(entry_id)) and strip["words"].endswith(" deleted.")
    undo = f"/entries/{kind}/{entry_id}/restore"
    r = post(client, undo, revision=strip["revision"], **more)
    if kind == "climb" and not back:
        assert r.headers["location"] == "/settings/climbing?restored=climb"
    else:
        where, marks, at = landed(r)
        assert (where, at) == ((SITE + BACK, place(kind, entry_id)) if back else (f"{SITE}/day/{TODAY}", ""))
        assert marks == {"restored": kind}
    assert "error" not in services.get_entry(uid, kind, entry_id)
    assert web.day_strip({"restored": kind})["words"].endswith(" restored.")


@either
@pytest.mark.parametrize("kind", (*KINDS, "climb"))
def test_an_undo_or_a_restore_that_is_refused(site, monkeypatch, kind, back):
    client, _, uid, _ = site
    entry_id = made(uid, kind)
    undo, more = f"/entries/{kind}/{entry_id}/restore", with_back(back)
    revision = now_at(uid, kind, entry_id)
    for words, sent in (("Already back", {}), ("Nothing to undo", {"undo_edit": "1"})):
        r = post(client, undo, revision=revision, **sent, **more)
        leads(r, 409, back, kind, entry_id)
        assert words in r.text
        assert (f"Go back to {'the page' if back else 'the day'} to see it.") in r.text
    leads(post(client, undo, revision="99", **more), 409, back, kind, entry_id)
    leads(post(client, undo, **more), 409, back, kind, entry_id)
    with monkeypatch.context() as m:
        m.setattr(services, "restore_entry", lambda *args, **kwargs: {"error": "day_taken", "message": "x"})
        r = post(client, undo, revision=revision, **more)
        leads(r, 409, back, kind, entry_id)
        assert "Nothing changed" in r.text
    no_more_writes(monkeypatch)
    leads(post(client, undo, revision=revision, **more), 429, back, kind, entry_id)
    leads(post(client, f"/entries/{kind}/{entry_id}/delete", revision=revision, **more), 429, back, kind, entry_id)


@either
def test_an_edit_s_undo_lands_on_the_link(site, back):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    address = f"/entries/food_entry/{entry_id}/edit"
    sent = form_of(client.get(address, params=with_back(back)).text, address)
    _, marks, _ = landed(post(client, address, **{**sent, "kcal": "510"}))
    strip = web.day_strip(marks)
    assert strip["fields"] == ("undo_edit",)
    where, marks, at = landed(post(client, f"/entries/food_entry/{entry_id}/restore", undo_edit="1",
                                   revision=strip["revision"], **with_back(back)))
    assert (where, at) == ((SITE + BACK, place("food_entry", entry_id)) if back else (f"{SITE}/day/{TODAY}", ""))
    assert marks == {"restored": f"food_entry:{entry_id}"}


def test_the_longest_link_opens_after_a_delete_with_its_mark_on(site):
    client, _, uid, _ = site
    entry_id, link = made(uid, "food_entry"), longest_link()
    r = post(client, f"/entries/food_entry/{entry_id}/delete", revision=now_at(uid, "food_entry", entry_id), back=link)
    where, marks, at = landed(r)
    assert (where, at) == (SITE + link, place("food_entry", entry_id)) and marks
    assert len(link) == pieces.LINK_MAX and client.get(r.headers["location"]).status_code == 200


# ---------------------------------------------------------------- a far-off weigh-in

def far_off(client, uid, back):
    """(the entry, the page that asks about its new weight)."""
    for ago in (3, 2, 1):
        ok(log_weight(uid, date=(DAY - timedelta(days=ago)).isoformat(), mode="reading"))
    entry_id = made(uid, "bodyweight")
    address = f"/entries/bodyweight/{entry_id}/edit"
    sent = form_of(client.get(address, params=with_back(back)).text, address)
    page = post(client, address, **{**sent, "kg": "120"})
    assert page.status_code == 200 and "Confirm this weigh-in" in page.text
    return entry_id, page


ASKS = "/settings/weigh-in-confirm"


@either
def test_a_far_off_weigh_in_said_yes_to(site, back):
    client, _, uid, _ = site
    entry_id, page = far_off(client, uid, back)
    sent = form_of(page.text, ASKS)
    assert sent.get("back") == back
    assert ways(page.text) == [(back, "Back") if back else ("/settings", "Back to Settings")]
    r = post(client, ASKS, **sent, action="confirm")
    if back:
        where, marks, at = landed(r)
        assert (where, at) == (SITE + BACK, place("bodyweight", entry_id))
        assert marks == {"saved": f"bodyweight:{entry_id}:{now_at(uid, 'bodyweight', entry_id)}"}
    else:
        assert r.headers["location"] == f"{ASKS}?saved=1"
    assert services.get_entry(uid, "bodyweight", entry_id)["entry"]["kg"] == 120


@either
def test_a_far_off_weigh_in_said_no_to(site, back):
    client, _, uid, _ = site
    entry_id, page = far_off(client, uid, back)
    r = post(client, ASKS, **form_of(page.text, ASKS), action="cancel")
    assert r.status_code == 303 and r.headers["location"] == (SITE + BACK if back else "/today")
    assert services.get_entry(uid, "bodyweight", entry_id)["entry"]["kg"] == 80


@either
def test_a_far_off_weigh_in_that_cannot_be_saved_still_has_the_way_back(site, monkeypatch, back):
    client, _, uid, _ = site
    _, page = far_off(client, uid, back)
    sent = form_of(page.text, ASKS)
    for sending in ({**sent, "proposal": "not-one"}, sent):
        r = post(client, ASKS, **sending, action="confirm")
        assert r.status_code == 400 and "<form" not in r.text.split("<main", 1)[1].split("</main>", 1)[0]
        if back:
            assert ways(r.text) == [(BACK, "Back"), (BACK, "Go back to the page")]
            assert "No weigh-in is waiting" not in r.text
        else:
            assert ways(r.text) == [("/settings", "Back to Settings")] and "No weigh-in is waiting" in r.text
        no_more_writes(monkeypatch)  # and the second time: too many writes


# ---------------------------------------------------------------- a back that cannot be read

@pytest.mark.parametrize("bad", BAD)
def test_a_back_that_cannot_be_read_is_as_none(site, bad):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    edit, delete = f"/entries/food_entry/{entry_id}/edit", f"/entries/food_entry/{entry_id}/delete"
    for address in (edit, delete):
        page = client.get(address, params={"back": bad})
        assert bare(page.text) == bare(client.get(address).text) and "back" not in form_of(page.text, address)
    sent = form_of(client.get(edit).text, edit)
    assert landed(post(client, edit, **sent, back=bad)) == (f"{SITE}/day/{TODAY}", {"saved": "unchanged"}, "")
    leads(post(client, edit, **{**sent, "kcal": "1", "revision": "99"}, back=bad), 409, None, "food_entry", entry_id)
    r = post(client, delete, revision=sent["revision"], back=bad)
    assert r.headers["location"] == f"{SITE}/day/{TODAY}?deleted=food_entry:{entry_id}:2"


def test_a_back_is_drawn_in_its_one_form_and_never_as_sent(site):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    address = f"/entries/food_entry/{entry_id}/edit"
    page = client.get(address, params={"back": "/view?over=1Y&next=//elsewhere.example&show=body&deleted=climb:1:1"})
    assert form_of(page.text, address)["back"] == BACK and "elsewhere" not in page.text and "climb:1:1" not in page.text


@pytest.mark.parametrize("path, words", [("/foods", "Saved food"), ("/routines", "Routine")])
def test_a_kind_no_page_acts_on_takes_no_back(site, path, words):
    client, _, uid, _ = site
    if path == "/foods":
        kind, entry_id = "saved_food", ok(services.save_food(uid, {
            "name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude"))["food"]["id"]
    else:
        kind, entry_id = "routine", ok(services.save_routine(uid, {
            "name": "Push", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8}]}, "claude"))["routine"]["id"]
    page = client.get(f"/entries/{kind}/{entry_id}/delete", params={"back": BACK})
    assert page.status_code == 200 and ways(page.text) == [(path, "Keep it")] and 'name="back"' not in page.text


# ---------------------------------------------------------------- the parts the page draws

def part(name: str, *args, **kwargs) -> str:
    module = web.templates.env.get_template("_parts.html").make_module({"form_key": lambda: "KEY"})
    return str(getattr(module, name)(*args, **kwargs))


OLD_STRIP = """<div class="ok undo">
  Food entry deleted.
  <form method="post" action="/entries/food_entry/4/restore" class="inline">
    <input type="hidden" name="csrf_token" value="T">
    <input type="hidden" name="undo_edit" value="1">
    <input type="hidden" name="revision" value="3">
    <button class="link">Undo</button>
    <input type="hidden" name="key" value="KEY">
  </form>
</div>"""
OLD_ACTIONS = """<span class="entry-actions">
  <form method="post" action="/entries/food_entry/4/confirm" class="inline">
    <input type="hidden" name="csrf_token" value="T">
    <input type="hidden" name="revision" value="3">
    <button class="link" title="Keep this number as yours">Confirm</button>
    <input type="hidden" name="key" value="KEY">
  </form>
  <a class="action" href="/entries/food_entry/4/edit">Edit</a>
  <form method="post" action="/entries/food_entry/4/delete" class="inline">
    <input type="hidden" name="csrf_token" value="T">
    <input type="hidden" name="revision" value="3">
    <button class="link">Delete</button>
    <input type="hidden" name="key" value="KEY">
  </form>
</span>"""
FIELD_BACK = '<input type="hidden" name="back" value="/view?show=body&amp;over=1y">'


def test_the_strip_and_the_actions_carry_back_only_when_it_is_given(site):
    strip = ("Food entry deleted.", "/entries/food_entry/4/restore", "T", ("undo_edit",), 3)
    actions = ("food_entry", 4, "T", True, 3)
    assert part("undo_strip", *strip) == OLD_STRIP and part("entry_actions", *actions) == OLD_ACTIONS
    assert part("undo_strip", *strip, back=BACK).replace(FIELD_BACK, "") == OLD_STRIP
    drawn = part("entry_actions", *actions, back=BACK)
    assert drawn.count(FIELD_BACK) == 2
    link = "/edit?back=/view%3Fshow%3Dbody%26over%3D1y"
    assert drawn.count(link) == 1 and drawn.replace(FIELD_BACK, "").replace(link, "/edit") == OLD_ACTIONS
    for form in re.findall(r"<form.*?</form>", drawn + part("undo_strip", *strip, back=BACK), re.S):
        fields = re.findall(r'<input type="hidden" name="(\w+)"', form)
        assert fields[-1] == "key" and fields.count("back") == 1


def test_the_edit_link_an_entry_draws_opens_with_its_back(site):
    client, _, uid, _ = site
    entry_id = made(uid, "food_entry")
    href = unescape(re.search(r'href="([^"]*)"', part("entry_actions", "food_entry", entry_id, "T", back=BACK)).group(1))
    assert form_of(client.get(href).text, f"/entries/food_entry/{entry_id}/edit")["back"] == BACK


# ---------------------------------------------------------------- off, and mixed

@pytest.mark.old_side
def test_with_the_switch_off_back_is_nothing(client):
    sign_in(client)
    uid = only_user().id
    entry_id = ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch"}))["ids"][0]
    on = services.get_entry(uid, "food_entry", entry_id)["entry"]["date"]
    edit, delete = f"/entries/food_entry/{entry_id}/edit", f"/entries/food_entry/{entry_id}/delete"
    for address in (edit, delete):
        assert bare(client.get(address, params={"back": BACK}).text) == bare(client.get(address).text)
    sent = form_of(client.get(edit).text, edit)
    r = post(client, edit, **{**sent, "kcal": "510"}, back=BACK)
    assert r.headers["location"] == f"{SITE}/day/{on}?saved=food_entry:{entry_id}"
    r = post(client, delete, back=BACK)
    assert r.headers["location"] == f"{SITE}/day/{on}?deleted=food_entry:{entry_id}"
    assert post(client, "/entries/climb/1/restore", back=BACK).status_code == 404
    assert web.day_strip({"deleted": "climb:1:1"}) is None and web.day_strip({"restored": "climb"}) is None


@pytest.mark.parametrize("mixed", ["five, no notes", "notes, no food"], indirect=True)
def test_on_a_mixed_surface_a_climb_goes_as_it_did(mixed):
    client, uid = mixed[0], _mixed_person(mixed)
    entry_id = climb(uid)
    address = f"/entries/climb/{entry_id}/delete"
    page = client.get(address, params={"back": BACK})
    assert bare(page.text) == bare(client.get(address).text)
    r = post(client, address, back=BACK, **form_of(page.text, address))
    assert r.headers["location"] == "/settings/climbing?deleted=1"
    assert post(client, f"/entries/climb/{entry_id}/restore", revision="2", back=BACK).status_code == 404
    assert web.day_strip({"deleted": f"climb:{entry_id}:2"}) is None and web.page_kinds() == tuple(web.EDIT_FIELDS)


def test_another_person_s_entry_is_not_found_with_a_back_too(site, make_user):
    client, *_ = site
    other = make_user(subject="user_02WEB", time_zone="UTC")
    entry_id = made(other.id, "climb")
    for address in (f"/entries/climb/{entry_id}/delete", f"/entries/climb/{entry_id}/restore"):
        for sent in ({"revision": "1"}, {}):
            r = post(client, address, back=BACK, **sent)
            assert r.status_code == 404 and "/view" not in r.text


def test_a_save_that_names_no_one_entry_is_marked_by_its_kind():
    """The weigh-in page can confirm an answer about several entries: it has no id, and the page after it still comes."""
    assert web.saved_mark("bodyweight", {"changed": [{"n": 1}]}) == ("saved", "bodyweight")
    assert web.saved_mark("bodyweight", {"changed": ["kg"], "id": 7, "after": {"revision": 3}}) == ("saved", "bodyweight:7:3")
