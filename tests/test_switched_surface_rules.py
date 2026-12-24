"""Stage 11, B7: what holds for the whole of the switched surface. Each check of a whole surface is built from the code's
own lists (the published functions, their schemas, the kinds, the route table, the stores), so a function, a kind or a
page added later is in it with no line written here. Synthetic data; no network."""

import inspect
import json
import re
from datetime import date, timedelta

import pytest
from sqlalchemy import Float, Integer, String, func, select

from app import calllog, db, fitness_store, guide as guides, mcp_server, services, weight_store, web, web_auth
from app.models import Bodyweight, CallLog, User
from app.services import body, common, consent, progress, usda, weight
from tests import text_rules as tr
from tests.conftest import claims, rpc, sign
from tests.test_pages_text import parse
from tests.test_inputs import COUNTED, CRASHES, LIBRARY_WORDS, _no_network, fields_of, put, rows_held
from tests.test_data import table
from tests.test_mcp import model_texts
from tests.test_pieces_areas import switched  # noqa: F401 - fixture: every store switched, built once a run
from tests.test_rebirth_memory import DAY, SHOULDER, call, choose, listed, ok, raw, save, site  # noqa: F401
from tests.test_web import post, seam, session_of, web_client  # noqa: F401 - fixtures

LIMIT = 4096  # what Claude Code shows of a description: past it the end is cut
KEY = "an-assistant-key-01"


@pytest.fixture(autouse=True)
def nothing_outside(monkeypatch):
    async def deleted(subject):
        return None

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(usda, "urlopen", _no_network)


def rows(function=None):
    with db.new_session() as s:
        query = select(CallLog).order_by(CallLog.id)
        return list(s.scalars(query if function is None else query.where(CallLog.function == function)))


def change(uid, **fields):
    with db.session_scope() as s:
        for name, value in fields.items():
            setattr(s.get(User, uid), name, value)


def weigh_east(uid, kg):
    """A weigh-in dated the day after today: logged 14 hours east, where that day has begun, before moving west."""
    ok(services.update_settings(uid, {"time_zone": "Pacific/Kiritimati"}, "web"))
    ok(services.log_bodyweight(uid, {"kg": kg}, "web"))
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))


# ---------------------------------------------------------------- 1 and 8: every description, its length and its words

def test_every_published_description_is_read_whole_and_holds_to_the_text_rules(site):
    client, token, _, _ = site
    tools = listed(client, token)
    assert set(tools) >= set(mcp_server.NEEDS) and "import_entries" in tools
    long = {name: len(tool["description"]) for name, tool in tools.items() if len(tool["description"]) > LIMIT}
    assert not long
    found = {name: said for name, tool in tools.items()
             if (said := tr.check(tool["description"], tr.CLAUDE) + tr.check_semicolons(tool["description"]))}
    assert not found


def test_every_other_word_the_assistant_reads_is_within_the_length_too(site):
    client, token, _, _ = site
    texts = model_texts(client, token)
    assert len(texts) > 200
    assert not {where: len(text) for where, text in texts.items()
                if len(text) > LIMIT and not where.startswith("spotter://")}  # a resource is a file, read whole


# ---------------------------------------------------------------- 2: one kind, one line on Delete my account

def test_a_kind_is_one_line_on_delete_my_account_whichever_store_holds_its_rows(site):
    """For every kind the stores name: rows of the old table and of the new one, under the one label."""
    client, _, uid, _ = site
    models = {t.__tablename__: t for t in (m.class_ for m in weight_store.Weight.registry.mappers)
              if hasattr(t, "__tablename__")}
    held = {}  # table -> rows, given to the page's own two readers
    pairs = {weight_store.TABLES[kind]: old for area in fitness_store.areas() for kind, old in area.old.items()}
    assert set(pairs) == set(weight_store.TABLES.values()) <= set(models)
    labels = web._delete_labels()
    for new, old in pairs.items():
        assert labels[new] == labels[old.__tablename__], new
        assert labels[new] not in held, "two kinds under one label"
        held[labels[new]] = (new, old.__tablename__)
    assert labels["weight_reading"] == "Weigh-ins" and not [w for w in labels.values() if w.startswith("New ")]
    page = client.get("/settings/delete").text
    said = re.findall(r'<li class="entry-line"><span>([^<]+)</span>', page)
    assert len(said) == len(set(said)) and set(label for _, label in web.DELETE_COUNTS) <= set(said)


def least(column, n):
    """A value the column's type takes, for a row nobody reads but to count it."""
    kind = column.type.python_type
    if kind is str:
        return f"x{n}"[:column.type.length or 9]
    return {int: n, float: 1.0, bool: False, date: DAY - timedelta(days=n % 1000), object: db.utcnow()}[kind]  # object: the app's own moment type


def test_every_kind_is_counted_over_both_its_stores(site):
    """A row straight into both tables of every kind the stores name, the triggers, rules and links set aside: only the
    count is asked about."""
    client, _, uid, _ = site
    pairs = [(weight_store.TABLES[kind], old.__tablename__) for area in fitness_store.areas()
             for kind, old in area.old.items()]
    tables = {t.name: t for t in COUNTED}
    with db.get_engine().connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.exec_driver_sql("PRAGMA ignore_check_constraints=ON")
        for name in c.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger'").scalars().all():
            c.exec_driver_sql(f'DROP TRIGGER "{name}"')
        for n, name in enumerate([name for pair in pairs for name in pair], start=900_000):
            c.execute(tables[name].insert().values({x.name: uid if x.name == "user_id" else least(x, n)
                                                    for x in tables[name].columns if not x.nullable}))
        c.commit()
        c.exec_driver_sql("PRAGMA ignore_check_constraints=OFF")
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
    said = dict(re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>([\d,]+)</strong></li>',
                           client.get("/settings/delete").text))
    kinds = [web._delete_labels()[old] for _, old in pairs]
    assert len(set(kinds)) == len(pairs) >= 9 and {kind: said.get(kind) for kind in kinds} == dict.fromkeys(kinds, "2")


def test_old_and_new_weigh_ins_are_counted_together(site):
    client, token, uid, _ = site
    with db.session_scope() as s:  # what the old table kept of the time before the move: its triggers set aside
        connection = s.connection()
        for name in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='bodyweight'").scalars().all():
            connection.exec_driver_sql(f"DROP TRIGGER {name}")
        s.add_all(Bodyweight(user_id=uid, date=DAY - timedelta(days=n), kg=80, logged_by="web", dedupe_key=f"old {n}")
                  for n in range(1, 4))
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    ok(call(client, token, "log", kind="measurement", details={"kind": "waist", "value": 84}))
    said = dict(re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>(\d+)</strong></li>',
                           client.get("/settings/delete").text))
    assert (said["Weigh-ins"], said["Measurements"]) == ("4", "1")
    assert not [label for label in said if label.startswith("New ")]


# ---------------------------------------------------------------- 3: the reason that holds now

def suspended_now(uid):
    change(uid, status="suspended", status_at=db.utcnow())


CHANGES = {  # what changes while the call runs -> (the change, what a read, a write and a delete are answered)
    "suspended": (suspended_now, ("account_suspended",) * 3),
    "the assistant yes taken back": (lambda uid: consent.take_back(uid, "assistant"), ("consent_required",) * 3),
    "the health yes taken back": (lambda uid: consent.take_back(uid, "health"), ("consent_required",) * 3),
    "suspended and the yes taken back": (
        lambda uid: (consent.take_back(uid, "assistant"), suspended_now(uid)), ("account_suspended",) * 3),
    "deleting": (lambda uid: change(uid, delete_started_at=db.utcnow()), ("consent_required",) * 3),
    "no more deletes": (lambda uid: services.set_claude_can(uid, "log"), (None, None, "not_allowed")),
    "deletes in the chat": (lambda uid: services.set_delete_in_chat(uid, "page"), (None, None, None)),
    "suspended and lifted": (lambda uid: (suspended_now(uid), change(uid, status="active", status_at=db.utcnow())),
                             (None, None, None)),
    "the note choices": (lambda uid: choose(uid, True, False), (None, "consent_required", "consent_required")),
}


@pytest.mark.parametrize("what", CHANGES)
@pytest.mark.parametrize("at", [0, 1, 2], ids=["read", "write", "delete"])
def test_a_setting_changed_during_a_call_is_answered_by_what_holds_now(site, monkeypatch, what, at):
    client, token, uid, _ = site
    ok(services.set_delete_in_chat(uid, "chat"))
    entry = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    gone = dict(kind="bodyweight", entry_id=entry["id"], revision=entry["revision"])
    code = call(client, token, "delete_entry", **gone)["confirm"]
    function, arguments = (("get_log", {}), ("log", dict(kind="bodyweight", details={"kg": 80.4, "mode": "reading"})),
                           ("delete_entry", {**gone, "confirm": code}))[at]
    make, answers = CHANGES[what]
    real = calllog.finish

    def changed(*args, **kwargs):  # the work is done and its answer built; it has not left
        make(uid)
        return real(*args, **kwargs)

    monkeypatch.setattr(calllog, "finish", changed)
    answer = json.loads(raw(client, token, function, **arguments))
    assert answer.get("error") == answers[at], answer
    if at and answers[at]:  # a write that stands is never answered as if it did not
        assert mcp_server.ALREADY_DONE in answer["message"]
        assert "retry" not in answer["fix"].replace("Nothing to retry.", "").casefold()
    elif answers[at]:
        assert mcp_server.ALREADY_DONE not in answer["message"]
    with db.new_session() as s:
        live = s.scalar(select(func.count()).select_from(weight_store.Weight).where(
            weight_store.Weight.user_id == uid, weight_store.Weight.deleted_at.is_(None)))
    assert live == (1, 2, 0)[at]


def test_a_note_never_leaves_once_sharing_went_off_and_the_reason_is_the_door_s(site, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    real = calllog.finish

    def off(*args, **kwargs):
        choose(uid, True, False)
        return real(*args, **kwargs)

    for function, arguments in (("get_data", {"area": "context"}), ("get_trends", {"context": True}),
                                ("log", {"kind": "context", "key": KEY,
                                         "details": {"text": SHOULDER, "kind": "constraint", "subject": "body"}})):
        choose(uid, True, True)
        monkeypatch.setattr(calllog, "finish", off)
        text = raw(client, token, function, **arguments)
        monkeypatch.setattr(calllog, "finish", real)
        assert json.loads(text)["error"] == "consent_required" and SHOULDER not in text, function


def test_which_functions_may_hold_a_note_is_read_off_the_code(site):
    client, token, _, _ = site
    holds = {name for name in listed(client, token) if mcp_server.may_hold_notes(name)}
    assert holds >= {"log", "edit_entry", "delete_entry", "restore_entry", "get_data", "get_progress", "get_trends",
                     "get_goals"}
    assert not holds & {"get_log", "whoami", "find_food", "set_goal", "import_entries"}
    # any function that takes context, by its published fields, is one of them
    takes = {name for name, tool in listed(client, token).items() if "context" in tool["inputSchema"]["properties"]}
    assert takes <= holds


def test_the_reason_at_the_start_of_a_call_is_the_door_s_too(site, monkeypatch):
    """The account closes between the gate and the first read of what lets the call through."""
    client, token, uid, _ = site
    real = weight.shared_authority

    def suspended_first(user_id):
        suspended_now(user_id)
        return real(user_id)

    monkeypatch.setattr(weight, "shared_authority", suspended_first)
    assert call(client, token, "get_log")["error"] == "account_suspended"


def test_the_database_lost_after_a_write_is_not_an_invitation_to_send_it_again(site, monkeypatch):
    client, token, uid, _ = site
    real, seen = weight.shared_authority, []

    def lost(user_id):
        seen.append(user_id)
        if len(seen) > 1:
            raise mcp_server.DATABASE_DOWN[0]("SELECT 1", {}, Exception("gone"))
        return real(user_id)

    monkeypatch.setattr(weight, "shared_authority", lost)
    out = call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"})
    assert out["error"] == "database_unavailable" and mcp_server.ALREADY_DONE in out["message"]
    assert "retry" not in out["fix"]


# ---------------------------------------------------------------- 4: sent twice is logged as a repeat

def test_a_call_and_a_form_sent_twice_are_logged_as_a_repeat_at_both_doors(site):
    client, token, _, _ = site
    sent = dict(kind="bodyweight", details={"kg": 80, "mode": "reading"}, key=KEY)
    first = raw(client, token, "log", **sent)
    assert raw(client, token, "log", **sent) == first
    assert [r.outcome for r in rows("log")] == ["written", "repeat"]
    ate = dict(kind="food", details={"entries": [{"description": "Dal", "kcal": 180}]}, key=KEY + "-food")
    assert raw(client, token, "log", **ate) == raw(client, token, "log", **ate)  # through items.write
    assert [r.outcome for r in rows("log")][2:] == ["written", "repeat"]
    for _ in range(2):
        r = post(client, f"/day/{DAY.isoformat()}/weigh-in", key="a-form-key-0001", kg="80.5")
        assert r.status_code == 303
    assert [r.outcome for r in rows("log_bodyweight")] == ["written", "repeat"]
    for _ in range(2):
        assert post(client, "/settings/claude-can", key="a-form-key-0002", claude_can="log").status_code == 303
    assert [r.outcome for r in rows("set_claude_can")] == ["written", "repeat"]


def test_a_question_asked_again_is_no_repeat_and_a_new_call_is_none_either(site):
    client, token, _, _ = site
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    odd = dict(kind="bodyweight", details={"kg": 95, "mode": "reading"}, key=KEY)
    asked = json.loads(raw(client, token, "log", **odd))
    assert asked["error"] == "ask_first" and json.loads(raw(client, token, "log", **odd)) == asked
    assert [r.outcome for r in rows("log")] == ["written", "refused", "refused"]
    assert type(weight.atomic(site[2], "log", None, {}, lambda: {"done": True})) is dict


# ---------------------------------------------------------------- 5: a weigh-in dated after today is today's

def test_series_takes_today_always():
    assert inspect.signature(body.series).parameters["today"].default is inspect.Parameter.empty


def test_a_weigh_in_dated_after_today_is_today_s_wherever_a_day_is_averaged(site):
    client, token, uid, _ = site
    for back, kg in ((9, 82), (8, 82), (1, 80.7), (0, 80)):
        ok(call(client, token, "log", kind="bodyweight", date=(DAY - timedelta(days=back)).isoformat(),
                details={"kg": kg, "mode": "reading"}))
    weigh_east(uid, 81)
    asked = services.get_trends(uid)["bodyweight"]
    drawn = progress.bodyweight_view(uid)["bodyweight"]
    with db.new_session() as s:
        points = [(w.date, w.kg) for w in body.weigh_ins(s, uid, DAY)]
    assert body.series(points, DAY)[-1] == (DAY, 80.5)  # 80 and 81, one day's mean
    assert asked["series"][-1]["smoothed"] == drawn["points"][-1]["smoothed"]
    assert drawn["points"][-1]["kg"] == 80.5 and len(drawn["points"]) == 4
    assert body._trend(points, DAY)["now_avg"] == 80.6  # the week's two days, 80.7 and 80.5


def test_the_days_table_gives_a_day_the_average_every_other_read_gives(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    weigh_east(uid, 82)
    for span in ({}, {"from_date": (DAY - timedelta(days=3)).isoformat(), "to_date": DAY.isoformat()}):
        got = ok(services.get_data(uid, {"area": "days", **span}))
        [today] = [r for r in table(got) if r["date"] == DAY.isoformat()]
        assert today["weight_kg"] == 81, (span, today)
    assert services.get_log(uid, one_today=True)["days"][0]["mean_kg"] == 81  # the page; asked over chat, each date is its own


def test_a_weigh_in_is_judged_against_the_average_the_person_is_shown(site):
    """80 today and 82 dated tomorrow are shown as 81: 78.5 is within 3% of 80 and further from 81."""
    client, token, uid, _ = site
    first = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    weigh_east(uid, 82)
    new = {"kind": "bodyweight", "details": {"kg": 78.5, "mode": "reading"}}
    assert call(client, token, "log", **new)["error"] == "ask_first"
    several = ok(call(client, token, "log", items=[new, {"kind": "measurement", "details": {"kind": "waist", "value": 84}}]))
    assert [bool(r.get("waiting")) for r in several["results"]] == [True, False]
    edited = call(client, token, "edit_entry", kind="bodyweight", entry_id=first["id"], revision=first["revision"], kg=78.5)
    assert edited["error"] == "ask_first"
    yes = {"action": "confirm", "proposal": several["proposal"]}
    ok(call(client, token, "log", kind="bodyweight", details=yes, key=KEY))  # what it rested on still stands at the yes


def the_one_dated_tomorrow(uid) -> dict:
    with db.new_session() as s:
        row = s.scalar(select(weight_store.Weight).where(weight_store.Weight.user_id == uid,
                                                         weight_store.Weight.date == DAY + timedelta(days=1)))
        return {"kind": "bodyweight", "entry_id": row.id, "revision": row.revision}


@pytest.mark.parametrize("changed", [False, True], ids=["as it stood", "changed"])
@pytest.mark.parametrize("several", [False, True], ids=["one", "several"])
def test_a_question_ends_when_the_weigh_in_dated_tomorrow_it_rested_on_changes(site, several, changed):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    weigh_east(uid, 82)
    new = {"kind": "bodyweight", "details": {"kg": 78, "mode": "reading"}}
    asked = call(client, token, "log", **({"items": [new, {"kind": "measurement", "details": {
        "kind": "waist", "value": 84}}]} if several else new))
    assert any(r.get("waiting") for r in asked["results"]) if several else asked["error"] == "ask_first"
    if changed:
        ok(call(client, token, "edit_entry", **the_one_dated_tomorrow(uid), kg=80.1))
    said = call(client, token, "log", kind="bodyweight", key=KEY, details={
        "action": "confirm", "proposal": asked["proposal"]})
    assert said.get("error") == ("proposal_expired" if changed else None), said


def test_an_edit_of_the_weigh_in_dated_tomorrow_is_judged_as_today_s(site):
    """The 7 days are today's, not tomorrow's: 6 days ago is still among them."""
    client, token, uid, _ = site
    for ago, kg in ((6, 76), (3, 78), (0, 78)):
        ok(services.log_bodyweight(uid, {"kg": kg, "date": (DAY - timedelta(days=ago)).isoformat(), "mode": "reading"},
                                   "web"))
    weigh_east(uid, 78)
    # The three days' average is 77.3, and 3% of it is 2.32: 79.7 asks. Without the day 6 ago it is 78 and does not.
    assert call(client, token, "edit_entry", **the_one_dated_tomorrow(uid), kg=79.7)["error"] == "ask_first"


def test_an_import_judges_a_weigh_in_against_that_average_too(site):
    """80 yesterday and 82 dated tomorrow, which counts as today's: 81. Without it, 78.5 is within 3% of 80."""
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", date=(DAY - timedelta(days=1)).isoformat(),
            details={"kg": 80, "mode": "reading"}))
    weigh_east(uid, 82)
    seen = ok(call(client, token, "import_entries", dry_run=True, weight_unit="kg", rows=[
        {"kind": "bodyweight", "date": DAY.isoformat(), "weight": 78.5}]))
    assert "81" in json.dumps(seen["weight_review"]), seen


def test_an_account_whose_only_entry_is_dated_tomorrow_has_a_first_day(site):
    _, _, uid, _ = site
    weigh_east(uid, 80)
    newest = table(ok(services.get_data(uid, {"area": "days"})))[0]
    assert (newest["date"], newest["weight_kg"]) == (DAY.isoformat(), 80)
    [days] = [a for a in ok(services.what_is_logged(uid))["areas"] if a["area"] == "days"]
    assert (days["entries"], days["first"], days["last"]) == (1, DAY.isoformat(), DAY.isoformat())


def test_a_new_weigh_in_replaces_the_one_of_its_own_day_and_not_one_dated_after(site):
    _, _, uid, _ = site
    weigh_east(uid, 80.5)
    ok(services.log_bodyweight(uid, {"kg": 80}, "web"))
    with db.new_session() as s:
        live = s.execute(select(weight_store.Weight.date, weight_store.Weight.kg).where(
            weight_store.Weight.user_id == uid, weight_store.Weight.deleted_at.is_(None))).all()
    assert sorted(map(tuple, live)) == [(DAY, 80), (DAY + timedelta(days=1), 80.5)]


def test_the_chart_labels_a_day_with_the_date_its_entry_has(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", date=(DAY - timedelta(days=1)).isoformat(),
            details={"kg": 80.4, "mode": "reading"}))
    weigh_east(uid, 81)
    chart = progress.bodyweight_view(uid)["bodyweight"]
    after = (DAY + timedelta(days=1)).isoformat()
    assert [p["date"] for p in chart["points"]] == [(DAY - timedelta(days=1)).isoformat(), after]
    assert chart["latest"] == {"date": after, "kg": 81}


# ---------------------------------------------------------------- 6: an edit in lb asks for the units as a log does

def test_an_edit_of_a_weigh_in_in_lb_carries_the_units_note_a_log_does(site):
    client, token, _, _ = site
    logged = ok(call(client, token, "log", kind="bodyweight", details={"lb": 176, "mode": "reading"}))
    assert logged["units_note"]
    edit = dict(kind="bodyweight", entry_id=logged["id"])
    edited = ok(call(client, token, "edit_entry", **edit, revision=1, lb=176.5))
    assert edited["units_note"] == logged["units_note"]
    same = ok(call(client, token, "edit_entry", **edit, revision=2, lb=176.5))
    assert same["changed"] == [] and same["units_note"] == logged["units_note"]
    assert not ok(call(client, token, "edit_entry", **edit, revision=2, kg=80)).get("units_note")
    asked = call(client, token, "edit_entry", **edit, revision=3, lb=220)
    assert asked["error"] == "ask_first" and not asked.get("units_note")
    ok(call(client, token, "update_settings", weight_unit="lb"))
    assert not ok(call(client, token, "edit_entry", **edit, revision=3, lb=177)).get("units_note")


# ---------------------------------------------------------------- 7: every card is named by its own heading

def form_pages(client, token) -> dict:
    """Every signed-in page the route table can open, by address, each {part} filled with something that is there."""
    entry = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))["id"]
    ok(call(client, token, "log", kind="lifts", parts=[{"movement": "Bench Press", "weight_kg": 60, "reps": 5}]))
    food = ok(call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120))["id"]
    fill = {"date": DAY.isoformat(), "kind": "bodyweight", "entry_id": entry, "food_id": food, "lift": "Bench Press"}
    out = {}
    for route in client.app.routes:
        if "GET" not in (getattr(route, "methods", None) or ()) or getattr(route.endpoint, "needs", None) is None:
            continue  # no signed-in page: only those carry what their gates ask
        r = client.get(re.sub(r"\{(\w+)\}", lambda m: str(fill[m.group(1)]), route.path))
        if r.status_code == 200 and "text/html" in r.headers["content-type"]:
            out[route.path] = r.text
    return out


def test_every_card_on_a_page_is_named_by_its_own_heading(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    pages = form_pages(client, token)
    assert {"/settings", "/goals", "/settings/context", "/day/{date}", "/entries/{kind}/{entry_id}/edit"} <= set(pages)
    unnamed = []
    for path, text in pages.items():
        for card in parse(text).find_all("section", "card"):
            heads = card.find_all("h2")
            label = card.attrs.get("aria-labelledby")
            if heads and (label is None or label not in [h.attrs.get("id") for h in heads]):
                unnamed.append((path, heads[0].text()))
    assert not unnamed


# ---------------------------------------------------------------- the token on every form page

def test_every_form_drawn_carries_the_session_s_token_and_every_post_needs_it(site):
    client, token, uid, _ = site
    held = session_of(client)["csrf"]
    pages, forms = form_pages(client, token), 0
    for path, text in pages.items():
        for form in re.findall(r"<form\b[^>]*method=\"post\".*?</form>", text, re.S):
            forms += 1
            assert re.findall(r'name="csrf_token" value="([^"]*)"', form) == [held], path
    assert len(pages) >= 10 and forms >= 25
    before = rows_held()
    posts = [re.sub(r"\{\w+\}", "1", r.path.replace("{date}", DAY.isoformat()).replace("{kind}", "bodyweight"))
             for r in client.app.routes if "POST" in (getattr(r, "methods", None) or ())]
    assert len(posts) >= 35
    for address in posts:
        for sent in ({}, {"csrf_token": ""}, {"csrf_token": "x" * 43}, {"csrf_token": held + "x"}):
            r = client.post(address, data=sent)
            assert r.status_code == 403 and "nothing was changed" in r.text, (address, sent)
    assert rows_held() == before and session_of(client)[web.USER] == uid


def test_a_route_open_to_fewer_people_is_the_only_one_with_a_lighter_gate(site):
    """A web write asks nothing of the account inside the write but what its route asked (weight.atomic, asked), so
    every post that keeps health data asks for an active account, no delete under way and the two yeses."""
    client = site[0]
    light = {"/settings/stop-assistant", "/settings/stop-health", "/settings/export", "/settings/delete",
             "/consent"}  # the page that gives the yeses
    full = common.Needs(True, True, consent.BOXES[:2])
    seen = {r.path: r.endpoint.needs for r in client.app.routes
            if "POST" in (getattr(r, "methods", None) or ()) and getattr(r.endpoint, "needs", None) is not None}
    assert light < set(seen) and len(seen) >= 30
    assert {path for path, needs in seen.items() if needs != full} == light


# ---------------------------------------------------------------- hostile values through every function

TEXTS = ("a\u0000b", "'; DROP TABLE user;--", "<script>alert(1)</script>", "\u202e\u200b", "x" * 20_000)
NUMBERS = ("nan", "1e999", -1, 10 ** 30, 1e308, True)
WRONG = (None, [[1]], {"a": {"b": 1}})
SENT = {"string": (*TEXTS, 12, [], *WRONG), "number": (*NUMBERS, "x", *WRONG), "integer": (*NUMBERS, 2.5, *WRONG),
        "boolean": ("perhaps", 2, *WRONG), "array": ("x", 1, {}, [None], [[[]]], [1] * 300),
        "object": ("x", 1, [], {"zz": 1}, {"kind": {"kind": {}}})}


def base_calls(uid, client, token) -> dict:
    """A call that works, for the functions that need more than their required fields, so a hostile value in one field is
    met by the check of that field. A function with none here is swept from an empty call."""
    entry = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    ok(call(client, token, "save_routine", name="Push day", lifts=[{"exercise": "Bench Press", "sets": 3, "reps": 8}]))
    later = (DAY + timedelta(days=90)).isoformat()
    held = {"kind": "bodyweight", "entry_id": entry["id"], "revision": entry["revision"]}
    return {
        "log": {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight_kg": 60, "reps": 5}]},
        "guide": {"topic": "food"}, "find_food": {"query": "roti"}, "edit_entry": {**held, "kg": 80.2},
        "delete_entry": held, "restore_entry": held,
        "set_goal": {"kind": "bodyweight", "target_value": 75, "start_value": 80, "target_date": later},
        "save_food": {"name": "Idli", "serving_label": "1 idli", "kcal_per_serving": 40},
        "import_entries": {"rows": [{"kind": "bodyweight", "date": DAY.isoformat(), "weight": 80}], "weight_unit": "kg"},
        "send_feedback": {"text": "It is slow."}, "get_data": {"area": "bodyweight"},
        "save_routine": {"name": "Leg day", "lifts": [{"exercise": "Back Squat", "sets": 3, "reps": 8}]},
        "save_program": {"name": "PPL", "blocks": [{"weeks": 8, "days": [{"weekday": "monday",
                                                                           "routine": "Push day"}]}]},
    }


def kind_of(spec) -> str:
    kinds = {spec.get("type"), *(one.get("type") for one in spec.get("anyOf", []))} - {None, "null"}
    return next((k for k in ("array", "object", "string", "number", "integer", "boolean") if k in kinds), "string")


def values_held() -> dict:
    """{table: every value of its rows} but the call log and the key claims: a row changed in its place shows too."""
    with db.new_session() as s:
        return {t.name: hash(tuple(sorted(map(repr, s.execute(select(t)).all())))) for t in COUNTED}


def test_hostile_values_through_every_function_get_a_typed_answer_and_write_nothing_refused(site, monkeypatch):
    """Every field of every published function, nested ones too, and every detail of every kind log takes: each hostile
    value is answered by Spotter itself (a refusal with a code and a fix, or an answer of the function's own shape), a
    refusal writes nothing, and nothing taken stops a read afterwards."""
    client, token, uid, clock = site
    for limit in ("WRITE_LIMIT", "READS_LIMIT", "READ_LIMIT"):
        monkeypatch.setattr(common, limit, 10 ** 6)
    calls = base_calls(uid, client, token)
    tools = {t["name"]: t["inputSchema"] for t in rpc(client, "tools/list", {}, token=token).json()["result"]["tools"]}
    sweep = [(name, calls.get(name, {}), path, value) for name, schema in tools.items()
             for path, spec in fields_of(schema) for value in SENT[kind_of(spec)]]
    for kind in (*guides.KINDS, "context"):
        details = call(client, token, "guide", topic=kind).get("details") or {}
        sweep += [("log", {"kind": kind}, ("details", name), value) for name, spec in details.get("properties", {}).items()
                  for value in SENT[kind_of(spec)]]
    sweep += [(name, calls.get(name, {}), ("zz_unknown",), 1) for name in tools]
    assert {name for name, *_ in sweep} == set(tools) and len(sweep) > 1500
    found, before = [], values_held()
    for at, (name, base, path, value) in enumerate(sweep):
        if path[0] == "details" and "details" not in base:
            base = {**base, "details": {}}
        arguments = put(base, path, value, {})
        r = rpc(client, "tools/call", {"name": name, "arguments": arguments}, token=token)
        where = f"{name} {'.'.join(map(str, path))}={json.dumps(value)[:50]}"
        if r.status_code != 200 or "result" not in r.json():
            found.append(f"{where}: {r.status_code} {r.text[:120]}")
            continue
        result = r.json()["result"]
        text, out = result["content"][0]["text"], result.get("structuredContent") or {}
        if any(w in text for w in LIBRARY_WORDS) or out.get("error") in CRASHES:
            found.append(f"{where}: {text[:160]}")
        elif result.get("isError") and not (out.get("error") and out.get("fix")):
            found.append(f"{where}: no code or fix: {text[:160]}")
        elif result.get("isError"):
            if (now := values_held()) != before:
                found.append(f"{where}: refused and wrote to {[name for name in now if now[name] != before[name]]}")
                before = now
        else:
            before = values_held()  # taken: a text as it stands, or a value the answer says it left out or failed
        if at % 200 == 0:
            with db.session_scope() as s:
                s.execute(CallLog.__table__.delete())
    assert not found, f"{len(found)}\n" + "\n".join(found[:40])
    with db.new_session() as s:  # and nothing kept is out of all measure, or holds the character no text may
        for table in COUNTED:
            for column in table.columns:
                if isinstance(column.type, (Integer, Float)):
                    assert (s.scalar(select(func.max(func.abs(column)))) or 0) < 10 ** 9, column
                elif isinstance(column.type, String):
                    assert not s.scalar(select(func.count()).where(func.instr(column, "\x00") > 0)), column
    for name in ("whoami", "get_log", "get_trends", "get_goals", "get_progress", "get_routines", "what_is_logged"):
        ok(call(client, token, name))
    assert client.get("/today").status_code in (200, 303) and client.get("/progress").status_code == 200


# ---------------------------------------------------------------- another person's food id

def test_another_person_s_food_id_through_find_food_is_no_food_of_theirs(site, make_user):
    client, token, uid, _ = site
    other = make_user(time_zone="UTC")
    theirs = ok(services.save_food(other.id, {"name": "Paneer bowl", "serving_label": "1 bowl",
                                              "kcal_per_serving": 450}, "web"))["id"]
    ok(services.log_food(other.id, {"entries": [{"saved_food_id": theirs, "servings": 1, "meal": "lunch"}]}, "web"))
    unknown = call(client, token, "find_food", query="Paneer bowl", repeat=True, food_id=theirs + 1000, servings=1)
    asked = call(client, token, "find_food", query="Paneer bowl", repeat=True, food_id=theirs, servings=1)
    said = lambda out, ident: json.dumps(out).replace(str(ident), "N")  # noqa: E731
    assert said(asked, theirs) == said(unknown, theirs + 1000)  # the same answer as an id nobody has
    assert "450" not in json.dumps(asked) and "1 bowl" not in json.dumps(asked)
    own = sign(claims(sub=other.subject), seed=False)
    assert "450" in json.dumps(call(client, own, "find_food", query="Paneer bowl", repeat=True, food_id=theirs,
                                    servings=1))
