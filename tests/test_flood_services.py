"""Security part 2, package B: calls and floods in the services (docs/contracts/security-part-2.md, D5, D7, D8, D9,
D11 and the erase half of D12). The erase resets nothing; a yes given again before the erase; each get_data list read
once and the schema refusal's bound; USDA's checks first, its two budgets and its byte cap; the export written as it
is read, its file gone after every ending; the erase posts with box 2 not given counted. No outside request: the
provider's delete, the code exchange and USDA are replaced here. A test that held before these rules says it is a
guard."""

import asyncio
import inspect
import io
import itertools
import json
import logging
import os
import stat
import threading
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from app import calllog, db, main, mcp_server, rules, services, web, web_auth
from app.models import CallLog, Exercise, Feedback, WriteKey
from tests.live import Bodyweight, FoodEntry, LiftSession, LiftSet, SavedFood, brought_in
from app.services import account as account_checks, common, consent, data, export, feedback, fields, imports, usda

from .conftest import claims, sign
from .test_consent_web import count, events, form_key, given, send_boxes, stock_everything, web_client  # noqa: F401
from .test_import import ago, weigh
from .test_mcp import call
from .test_usda import as_a_call, banana, fake, keyed  # noqa: F401
from .test_web import client, only_user, post, seam, sign_in  # noqa: F401

WEB_SUBJECT = "user_01WEB"  # the subject the web seam signs in


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    """No request leaves the test: the provider's delete, the code exchange (the web seam replaces it again) and
    USDA's urlopen (a test's fake replaces it again)."""
    async def deleted(subject):
        return None

    async def no_exchange(*args, **kwargs):
        raise AssertionError("an exchange reached the provider")

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "exchange", no_exchange)
    monkeypatch.setattr(usda, "urlopen", no_usda)


@pytest.fixture(autouse=True)
def own_export_folder(monkeypatch, tmp_path):
    """Each test's export folder is its own (raising=False: on main there is none)."""
    monkeypatch.setattr(web, "EXPORT_DIR", tmp_path / "exports", raising=False)


@pytest.fixture
def admitted():
    """The app's Admission in the context, as a route or an MCP call holds it: a fresh one, given back after."""
    admission = common.Admission(10, 1.0)
    held = common.ADMISSION.set(admission)
    yield admission
    common.ADMISSION.reset(held)


@contextmanager
def as_call(user_id: int):
    """The call running for this account, as the MCP door sets it (common.CALL)."""
    held = common.CALL.set(common.Call("log", "claude", user_id, None))
    try:
        yield
    finally:
        common.CALL.reset(held)


def rows_of(function: str) -> list:
    with db.session_scope() as s:
        return list(s.execute(select(CallLog.outcome, CallLog.error_code).where(CallLog.function == function)
                              .order_by(CallLog.id)).all())


def weigh_in(client, token, kg: float = 80.5):
    return call(client, token, "log", {"kind": "bodyweight", "details": {"kg": kg}})


def a_note(user_id: int) -> None:
    with db.session_scope() as s:
        s.add(Feedback(user_id=user_id, text="a note", topic="other", created_at=db.utcnow(), dedupe_key="k" * 16))


# ---------------------------------------------------------------- D5: the erase resets nothing

def imp(user, *rows) -> dict:
    """An import of these weigh-ins, in kg: shown, then written."""
    return brought_in(user.id, {"rows": list(rows), "weight_unit": "kg"})


def test_imported_rows_an_erase_removed_still_count_against_the_import_cap(make_user, admitted, monkeypatch):
    user = make_user(time_zone="UTC")
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    assert "error" not in imp(user, weigh(ago(1), 80), weigh(ago(2), 81))
    assert web.stop_health(user.id)["purged"] is True
    consent.agree(user.id, ["health"])
    r = imp(user, weigh(ago(3), 82))
    # Past the cap a yes is accepted and written later (docs/rebirth.md, import_entries): nothing is written now.
    assert (r["accepted"], r["imported_last_24h"], r["within_import_limit"]) == (True, 2, False)
    assert count(Bodyweight) == 0


def test_notes_an_erase_removed_still_count_against_the_feedback_cap(make_user, admitted, monkeypatch):
    user = make_user()
    monkeypatch.setattr(feedback, "NOTES_PER_DAY", 2)
    for n in range(2):
        assert "error" not in services.send_feedback(user.id, {"text": f"note {n}", "topic": "other"})
    assert web.stop_health(user.id)["purged"] is True
    consent.agree(user.id, ["health"])
    r = services.send_feedback(user.id, {"text": "one more", "topic": "other"})
    assert r["error"] == "too_much_feedback" and r["message"].startswith("2 notes were sent in the last 24 hours")


def test_only_times_inside_the_caps_windows_are_carried(make_user, admitted):
    user = make_user(time_zone="UTC")
    assert "error" not in imp(user, weigh(ago(3), 80), weigh(ago(4), 81))
    a_note(user.id)
    old = db.utcnow() - timedelta(hours=25)
    with db.session_scope() as s:
        s.execute(update(Bodyweight).values(created_at=old))
        s.execute(update(Feedback).values(created_at=old))
    a_note_now = db.utcnow()
    with db.session_scope() as s:
        s.add(Feedback(user_id=user.id, text="new", topic="other", created_at=a_note_now, dedupe_key="n" * 16))
    account_checks.purge(user.id)
    assert ("import", user.id) not in admitted._carried  # 25 hours old: outside the import cap's 24
    assert admitted._carried[("feedback", user.id)] == [a_note_now]


def test_a_carried_time_leaves_once_older_than_the_window():
    admission = common.Admission(10, 1.0)
    now = db.utcnow()
    admission.carry("feedback", 7, [now - timedelta(hours=25), now - timedelta(hours=1)])
    assert admission.carried("feedback", 7, now - timedelta(hours=24)) == [now - timedelta(hours=1)]
    assert admission._carried == {("feedback", 7): [now - timedelta(hours=1)]}  # the older one dropped
    assert admission.carried("feedback", 7, now) == [] and admission._carried == {}


def test_carrying_drops_the_times_already_older_than_their_window():
    """D5: carry() drops the carried times older than the window too, so erases that are never followed by a read of
    the caps do not grow the list."""
    admission = common.Admission(10, 1.0)
    now = db.utcnow()
    admission.carry("feedback", 7, [now - timedelta(hours=25)], since=now - timedelta(hours=48))
    admission.carry("feedback", 7, [now - timedelta(hours=1)], since=now - timedelta(hours=24))
    assert admission._carried == {("feedback", 7): [now - timedelta(hours=1)]}


def test_an_erase_drops_the_carried_times_its_window_has_left(make_user, admitted):
    """D5: an erase carries its times with each cap's window, so a carried time older than the window goes then."""
    user = make_user(time_zone="UTC")
    old = db.utcnow() - timedelta(hours=30)
    admitted.carry("feedback", user.id, [old])
    a_note(user.id)
    account_checks.purge(user.id)
    kept = admitted._carried[("feedback", user.id)]
    assert old not in kept and len(kept) == 1


def test_with_no_admission_an_erase_carries_nothing(make_user, monkeypatch):
    """Guard: a direct service call has no Admission (D1), so the caps count only the rows there, as before."""
    user = make_user(time_zone="UTC")
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    assert "error" not in imp(user, weigh(ago(1), 80), weigh(ago(2), 81))
    web.stop_health(user.id)
    consent.agree(user.id, ["health"])
    r = imp(user, weigh(ago(3), 82))
    assert "error" not in r and not r.get("accepted") and count(Bodyweight) == 1


def test_the_carried_times_are_in_memory_when_the_erase_commits(make_user, admitted, monkeypatch):
    user = make_user()
    a_note(user.id)
    seen, real = [], Session.commit

    def commit(self):
        seen.append(len(admitted._carried.get(("feedback", user.id), [])))
        return real(self)

    monkeypatch.setattr(Session, "commit", commit)
    assert account_checks.purge(user.id)["purged"] is True
    assert seen[-1] == 1  # carried before the erase's own commit ran


def test_the_carried_times_are_dropped_when_the_erase_fails(make_user, admitted, monkeypatch):
    user = make_user()
    a_note(user.id)

    real = Session.commit

    def commit(self):
        raise RuntimeError("the commit failed")

    monkeypatch.setattr(Session, "commit", commit)
    with pytest.raises(RuntimeError):
        account_checks.purge(user.id)
    monkeypatch.setattr(Session, "commit", real)
    assert admitted._carried == {} and count(Feedback) == 1


def test_find_food_past_its_limit_after_an_erase_is_still_refused(client, monkeypatch):
    """Red on main, where the database rows the erase unlinks were the count; it holds on the windows in memory
    of package A (D3), and stays so with the erase of D5."""
    sign_in(client)
    token = sign(claims(sub=WEB_SUBJECT))
    monkeypatch.setattr(common, "READ_LIMIT", 3)
    for _ in range(3):
        assert call(client, token, "find_food", {"query": "dal"})["isError"] is False
    assert post(client, "/settings/stop-health").status_code == 303
    assert send_boxes(client, ["terms", "health"]).status_code == 303
    result = call(client, token, "find_food", {"query": "dal"})
    assert result["isError"] is True and result["structuredContent"]["error"] == "too_many_reads"


def test_writes_past_the_limit_after_an_erase_are_still_refused(client, monkeypatch):
    """Red on main, where the database rows the erase unlinks were the count; it holds on the windows in memory
    of package A (D3), and stays so with the erase of D5."""
    sign_in(client)
    token = sign(claims(sub=WEB_SUBJECT))
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    for kg in (80, 81):
        assert weigh_in(client, token, kg)["isError"] is False
    assert post(client, "/settings/stop-health").status_code == 303 and count(Bodyweight) == 0
    assert send_boxes(client, ["terms", "health"]).status_code == 303
    result = weigh_in(client, token, 82)
    assert result["structuredContent"]["error"] == "too_many_writes" and count(Bodyweight) == 0


# ---------------------------------------------------------------- D7: a yes that came back

def given_again_at_the_erase(monkeypatch) -> None:
    """Another tab gives box 2 again between the take-back and the erase."""
    real = account_checks.purge

    def racing(user_id):
        consent.agree(user_id, ["health"])
        return real(user_id)

    monkeypatch.setattr(account_checks, "purge", racing)


def test_a_yes_given_again_before_the_erase_keeps_the_health_log(client, monkeypatch):
    sign_in(client)
    user = only_user()
    stock_everything(user.id)
    held = (count(Bodyweight), count(SavedFood), count(FoodEntry))
    given_again_at_the_erase(monkeypatch)
    key = form_key(client.get("/settings/stop-health").text, "/settings/stop-health")
    r = post(client, "/settings/stop-health", key=key)
    assert r.status_code == 409 and "location" not in r.headers
    assert f'<p class="error" id="choices-error">{web.NOT_ERASED}</p>' in r.text  # on Settings, its existing words
    assert (count(Bodyweight), count(SavedFood), count(FoodEntry)) == held
    assert given(user.id)["health"] is not None
    assert [e for e in events() if e[0] == "health"][-2:] == [("health", "take_back"), ("health", "yes")]


def test_the_skipped_erase_is_logged_as_refused_and_its_form_key_is_freed(client, monkeypatch):
    sign_in(client)
    given_again_at_the_erase(monkeypatch)
    r = post(client, "/settings/stop-health", key="e" * 32)
    assert r.status_code == 409
    assert count(WriteKey) == 0  # the form key freed: the same form sent again erases
    assert rows_of("stop_health")[-1] == ("refused", "given_again")


def test_purge_after_a_take_back_skips_only_when_box_2_is_given(make_user):
    user = make_user()
    services.log_bodyweight(user.id, {"kg": 80}, "claude")
    held = account_checks.AFTER_TAKE_BACK.set(True)
    try:
        assert account_checks.purge(user.id) == account_checks.GIVEN_AGAIN and count(Bodyweight) == 1
        consent.take_back(user.id, "health")
        assert account_checks.purge(user.id)["purged"] is True and count(Bodyweight) == 0
    finally:
        account_checks.AFTER_TAKE_BACK.reset(held)


def test_purge_with_no_take_back_before_it_erases_as_before(make_user):
    """Guard: the flag is only set by the erase page; purge alone erases whatever the boxes say."""
    user = make_user()
    services.log_bodyweight(user.id, {"kg": 80}, "claude")
    assert account_checks.purge(user.id)["purged"] is True and count(Bodyweight) == 0


# ---------------------------------------------------------------- D12: the erase posts

def test_erase_posts_with_box_2_not_given_are_counted_and_refused_past_the_limit(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    assert post(client, "/settings/stop-health").status_code == 303  # box 2 given: the erase, never counted
    for _ in range(2):
        assert post(client, "/settings/stop-health").status_code == 303  # nothing to erase: counted
    looked = []
    monkeypatch.setattr(web, "holds_health_data", lambda user_id: looked.append(user_id) or False)
    before = events()
    r = post(client, "/settings/stop-health")
    assert r.status_code == 429 and "Too many changes" in r.text
    assert looked == [] and events() == before  # past the limit nothing is read or written


def test_with_box_2_given_the_erase_is_never_counted(client, monkeypatch):
    """Guard: an erase with box 2 given was never refused by a limit, and stays so."""
    sign_in(client)
    user = only_user()
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    for _ in range(3):
        stock_everything(user.id)
        assert post(client, "/settings/stop-health").status_code == 303 and count(Bodyweight) == 0
        consent.agree(user.id, ["health"])


# ---------------------------------------------------------------- D8: each list read once, and bounded

def area_with_groups():
    return next(a for a in fields.AREAS.values() if a.groups)


def test_a_flood_of_bad_field_names_gives_a_bounded_answer(make_user):
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "fields": [f"q{i}" for i in range(20000)]})
    assert r["error"] == "invalid_field" and len(r["errors"]) == len(fields.AREAS["food"].fields)
    assert len(json.dumps(r)) < 50_000


def test_an_exact_repeated_field_gives_one_column(make_user):
    user = make_user(time_zone="UTC")
    services.log_bodyweight(user.id, {"kg": 80}, "web")
    r = services.get_data(user.id, {"area": "weigh_ins", "fields": ["weight_kg", "weight_kg", "weight_kg"]})
    assert "error" not in r and len([c for c in r["columns"] if c.startswith("weight")]) == 1, r


def test_a_repeated_problem_is_reported_once(make_user):
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "group_by": ["nope", "nope"]})
    assert r["error"] == "invalid_field" and len(r["errors"]) == 1, r


def test_a_filter_s_names_are_read_once_and_bounded_by_what_it_can_name(make_user):
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "filters": {"meal": ["nope", "nope", "nope"]}})
    assert len(r["errors"]) == 1, r
    r = services.get_data(user.id, {"area": "food", "filters": {"meal": [f"nope{i}" for i in range(50)]}})
    assert len(r["errors"]) == len(rules.MEALS), r


def test_a_filter_s_match_looks_each_name_up_once():
    looked = []

    def one(name):
        looked.append(name)
        return name, None

    found, err = fields._each("filters.meal", one, 4)(["lunch"] * 1000 + ["dinner", "lunch"])
    assert err is None and found == frozenset({"lunch", "dinner"})
    assert looked == ["lunch", "dinner"]


def test_unknown_filter_names_stop_once_they_reach_the_area_s_filters(make_user):
    user = make_user(time_zone="UTC")
    taken = [f for f in fields.AREAS["food"].fields if f.filter]
    r = services.get_data(user.id, {"area": "food", "filters": {f"nope{i}": "x" for i in range(200)}})
    assert sum("is not a filter" in e["message"] for e in r["errors"]) == len(taken), r


def test_unknown_total_names_stop_once_they_reach_the_area_s_fields(make_user):
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"],
                                    "totals": {f"nope{i}": ["sum"] for i in range(200)}})
    assert sum("nope" in e["message"] for e in r["errors"]) == len(fields.AREAS["food"].fields), r


def test_a_total_s_list_is_read_once_and_bounded_by_the_totals(make_user):
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"],
                                    "totals": {"kcal": [f"nope{i}" for i in range(50)]}})
    assert len(r["errors"]) == len(fields.TOTALS), r
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum", "sum"]}})
    assert "error" not in r and len([c for c in r["columns"] if c.endswith("_sum")]) == 1, r


def test_group_by_stops_at_its_first_repeat_with_its_refusal():
    area = area_with_groups()
    first = area.groups[0]
    errors = []
    data._groups(area, {"group_by": [first, first, "nope1", "nope2"]}, errors)
    words = [e["message"] for e in errors]
    assert f"group_by names {first} twice." in words
    assert not any("is not a group" in w for w in words)  # nothing read past the repeat


def test_group_by_stops_at_the_first_repeat_of_a_name_it_does_not_take():
    """D8: group_by stops at its first repeat of any kind, a repeated bad name included."""
    area = area_with_groups()
    taken = [*area.groups, *(f.name for f in area.fields if f.group)]
    assert len(taken) > 3  # so the bound on bad names cannot be what stops it
    errors = []
    data._groups(area, {"group_by": ["nope1", "nope1", "nope2"]}, errors)
    words = [e["message"] for e in errors]
    assert any("'nope1' is not a group" in w for w in words)
    assert not any("nope2" in w for w in words)  # nothing read past the repeat


def test_a_total_s_list_with_an_item_of_the_wrong_type_gets_the_shape_refusal(make_user):
    """D8: a list in totals holding an item that is not text is refused as the wrong shape, once for that field, with
    the existing words; never one refusal an item."""
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum", 5, 6, {"a": 1}]}})
    words = [e["message"] for e in r.get("errors") or [r]]
    assert words == ['totals.kcal takes a list of totals, not ["sum", 5, 6, {"a": 1}].'], r


def test_a_filter_s_list_with_an_item_of_the_wrong_type_gets_the_shape_refusal(make_user):
    """Guard: a name filter's list holding an item that is not text is refused as the wrong shape, as before."""
    user = make_user(time_zone="UTC")
    r = services.get_data(user.id, {"area": "food", "filters": {"meal": ["lunch", 5]}})
    assert r["message"] == 'filters.meal takes a name or a list of names, not ["lunch", 5].', r


class Counted(str):
    """A name that counts how often it is hashed: a repeat check that builds the whole list first hashes every one."""
    hashed: list = []

    def __hash__(self):
        Counted.hashed.append(1)
        return str.__hash__(self)


def test_a_filter_s_repeats_are_dropped_as_each_name_is_reached():
    """D8: the repeat check reads a name only when the loop reaches it, so a check that stops at its bound has read
    nothing past it."""
    Counted.hashed = []
    names = [Counted(f"nope{i}") for i in range(1000)]
    def one(name):
        return None, {"error": "invalid_field", "message": "a bad name.", "fix": "Send another."}

    found, err = fields._each("filters.meal", one, 4)(names)
    assert found is None and len(err["errors"]) == 4
    assert len(Counted.hashed) < 20  # a look and a mark for each of the 4 reached, never the 1,000


def test_group_by_stops_once_its_bad_names_reach_the_names_it_takes():
    area = area_with_groups()
    taken = [*area.groups, *(f.name for f in area.fields if f.group)]
    errors = []
    data._groups(area, {"group_by": [f"nope{i}" for i in range(200)]}, errors)
    assert sum("is not a group" in e["message"] for e in errors) == len(taken)


def test_the_list_checks_turn_an_item_to_text_only_when_they_reach_it(monkeypatch):
    calls, real = [], data.as_sent

    def counted(value):
        calls.append(1)
        return real(value)

    monkeypatch.setattr(data, "as_sent", counted)
    items = [{"x": i} for i in range(5000)]
    assert len(list(itertools.islice(data._once(items), 3))) == 3
    assert len(calls) == 3


def test_the_schema_refusal_s_bound_covers_unknown_names_too():
    refused = mcp_server.schema_refusal("get_data", {"properties": {"area": {}}}, {},
                                        [f"name{i}" for i in range(50)], None)
    assert len(refused["errors"]) == imports.PROBLEMS_SHOWN


def test_a_long_list_of_the_wrong_type_is_refused_with_at_most_problems_shown(http):
    result = call(http, sign(), "get_data", {"area": "food", "fields": list(range(20000))})
    answer = result["structuredContent"]
    assert result["isError"] is True and answer["error"] == "invalid_field"
    assert len(answer["errors"]) == imports.PROBLEMS_SHOWN and len(json.dumps(answer)) < 5_000


def test_the_schema_check_runs_off_the_event_loop(http, monkeypatch):
    names, real = [], mcp_server.misfit

    def misfit(tool, arguments):
        names.append(threading.current_thread().name)
        return real(tool, arguments)

    monkeypatch.setattr(mcp_server, "misfit", misfit)
    call(http, sign(), "get_data", {"area": "food", "fields": [1]})
    assert names and all(name.startswith("AnyIO worker thread") for name in names)  # a worker, never the loop


# ---------------------------------------------------------------- D9: USDA

def test_a_failing_check_with_30_usda_ids_asks_usda_nothing(make_user, keyed, monkeypatch):
    user = make_user()
    f = fake(monkeypatch, banana(shape="detail"))
    entries = [{"usda_fdc_id": 1000 + n, "grams": 100} for n in range(30)]
    r = services.log_food(user.id, {"date": "not a date", "entries": entries}, "claude")
    assert r["error"] == "invalid_date" and f.requests == []
    r = services.save_food(user.id, {"items": [{"usda_fdc_id": 1000 + n, "grams": 100} for n in range(10)]}, "claude")
    assert r["error"] == "missing_field" and f.requests == []


def test_a_write_whose_checks_pass_still_looks_its_food_up(make_user, keyed, monkeypatch):
    """Guard: the checks first change nothing for a write that passes them."""
    user = make_user()
    f = fake(monkeypatch, banana(fdc_id=5, shape="detail"))
    r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 5, "grams": 200}]}, "claude")
    assert r["entries"][0]["kcal"] == 178 and len(f.requests) == 1


def test_past_the_process_budget_usda_is_not_asked(make_user, keyed, admitted, monkeypatch):
    user = make_user()
    monkeypatch.setattr(usda, "PROCESS_BUDGET", 2)
    f = fake(monkeypatch, banana(fdc_id=1, shape="detail"), banana(fdc_id=2, shape="detail"))
    for fdc_id in (1, 2):
        assert "error" not in services.log_food(user.id, {"entries": [{"usda_fdc_id": fdc_id, "grams": 100}]},
                                                "claude")
    r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 3, "grams": 100}]}, "claude")
    assert r["error"] == "usda_unavailable" and r["message"] == "USDA is over its limit for now."
    assert len(f.requests) == 2


def test_one_account_s_spent_budget_leaves_another_s_working(make_user, keyed, admitted, monkeypatch):
    one, other = make_user(), make_user()
    monkeypatch.setattr(usda, "ACCOUNT_BUDGET", 1)
    f = fake(monkeypatch, banana(fdc_id=1, shape="detail"), banana(fdc_id=2, shape="detail"))

    def logged(user, fdc_id):
        with as_call(user.id):
            return services.log_food(user.id, {"entries": [{"usda_fdc_id": fdc_id, "grams": 100}]}, "claude")

    assert "error" not in logged(one, 1)
    assert logged(one, 2)["error"] == "usda_unavailable" and len(f.requests) == 1  # its budget spent: not asked
    assert "error" not in logged(other, 2) and len(f.requests) == 2


def test_a_refusal_by_the_process_budget_spends_nothing_of_the_account_s(admitted, monkeypatch):
    monkeypatch.setattr(usda, "PROCESS_BUDGET", 1)
    with as_call(7):
        assert usda._spent() is None  # one request: both budgets counted once
        assert usda._spent() == "process"
    assert len(admitted._times[("usda", 7)]) == 1  # the process's refusal spent nothing of the account's


def test_a_refusal_by_the_account_s_budget_counts_nothing_of_the_process_s(admitted, monkeypatch):
    monkeypatch.setattr(usda, "ACCOUNT_BUDGET", 1)
    with as_call(7):
        assert usda._spent() is None
        for _ in range(5):
            assert usda._spent() == "account"
    assert len(admitted._times[("usda", "process")]) == 1  # only the request that was sent


def test_a_request_is_never_refused_by_a_count_an_account_refusal_would_give_back(admitted, monkeypatch):
    """D9: both budgets looked at and counted in one step, under the Admission's one lock: a refusal by an account's
    budget never holds a place of the process's, even for a moment, so another account's request landing then is not
    refused by the process's budget. Before, the process's count was taken, then the account's refused, then the first
    given back, each under its own lock."""
    monkeypatch.setattr(usda, "PROCESS_BUDGET", 1)
    monkeypatch.setattr(usda, "ACCOUNT_BUDGET", 1)
    assert admitted.count("usda", 7, usda.ACCOUNT_BUDGET, usda.BUDGET_SECONDS) is None  # account 7's budget spent
    real, reads, other, seven = common.admission_clock, [], [], []

    def clock():
        if seven:
            reads.append(1)
        if len(reads) == 2 and not other:  # account 7's request is between two of its steps: another lands
            with as_call(8):
                other.append(usda._spent())
        return real()

    monkeypatch.setattr(common, "admission_clock", clock)
    with as_call(7):
        seven.append(1)  # the clock's readings are counted in account 7's request only
        assert usda._spent() == "account"
        seven.clear()
    if not other:  # one step: nothing landed inside it, so the other request comes after
        with as_call(8):
            other.append(usda._spent())
    assert other == [None]
    assert len(admitted._times[("usda", "process")]) == 1 and len(admitted._times[("usda", 8)]) == 1


def spend_the_process_budget(admitted, monkeypatch) -> None:
    monkeypatch.setattr(usda, "PROCESS_BUDGET", 1)
    assert admitted.count("usda", "process", usda.PROCESS_BUDGET, usda.BUDGET_SECONDS) is None


def test_a_budget_refusal_notes_which_budget_on_the_row_and_asks_nothing(make_user, keyed, admitted, monkeypatch):
    spend_the_process_budget(admitted, monkeypatch)
    f = fake(monkeypatch, banana(fdc_id=5, shape="detail"))
    (found, err), notes = as_a_call(lambda: usda.food(5))
    assert found is None and err == usda.unavailable("rate_limited") and f.requests == []
    assert "usda_budget=process" in notes.split()


def test_find_food_over_the_budget_gives_its_existing_note_with_no_request(make_user, keyed, admitted, monkeypatch):
    user = make_user()
    spend_the_process_budget(admitted, monkeypatch)
    f = fake(monkeypatch, {"foods": [banana()]})
    r = services.find_food(user.id, "banana")
    assert r["usda"] is None and f.requests == []
    assert r["usda_note"] == "USDA is over its limit for now: use a saved food or the person's own number."


def test_a_reply_past_the_byte_cap_is_a_bad_reply(make_user, keyed, monkeypatch):
    user = make_user()
    monkeypatch.setattr(usda, "READ_MOST", 100)
    fake(monkeypatch, banana(shape="detail"))
    r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 173944, "grams": 100}]}, "claude")
    assert r["error"] == "usda_unavailable" and r["message"] == "USDA did not answer."


class Reply:
    def __init__(self, body: bytes, asked: list):
        self.body, self.asked = body, asked

    def read(self, most=-1):
        self.asked.append(most)
        return self.body if most < 0 else self.body[:most]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize("size, line", [(20, "USDA reply size: 20 bytes"), (None, "USDA reply size: over cap")])
def test_each_usda_reply_s_size_is_an_info_line_and_never_on_the_row(monkeypatch, logs, size, line):
    body = b'{"foods": []}'.ljust(size, b" ") if size else b" " * (usda.READ_MOST + 2)
    asked = []
    monkeypatch.setattr(usda, "urlopen", lambda request, timeout=None: Reply(body, asked))
    (found, reason), notes = as_a_call(lambda: usda._open(urllib.request.Request("https://usda.invalid/x")))
    sized = [r for r in logs.records if r.getMessage().startswith("USDA reply size")]
    assert [(r.name, r.levelno, r.getMessage()) for r in sized] == [("spotter.usda.size", logging.INFO, line)]
    assert (reason is None) is (size is not None)
    assert asked == [usda.READ_MOST + 1]  # never more than one byte past the cap is read
    assert "bytes" not in (notes or "") and "size" not in (notes or "")


# ---------------------------------------------------------------- D11: the export

def stock_export(user_id: int) -> None:
    now = db.utcnow()
    with db.session_scope() as s:
        for i in range(5):
            s.add(FoodEntry(user_id=user_id, date=now.date(), meal="lunch", description=f"=Dal {i}, \"rice\"\nbowl",
                            kcal=450.5 if i % 2 else 450.0, source="you_said", estimated=False, dedupe_key=f"d{i}",
                            logged_by="claude"))
        session = LiftSession(user_id=user_id, date=now.date(), notes="", dedupe_key="s", logged_by="claude")
        s.add(session)
        s.flush()
        exercise = s.scalar(select(Exercise.id).limit(1))
        for n in range(3):
            s.add(LiftSet(user_id=user_id, session_id=session.id, exercise_id=exercise, set_number=n + 1,
                          weight_kg=100.0, reps=5))
    services.save_food(user_id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    food = services.find_food(user_id, "roti")["saved"][0]
    services.log_food(user_id, {"entries": [{"saved_food_id": food["id"], "servings": 2}]}, "claude")


def test_the_streamed_zip_holds_the_same_bytes_as_the_texts(make_user, tmp_path):
    user = make_user()
    stock_export(user.id)
    texts = export.export_data(user.id)
    path = tmp_path / "out.zip"
    held = export.SINK.set(path)
    try:
        streamed = export.export_data(user.id)
    finally:
        export.SINK.reset(held)
    assert "files" not in streamed and streamed["rows"] == texts["rows"] and streamed["summary"] == texts["summary"]
    assert texts["rows"]["food_entries.csv"] == 6 and "Roti" in texts["files"]["food_entries.csv"]
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == list(texts["files"])
        for name, text in texts["files"].items():
            assert archive.read(name) == text.encode("utf-8"), name


# The tables an export reads that grow with what a person logs, each behind a CSV of its own.
LOGGED = ("activity_session", "activity_set", "activity_cardio", "activity_climb", "weight_reading", "weight_revision",
          "measurement_event", "measurement_revision", "food_log", "food_saved", "plan_goal", "plan_routine",
          "plan_program", "plan_change", "fitness_revision", "entry_version", "feedback", "import_batch", "import_item",
          "day_fact", "target_change")


def test_the_export_reads_each_table_in_batches(make_user):
    """D11: nothing holds a whole table in memory. Every read of such a table asks for batches."""
    user = make_user()
    reads = {name: [] for name in LOGGED}

    def seen(state):
        for table in state.statement.get_final_froms() if state.is_select else ():
            name = getattr(table, "name", None) or table.left.name  # a join's: the table whose rows are read
            if name in reads:
                reads[name].append(state.execution_options.get("yield_per"))

    event.listen(Session, "do_orm_execute", seen)
    try:
        export.export_data(user.id)
    finally:
        event.remove(Session, "do_orm_execute", seen)
    assert {name: set(asked) for name, asked in reads.items()} == {name: {export.BATCH_ROWS} for name in LOGGED}


def test_the_export_file_is_removed_after_sending_and_when_the_reader_goes_away(tmp_path):
    async def run(fail: bool):
        path = tmp_path / ("gone.zip" if fail else "sent.zip")
        path.write_bytes(b"x" * (web.EXPORT_CHUNK * 3))
        response = web.ExportFile(path, media_type="application/zip")
        sent = []

        async def send(message):
            if fail and message["type"] == "http.response.body" and sent:
                raise OSError("the reader went away")
            sent.append(message)

        async def receive():
            await asyncio.sleep(3600)

        try:
            await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
        except Exception:  # noqa: BLE001 - the server's own handling of a reader that went away
            pass
        return path, sent

    path, sent = asyncio.run(run(False))
    assert not path.exists() and b"".join(m.get("body", b"") for m in sent) == b"x" * (web.EXPORT_CHUNK * 3)
    path, _ = asyncio.run(run(True))
    assert not path.exists()


def test_a_page_export_is_sent_from_disk_and_leaves_no_file_nor_does_a_failed_one(client, monkeypatch):
    sign_in(client)
    stock_export(only_user().id)
    written, real = [], services.export_data

    def export_data(user_id):
        written.append([path.name for path in web.EXPORT_DIR.glob("*.zip")])  # the file it is written into
        return real(user_id)

    monkeypatch.setattr(services, "export_data", export_data)
    r = post(client, "/settings/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert int(r.headers["content-length"]) == len(r.content)
    assert len(written) == 1 and len(written[0]) == 1
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        assert "food_entries.csv" in archive.namelist() and b"Roti" in archive.read("food_entries.csv")
    assert list(web.EXPORT_DIR.glob("*")) == []
    monkeypatch.setattr(services, "export_data", lambda user_id: {"error": "no_account", "message": "x", "fix": "y"})
    assert post(client, "/settings/export").status_code == 500
    assert list(web.EXPORT_DIR.glob("*")) == []


def test_a_failed_size_look_leaves_no_file(client, monkeypatch):
    def broken(path):
        raise OSError("stat failed")

    sign_in(client)
    monkeypatch.setattr(web, "export_size", broken)
    try:
        assert post(client, "/settings/export").status_code == 500
    except OSError:
        pass
    assert list(web.EXPORT_DIR.glob("*")) == []


def test_the_export_folder_and_file_are_made_private(client, monkeypatch):
    asked, real_chmod, real_open = [], os.chmod, os.open

    def chmod(path, mode, *args, **kwargs):
        asked.append(("chmod", str(path), mode))
        return real_chmod(path, mode, *args, **kwargs)

    def opened(path, flags, mode=0o777, *args, **kwargs):
        if str(path).startswith(str(web.EXPORT_DIR)):
            asked.append(("open", str(path), mode, bool(flags & os.O_EXCL)))
        return real_open(path, flags, mode, *args, **kwargs)

    sign_in(client)
    monkeypatch.setattr(os, "chmod", chmod)
    monkeypatch.setattr(os, "open", opened)
    r = post(client, "/settings/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert ("chmod", str(web.EXPORT_DIR), 0o700) in asked
    [made] = [a for a in asked if a[0] == "open"]
    assert made[2] == 0o600 and made[3] is True  # a new file, never one already there
    if os.name == "posix":  # where the platform has modes
        assert stat.S_IMODE(os.stat(web.EXPORT_DIR).st_mode) == 0o700
    assert list(web.EXPORT_DIR.glob("*")) == []


def test_a_file_left_in_the_export_folder_is_removed_at_start(monkeypatch):
    async def nothing():
        return None

    monkeypatch.setattr(main, "finish_deletes_at_start", nothing)  # the start's other work is not this test's
    web.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    left = web.EXPORT_DIR / "left-by-a-stopped-process.zip"
    left.write_bytes(b"old")

    async def start():
        async with main.lifespan_for()(SimpleNamespace(state=SimpleNamespace())):
            return not left.exists()

    assert asyncio.run(start()) is True


def test_export_zip_keeps_its_signature():
    """Guard: web.export_zip keeps its signature (D11)."""
    assert str(inspect.signature(web.export_zip)) == "(files: dict) -> bytes"


# ---------------------------------------------------------------- D8: wrong-typed totals lists, and as_sent

def test_wrong_typed_totals_lists_give_at_most_problems_shown(make_user):
    """D8: a list of the wrong type on each of several valid fields gives at most PROBLEMS_SHOWN problems, as the
    schema refusal does; the words of each are the existing ones."""
    user = make_user(time_zone="UTC")
    names = [f.name for f in fields.AREAS["food"].fields][:5]
    assert len(names) == 5
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"], "totals": {name: 5 for name in names}})
    assert r["error"] == "invalid_field" and len(r["errors"]) == imports.PROBLEMS_SHOWN, r
    assert [e["message"] for e in r["errors"]] == [f"totals.{name} takes a list of totals, not 5."
                                                   for name in names[:imports.PROBLEMS_SHOWN]]


def test_fewer_wrong_typed_totals_lists_than_problems_shown_each_give_one_a_guard(make_user):
    """Guard: under the bound, each wrong-typed list gives its one problem, as before."""
    user = make_user(time_zone="UTC")
    names = [f.name for f in fields.AREAS["food"].fields][:2]
    r = services.get_data(user.id, {"area": "food", "group_by": ["day"], "totals": {name: [1] for name in names}})
    assert len(r["errors"]) == 2, r


def test_as_sent_of_a_huge_value_never_builds_the_whole_text():
    """D8: as_sent cuts as it builds: a value of many megabytes as text is never written out whole."""
    import tracemalloc

    huge = [123456789] * 1_000_000  # about 11 MB as JSON text
    tracemalloc.start()
    try:
        shown = fields.as_sent(huge)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert shown == rules.quote(json.dumps(huge[:20]))
    assert peak < 1_000_000, peak


@pytest.mark.parametrize("value", [5, 2.5, True, None, "yes", [1, "a"], {"a": [1, 2]}, "é" * 100, [0] * 40,
                                   {"k": "x" * 200}, float("nan")])
def test_as_sent_says_what_it_said_before_a_guard(value):
    """Guard: the words of each refusal stay character for character: JSON as json.dumps writes it, cut by
    rules.quote, text in single quotes."""
    before = f"'{rules.quote(value)}'" if isinstance(value, str) else rules.quote(json.dumps(value, ensure_ascii=False))
    assert fields.as_sent(value) == before


# ---------------------------------------------------------------- D5: carried times pruned when carrying

def test_an_idle_account_s_carried_times_go_once_another_account_carries():
    """D5: carrying prunes every account's key of that kind whose newest time has left the window, so an idle or
    deleted account's times do not stay until a restart."""
    admission = common.Admission(10, 1.0)
    now = db.utcnow()
    since = now - timedelta(hours=24)
    admission.carry("import", 1, [now - timedelta(hours=30)])  # account 1, idle since
    admission.carry("import", 3, [now - timedelta(hours=2)])  # account 3: still inside the window
    admission.carry("feedback", 1, [now - timedelta(hours=30)])  # another kind: not this carry's to prune
    admission.carry("import", 2, [now], since)
    assert ("import", 1) not in admission._carried
    assert admission._carried[("import", 3)] == [now - timedelta(hours=2)]
    assert admission._carried[("import", 2)] == [now]
    assert ("feedback", 1) in admission._carried


def test_a_carry_with_no_window_prunes_nothing_a_guard():
    """Guard: a carry that names no window start (since) drops nothing, as before."""
    admission = common.Admission(10, 1.0)
    now = db.utcnow()
    admission.carry("import", 1, [now - timedelta(hours=30)])
    admission.carry("import", 2, [now])
    assert set(admission._carried) == {("import", 1), ("import", 2)}


class CountedLock:
    """A lock that counts how many times it is entered, standing in for the Admission's one lock."""

    def __init__(self, lock):
        self.lock, self.entered = lock, 0

    def acquire(self, *args, **kwargs):
        self.entered += 1
        return self.lock.acquire(*args, **kwargs)

    def release(self):
        return self.lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


@pytest.mark.parametrize("spent", [None, "process", "account"])
def test_one_usda_request_enters_the_admission_s_lock_once(admitted, monkeypatch, spent):
    """D9: one request's look at both budgets and their count is one step under the Admission's lock: the lock is
    entered once, whether both fit, the process's is full or the account's is. A look in two steps, each under the
    lock, fails here."""
    monkeypatch.setattr(usda, "PROCESS_BUDGET", 1)
    monkeypatch.setattr(usda, "ACCOUNT_BUDGET", 1)
    if spent == "process":
        assert admitted.count("usda", "process", usda.PROCESS_BUDGET, usda.BUDGET_SECONDS) is None
    elif spent == "account":
        assert admitted.count("usda", 7, usda.ACCOUNT_BUDGET, usda.BUDGET_SECONDS) is None
    lock = CountedLock(admitted._lock)
    admitted._lock = lock
    with as_call(7):
        assert usda._spent() == spent
    assert lock.entered == 1
