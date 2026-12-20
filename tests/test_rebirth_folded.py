"""Stage 8, package A: the pilot's three functions folded into the main ones, with every store switched. query_context
is get_data's queries, review_context's plateau and climbing are get_progress' plan and exercise climbing, its
repeat_food is find_food's repeat, its timeline paging is get_log's before, and record_precision's set and weigh-in
are log's lifts and bodyweight. Each scenario runs through its new home and through the pilot function, now an
adapter, with the same result. The new fields are published only with every store switched: the flag-off and
mixed-state pins (tests/test_feedback.py, test_switch.py, test_inputs.py and the rest) still hold, by running them.

Privacy: a note leaves only through the Stage 7 gate. The two exits here, a queries entry of area context and the
plateau adapter, are each held to the matrix: keep off, keep on and share off, both on with no note and with several,
and share turned off between two calls. Synthetic data only; no network; in-process clients only."""

import json
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app import config, context_precision, db, weight_store
from app import services
from app.services import common, context_activity, context_queries, log as log_service, memory, progress
from app.models import User
from tests.conftest import claims, rpc, sign
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, DETAILS, SHOULDER, _use, choose, ok, person, raw, save, site, switched,
)
from tests.test_rebirth_plans import PROGRAM, PUSH, WRITERS as PLAN_WRITERS, _migrated, _switch
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

REFUSAL = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
NEW_FIELDS = {"get_progress": {"plan", "recovery_gap", "from_date", "to_date", "scale"}, "get_log": {"before"},
              "find_food": {"repeat", "food_id", "servings"}, "get_data": {"queries"}}
PILOT = {"review_context", "query_context", "record_precision"}


def results(text: str) -> list:
    return json.loads(text)["results"]


def compact(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def weigh(uid, day: date, kg: float) -> dict:
    return ok(services.log_bodyweight(uid, {"kg": kg, "date": day.isoformat(), "mode": "reading"}, "claude"))


def eat(uid, day: date, description: str, kcal: int) -> dict:
    return ok(services.log_food(uid, {"date": day.isoformat(), "entries": [
        {"description": description, "kcal": kcal, "meal": "lunch"}]}, "claude"))


def bench(uid, *days):
    for day in days:
        ok(services.log_lifts(uid, {"date": day, "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 8}]},
                              "claude"))


# ---------------------------------------------------------------- where the new fields show

def test_with_every_store_switched_the_folded_fields_are_published_and_the_pilot_three_stay(site):
    client, token, _, _ = site
    tools = listed(client, token)
    for name, fields in NEW_FIELDS.items():
        assert fields <= set(tools[name]["inputSchema"]["properties"]), name
    assert "area" not in tools["get_data"]["inputSchema"].get("required", [])
    assert PILOT <= set(tools)
    for name in ("review", "climbing"):
        assert name in tools["get_progress"]["outputSchema"]["properties"]
    assert "before" in tools["get_log"]["outputSchema"]["properties"]
    assert "repeat" in tools["find_food"]["outputSchema"]["properties"]
    assert "results" in tools["get_data"]["outputSchema"]["properties"]


def test_with_five_stores_switched_and_notes_not_none_of_the_folded_fields_is_published_or_taken(
        tmp_path, monkeypatch, web_client):
    previous = config.get_settings()
    url = _migrated(tmp_path, "five.db")
    _switch(url)
    try:
        options, _ = _use(url, monkeypatch, PLAN_WRITERS)
        client = web_client(**options)
        sign_in(client)
        token = sign(claims(sub=only_user().subject), seed=False)
        tools = listed(client, token)
        for name, fields in NEW_FIELDS.items():
            assert not fields & set(tools[name]["inputSchema"]["properties"]), name
        assert tools["get_data"]["inputSchema"]["required"] == ["area"]
        assert PILOT <= set(tools)
        refused = call(client, token, "get_data", area="food", queries=[{"area": "food"}])
        assert refused["error"] == "invalid_field" and "queries" in refused["message"]
        assert call(client, token, "get_log", before="x")["error"] == "invalid_field"
        assert call(client, token, "find_food", query="roti", repeat=True)["error"] == "invalid_field"
        assert call(client, token, "get_progress", plan=True)["error"] == "invalid_field"
        assert set(call(client, token, "query_context", queries=[{"area": "food"}])) == {"results"}
    finally:
        db.dispose()
        config.use_settings(previous)


def test_with_the_flag_off_none_of_the_folded_fields_is_published(http, token_for):
    tools = {t["name"]: t for t in seam_tools(http, token_for())}
    for name, fields in NEW_FIELDS.items():
        assert not fields & set(tools[name]["inputSchema"]["properties"]), name
    assert tools["get_data"]["inputSchema"]["required"] == ["area"]
    assert not PILOT & set(tools)


def seam_tools(client, token) -> list:
    return rpc(client, "tools/list", token=token).json()["result"]["tools"]


# ---------------------------------------------------------------- query_context into get_data's queries

QUERIES = [
    {"area": "food", "fields": ["description", "kcal"]},
    {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}},
    {"area": "weigh_ins"},
    {"area": "days"},
    {"area": "food", "from_date": (DAY - timedelta(days=6)).isoformat(), "to_date": DAY.isoformat(), "limit": 2},
]


def test_five_queries_answer_as_five_single_calls_and_as_query_context(site):
    client, token, uid, _ = site
    eat(uid, DAY, "Dal", 320)
    eat(uid, DAY - timedelta(days=1), "Rice", 210)
    weigh(uid, DAY, 72)
    batched = call(client, token, "get_data", queries=QUERIES)
    singles = [{"result": call(client, token, "get_data", **query)} for query in QUERIES]
    assert batched == {"results": singles}
    assert singles[0]["result"]["rows"] == [["Dal", 320], ["Rice", 210]]
    assert call(client, token, "query_context", queries=QUERIES) == batched  # the adapter, the same answer
    assert context_queries.get_data_batch(uid, QUERIES) == context_queries.get_data_batch(uid, QUERIES, notes=True)


def test_six_queries_or_area_with_queries_or_neither_are_refused(site):
    client, token, uid, _ = site
    six = call(client, token, "get_data", queries=[{"area": "food"}] * 6)
    assert six["error"] == "invalid_field" and "queries" in six["message"]
    assert context_queries.get_data_batch(uid, [{"area": "food"}] * 6, notes=True)["error"] == "invalid_batch"
    assert call(client, token, "get_data", queries=[])["error"] == "invalid_field"
    both = call(client, token, "get_data", area="food", queries=[{"area": "food"}])
    assert both["error"] == "invalid_field" and both["field"] == "queries"
    assert call(client, token, "get_data")["error"] == "missing_field"
    one = results(raw(client, token, "get_data", queries=[{"area": "food", "sql": "x"}, {"area": "food"}]))
    assert one[0]["error"] == "invalid_query" and "result" in one[1]  # a per-query error leaves the others


def test_the_queries_share_one_snapshot_when_another_session_writes_between_them(person, monkeypatch):
    eat(person, DAY, "Already visible", 100)
    with db.get_engine().connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    original = context_queries.data._answer
    written = []

    def write_after_first_read(*args):
        answer = original(*args)
        if not written:
            written.append(eat(person, DAY, "Written between queries", 100))
        return answer

    query = {"area": "food", "fields": ["description"]}
    monkeypatch.setattr(context_queries.data, "_answer", write_after_first_read)
    try:
        both = context_queries.get_data_batch(person, [query, query], notes=True)["results"]
        assert both[0]["result"]["rows"] == both[1]["result"]["rows"] == [["Already visible"]]
        monkeypatch.setattr(context_queries.data, "_answer", original)
        assert len(services.get_data(person, query)["rows"]) == 2  # a later call sees the write
    finally:
        db.dispose()
        with db.get_engine().connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=DELETE")


def test_the_combined_answer_stops_at_its_byte_limit(site, monkeypatch):
    client, token, uid, _ = site
    eat(uid, DAY, "Meal", 127)
    query = {"area": "food"}
    first = context_queries.get_data_batch(uid, [query], notes=True)
    monkeypatch.setattr(context_queries, "MAX_BYTES", context_queries._size(first))
    assert context_queries.get_data_batch(uid, [query], notes=True) == first
    assert call(client, token, "get_data", queries=[query, query])["error"] == "batch_too_large"


def test_each_query_counts_as_one_read_against_the_read_limit(site, monkeypatch):
    client, token, _, _ = site
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    assert "results" in call(client, token, "get_data", queries=[{"area": "food"}] * 5)
    over = call(client, token, "get_data", queries=[{"area": "food"}] * 2)  # 5 + 2 is past 6
    assert over["error"] == "too_many_reads" and over["message"].startswith("7 read calls")
    assert "rows" in call(client, token, "get_data", area="food")  # the sixth read
    assert call(client, token, "get_data", area="food")["error"] == "too_many_reads"


def test_query_context_counts_each_query_too(site, monkeypatch):
    client, token, _, _ = site
    monkeypatch.setattr(common, "READS_LIMIT", 6)
    assert "results" in call(client, token, "query_context", queries=[{"area": "food"}] * 5)
    assert "rows" in call(client, token, "get_data", area="food")
    assert call(client, token, "get_data", area="food")["error"] == "too_many_reads"


def test_the_database_count_takes_a_batchs_other_queries(person):
    assert common.check_reads(person, ("get_data",), 4, 4) is None  # no row yet, and 4 more: 4
    over = common.check_reads(person, ("get_data",), 4, 5)
    assert over["error"] == "too_many_reads" and over["message"].startswith("5 read calls")


# ---------------------------------------------------------------- the privacy matrix: a queries entry of area context

BATCH = [{"area": "context"}, {"area": "food"}]


def test_keep_off_a_context_entry_is_the_one_fixed_refusal(site):
    client, token, uid, _ = site
    assert raw(client, token, "get_data", area="context") == REFUSAL
    found = results(raw(client, token, "get_data", queries=BATCH))
    assert compact(found[0]) == REFUSAL and "result" in found[1]
    odd = results(raw(client, token, "get_data", queries=[{"area": "context", "sql": 1, "limit": 3}]))
    assert compact(odd[0]) == REFUSAL  # the gate first, whatever else the entry holds


def test_keep_on_share_off_the_answer_is_the_same_bytes_with_no_note_and_with_five(site):
    client, token, uid, _ = site
    choose(uid, True, False)
    before = raw(client, token, "get_data", queries=BATCH)
    for i in range(5):
        assert save(uid, f"{SHOULDER} {i}") == memory.saved_privately()
    assert raw(client, token, "get_data", queries=BATCH) == before
    assert compact(results(before)[0]) == REFUSAL
    assert SHOULDER not in before and "5" not in compact(results(before)[0])


def test_both_on_a_context_entry_is_the_single_calls_answer_with_no_note_and_with_several(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    empty = call(client, token, "get_data", queries=[{"area": "context"}])
    assert empty == {"results": [{"result": call(client, token, "get_data", area="context")}]}
    assert empty["results"][0]["result"]["relevant"] == []
    long = (SHOULDER + " " + "It flares up after heavy pressing. " * 20).strip()
    ok(save(uid, long, body_region="shoulders"))
    for i in range(3):
        ok(save(uid, f"Training note {i}.", kind="fact", subject="training"))
    for query in ({"area": "context"}, {"area": "context", "filters": {"exercise": "bench"}},
                  {"area": "context", "view": "markdown"}):
        batched = call(client, token, "get_data", queries=[query, {"area": "food"}])["results"][0]
        assert batched == {"result": call(client, token, "get_data", **query)}, query
    whole = call(client, token, "get_data", queries=[{"area": "context"}])["results"][0]["result"]["relevant"]
    assert whole[0]["text"] == long and len(whole) == 4


def test_share_turned_off_between_two_calls_refuses_the_entry_and_its_cursor(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    for i in range(60):
        ok(save(uid, f"{i:02d} " + "x" * 900))
    page = call(client, token, "get_data", queries=[{"area": "context"}, {"area": "food"}])["results"][0]["result"]
    assert page["complete"] is False and page["cursor"]
    single = call(client, token, "get_data", area="context", cursor=page["cursor"])
    assert single["relevant"][0]["id"] not in {n["id"] for n in page["relevant"]}  # the same cursor, read on
    choose(uid, True, False)
    off = raw(client, token, "get_data", queries=[{"area": "context", "cursor": page["cursor"]}])
    assert compact(results(off)[0]) == REFUSAL and "xxxx" not in off
    choose(uid, True, True)
    held = call(client, token, "get_data", queries=[{"area": "context", "cursor": page["cursor"]}])
    assert held["results"][0]["error"] == "stale_cursor"


def test_share_turned_off_while_the_batch_reads_drops_the_notes(site, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    real = memory.read

    def turned_off(*args, **kwargs):
        out = real(*args, **kwargs)
        choose(uid, True, False)  # another session's write while the batch's snapshot is open
        return out

    with db.get_engine().connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    monkeypatch.setattr(memory, "read", turned_off)
    try:
        found = context_queries.get_data_batch(uid, BATCH, notes=True)["results"]
        assert compact(found[0]) == REFUSAL and "result" in found[1]  # keep and share on at delivery
        choose(uid, True, True)
        dropped = raw(client, token, "get_data", queries=BATCH)  # the wrapper's own check of the choices
        assert json.loads(dropped)["error"] == "consent_required" and SHOULDER not in dropped
    finally:
        monkeypatch.setattr(memory, "read", real)
        db.dispose()
        with db.get_engine().connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=DELETE")


# ---------------------------------------------------------------- review_context plateau into get_progress' plan

def _program(uid, clock):
    """Push day (Bench Press) on Mondays from 2026-12-14, saved before then, and Bench Press on that Monday."""
    when = clock[0]
    clock[0] = when - timedelta(days=16)
    try:
        ok(services.save_routine(uid, {"name": "Push day", "lifts": PUSH}, "claude"))
        ok(services.save_routine(uid, {"name": "Pull day", "lifts": [
            {"exercise": "Barbell Row", "sets": 3, "reps": 8, "weight_kg": 60}]}, "claude"))
        ok(services.save_program(uid, PROGRAM, "claude"))
    finally:
        clock[0] = when
    bench(uid, "2026-12-03", "2026-12-10", "2026-12-14")


def same_review(folded: dict, pilot: dict):
    evidence = pilot["evidence"]
    assert pilot["job"] == "plateau"
    lift = folded["lift"]
    assert (lift["exercise"], lift["sessions"], lift["current_estimated_max_kg"], lift["best_set"], lift["trend"],
            lift["moved"], lift["same_weeks"]) == (
        evidence["exercise"], evidence["evidence"]["sessions"], evidence["evidence"]["estimated_max_kg"],
        evidence["evidence"]["best_set"], evidence["evidence"]["trend"], evidence["evidence"]["movement"],
        evidence["evidence"]["same_weeks"])
    assert folded["review"] == {"plan": evidence["evidence"]["plan"],
                                "guide_version": "sha256:" + evidence["playbook_version"],
                                "follow_up": evidence["follow_up"], "limit": evidence["limit"]}


def test_plan_gives_what_the_plateau_review_gives_but_the_notes(site):
    client, token, uid, clock = site
    _program(uid, clock)
    folded = call(client, token, "get_progress", exercise="Bench Press", plan=True)
    pilot = call(client, token, "review_context", job="plateau", exercise="Bench Press")
    same_review(folded, pilot)
    assert folded["review"]["plan"]["planned"] == 1 and folded["review"]["plan"]["days_with_lift"] == 1
    assert folded["review"]["follow_up"] is None
    asleep = call(client, token, "get_progress", exercise="bench", plan=True, recovery_gap="sleep")
    same_review(asleep, call(client, token, "review_context", job="plateau", exercise="bench", recovery_gap="sleep"))
    assert asleep["review"]["follow_up"] == "How much did you sleep on average last week?"
    plain = call(client, token, "get_progress", exercise="Bench Press")
    assert "review" not in plain and {k: v for k, v in folded.items() if k != "review"} == plain
    assert folded["review"]["guide_version"] == call(client, token, "guide", topic="plateau")["note"]


def test_plan_with_one_session_asks_for_another_and_refuses_without_one_lift(site):
    client, token, uid, _ = site
    bench(uid, "2026-12-15")
    one = call(client, token, "get_progress", exercise="Bench Press", plan=True)
    assert one["review"]["follow_up"] == "Do you have another Bench Press session to compare?"
    assert one["review"]["plan"] is None
    same_review(one, call(client, token, "review_context", job="plateau", exercise="Bench Press"))
    assert call(client, token, "get_progress", plan=True)["error"] == "invalid_field"
    assert call(client, token, "get_progress", exercise="Bench Press", recovery_gap="sleep")["error"] == \
        "invalid_field"
    assert call(client, token, "get_progress", exercise="Treadmill Running", plan=True)["error"] == "invalid_field"


PLATEAU = dict(job="plateau", exercise="Bench Press")


def test_plateau_matrix_keep_off_and_keep_on_share_off_carry_no_note_and_the_same_bytes(site):
    client, token, uid, _ = site
    bench(uid, "2026-12-10", "2026-12-15")
    keep_off = (raw(client, token, "review_context", **PLATEAU),
                raw(client, token, "get_progress", exercise="Bench Press", plan=True))
    assert json.loads(keep_off[0])["evidence"]["context"] == []
    choose(uid, True, False)
    before = (raw(client, token, "review_context", **PLATEAU),
              raw(client, token, "get_progress", exercise="Bench Press", plan=True))
    for i in range(3):
        assert save(uid, f"{SHOULDER} {i}", body_region="shoulders") == memory.saved_privately()
    after = (raw(client, token, "review_context", **PLATEAU),
             raw(client, token, "get_progress", exercise="Bench Press", plan=True))
    assert after == before and keep_off[1] == before[1]
    assert json.loads(before[0]) == json.loads(keep_off[0])
    assert SHOULDER not in "".join(after)


def test_plateau_matrix_both_on_attaches_the_notes_only_to_the_adapter(site):
    client, token, uid, _ = site
    bench(uid, "2026-12-10", "2026-12-15")
    choose(uid, True, True)
    empty = call(client, token, "review_context", **PLATEAU)["evidence"]
    assert empty["context"] == [] and empty["context_complete"] is True
    ok(save(uid, body_region="shoulders"))
    for i in range(4):
        ok(save(uid, f"Training note {i}.", kind="fact", subject="training"))
    several = call(client, token, "review_context", **PLATEAU)["evidence"]
    assert several["context"] == memory.relevant(uid, exercise="Bench Press")["relevant"]
    assert len(several["context"]) == 5 and several["context"][0]["text"] == SHOULDER
    folded = raw(client, token, "get_progress", exercise="Bench Press", plan=True)
    assert SHOULDER not in folded and "Training note" not in folded and "context" not in json.loads(folded)
    choose(uid, True, False)  # share off between two calls
    assert call(client, token, "review_context", **PLATEAU)["evidence"]["context"] == []


# ---------------------------------------------------------------- review_context climbing into get_progress

def climb(uid, day, grade, attempts, completed, key):
    found = context_activity.record_climb(uid, on=day, scale="V", grade=grade, attempts=attempts,
                                          completed=completed, key=key, approved=True)
    assert found["status"] == "recorded", found


def test_climbing_through_get_progress_and_the_adapter(site):
    client, token, uid, _ = site
    climb(uid, DAY, "V3", 2, True, "climb-0001")
    climb(uid, DAY - timedelta(days=2), "V3", 1, True, "climb-0002")
    climb(uid, DAY - timedelta(days=40), "V4", 3, False, "climb-0003")
    start = (DAY - timedelta(days=60)).isoformat()
    folded = call(client, token, "get_progress", exercise="Climbing", from_date=start, to_date=DAY.isoformat())
    pilot = call(client, token, "review_context", job="climbing", start=start, end=DAY.isoformat())
    assert folded["climbing"] == pilot["evidence"]
    assert [(g["grade"], g["climbs"], g["first_attempt_completions"]) for g in folded["climbing"]["groups"]] == [
        ("V3", 2, 1), ("V4", 1, 0)]
    assert folded["summary"].startswith("3 climbs from ")
    recent = call(client, token, "get_progress", exercise="climbing")  # the 28 days ending today
    assert recent["climbing"]["start"] == (DAY - timedelta(days=27)).isoformat()
    assert [g["grade"] for g in recent["climbing"]["groups"]] == ["V3"]
    scaled = call(client, token, "get_progress", exercise="climbing", scale="Font", from_date=start)
    assert scaled["climbing"] == call(client, token, "review_context", job="climbing", start=start,
                                      end=DAY.isoformat(), scale="Font")["evidence"]
    assert scaled["climbing"]["groups"] == [] and scaled["summary"].startswith("No climbs")
    too_long = call(client, token, "get_progress", exercise="climbing", from_date="2025-01-01")
    assert too_long["error"] == "invalid_field"
    assert call(client, token, "get_progress", exercise="Bench Press", scale="V")["error"] == "invalid_field"


# ---------------------------------------------------------------- review_context repeat_food into find_food

def test_repeat_through_find_food_and_the_adapter(site):
    client, token, uid, _ = site
    saved = ok(services.save_food(uid, {"name": "Paneer bowl", "serving_label": "1 bowl", "kcal_per_serving": 450},
                                  "claude"))
    ok(services.log_food(uid, {"date": (DAY - timedelta(days=3)).isoformat(),
                               "entries": [{"saved_food_id": saved["id"], "servings": 2}]}, "claude"))
    window = dict(job="repeat_food", food="Paneer bowl", start=(DAY - timedelta(days=365)).isoformat(),
                  end=DAY.isoformat())
    asked = call(client, token, "find_food", query="Paneer bowl", repeat=True)
    assert asked["repeat"] == call(client, token, "review_context", **window)["evidence"]
    assert asked["repeat"]["status"] == "confirm_match"
    assert asked["repeat"]["options"][0]["food_id"] == str(saved["id"])
    plain = call(client, token, "find_food", query="Paneer bowl")
    assert {k: v for k, v in asked.items() if k != "repeat"} == plain
    ready = call(client, token, "find_food", query="Paneer bowl", repeat=True, food_id=saved["id"], servings=1)
    pilot = call(client, token, "review_context", **window, food_id=str(saved["id"]), servings="1")
    assert ready["repeat"] == pilot["evidence"]
    assert (ready["repeat"]["status"], ready["repeat"]["kcal"], ready["repeat"]["basis_amount"]) == (
        "ready", "450.00", "2.0")  # the stored servings, as the pilot's read gives them
    none = call(client, token, "find_food", query="Rajma", repeat=True)
    assert none["repeat"]["status"] == "no_match"
    assert call(client, token, "find_food", query="Paneer bowl", food_id=saved["id"])["error"] == "invalid_field"


# ---------------------------------------------------------------- review_context timeline into get_log's before

def test_before_pages_over_40_days_lose_and_repeat_no_entry(site):
    client, token, uid, _ = site
    logged = set()
    for n in range(40):
        day = DAY - timedelta(days=n)
        logged.add(weigh(uid, day, 80 + (n % 2) / 5)["id"])
        if n % 3 == 0:
            eat(uid, day, f"Meal {n}", 300)
    seen_days, seen_ids, food_days = [], [], 0
    page = call(client, token, "get_log", days=14)
    for _ in range(4):
        seen_days += [d["date"] for d in page["days"]]
        seen_ids += [r["id"] for d in page["days"] for r in d["readings"]]
        food_days += sum(1 for d in page["days"] if any(d["food"]["meals"].values()))
        assert page["before"]
        page = call(client, token, "get_log", days=14, before=page["before"])
    expected = [(DAY - timedelta(days=n)).isoformat() for n in range(len(seen_days))]
    assert seen_days == expected and len(seen_days) == 56  # each day once, in order, no gap
    assert sorted(seen_ids) == sorted(logged) and len(seen_ids) == len(set(seen_ids)) == 40
    assert food_days == 14
    timeline = call(client, token, "review_context", job="timeline", start=(DAY - timedelta(days=39)).isoformat(),
                    end=DAY.isoformat(), kinds=["bodyweight"])["evidence"]
    assert {e["id"] for e in timeline["entries"]} == logged  # the adapter keeps its own page, the same entries


def test_a_before_is_bound_to_the_account_and_what_it_lets_claude_see(site, make_user):
    client, token, uid, _ = site
    weigh(uid, DAY - timedelta(days=20), 80)
    first = call(client, token, "get_log", days=7)
    cursor = first["before"]
    second = call(client, token, "get_log", days=7, before=cursor)
    assert second["to"] == (DAY - timedelta(days=7)).isoformat()
    other = make_user(time_zone="UTC")
    theirs = call(client, sign(claims(sub=other.subject), seed=False), "get_log", before=cursor)
    assert theirs["error"] == "invalid_cursor" and theirs["field"] == "before"
    for made_up in ("x", "MjAyNi0xMi0xMC5hYmM", cursor[:-2] + "AA"):
        assert call(client, token, "get_log", before=made_up)["error"] == "invalid_cursor"
    assert call(client, token, "get_log", date=DAY.isoformat(), before=cursor)["error"] == "invalid_field"
    choose(uid, True, False)  # a change of what the account lets Claude see
    assert call(client, token, "get_log", before=cursor)["error"] == "invalid_cursor"
    fresh = call(client, token, "get_log", days=7)["before"]
    assert call(client, token, "get_log", days=7, before=fresh)["to"] == second["to"]


def test_no_before_past_the_oldest_day_an_entry_can_have(site):
    client, token, uid, _ = site
    with db.new_session() as s:
        floor = log_service.oldest_day(s.get(User, uid), s)
    near = call(client, token, "get_log", date=(floor + timedelta(days=2)).isoformat(), days=14)
    assert near["before"] is None
    assert call(client, token, "get_log", date=(floor + timedelta(days=20)).isoformat(), days=14)["before"]


# ---------------------------------------------------------------- record_precision into log

def test_a_numbered_set_through_log_and_record_precision_is_one_set(site):
    client, token, uid, _ = site
    first = call(client, token, "log", kind="lifts", parts=[{"movement": "Deadlift", "weight_kg": 100, "reps": 5}])
    by_precision = call(client, token, "record_precision", kind="set", on=DAY.isoformat(), key="precision-set-01",
                        exercise="Deadlift", session_id=first["id"], set_number=2, reps=5, kg=105)
    by_log = call(client, token, "log", kind="lifts", details={"session_id": first["id"]},
                  parts=[{"movement": "Deadlift", "weight_kg": 105, "reps": 5, "set_number": 2}])
    assert by_precision["id"] == by_log["id"] == first["id"]
    assert (by_precision["duplicate"], by_log["duplicate"]) == (False, True)
    assert by_log["session"]["sets"] == by_precision["session"]["sets"]
    assert [s["set_number"] for s in by_log["session"]["sets"]] == [1, 2]


def test_an_ambiguous_number_through_log_and_record_precision_writes_nothing(site):
    client, token, uid, _ = site
    by_log = call(client, token, "log", kind="bodyweight", details={"intent": "unclear", "kg": 90})
    by_precision = call(client, token, "record_precision", kind="ambiguous", on=DAY.isoformat(), kg=90,
                        key="precision-ambiguous-1")
    assert by_log == by_precision and by_log["error"] == "ambiguous_log_intent"
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(weight_store.readings).where(
            weight_store.readings.c.user_id == uid)) == 0


def test_a_held_weigh_in_through_log_or_record_precision_is_a_weight_proposal_never_a_hold_in_memory(site):
    client, token, uid, _ = site
    for n in (1, 2, 3):
        weigh(uid, DAY - timedelta(days=n), 80)
    by_log = call(client, token, "log", kind="bodyweight", details={"mode": "reading", "kg": 95})
    by_precision = call(client, token, "record_precision", kind="bodyweight", on=DAY.isoformat(), kg=95,
                        key="precision-weigh-01")
    for held in (by_log, by_precision):
        assert held["error"] == "ask_first" and held["proposal"], held
        assert "confirmation" not in held
    assert [by_log[k] for k in ("error", "message", "fix")] == [by_precision[k] for k in ("error", "message", "fix")]
    assert context_precision.pending(uid) is None
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(weight_store.pending).where(
            weight_store.pending.c.user_id == uid)) == 2
    done = call(client, token, "log", kind="bodyweight", key="precision-weigh-02",
                details={"action": "confirm", "proposal": by_precision["proposal"]})
    assert "error" not in done, done
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(weight_store.readings).where(
            weight_store.readings.c.user_id == uid, weight_store.readings.c.deleted_at.is_(None))) == 4


def test_a_plain_weigh_in_through_record_precision_answers_as_log_does(site):
    client, token, uid, _ = site
    weigh(uid, DAY - timedelta(days=1), 80)
    by_precision = call(client, token, "record_precision", kind="bodyweight", on=DAY.isoformat(), kg=80.4,
                        key="precision-weigh-03")
    assert "error" not in by_precision, by_precision
    by_log = call(client, token, "log", kind="bodyweight", date=(DAY - timedelta(days=2)).isoformat(),
                  details={"mode": "reading", "kg": 80.2})
    assert set(by_precision) == set(by_log)


@pytest.mark.parametrize("words", sorted(progress.CLIMB_WORDS))
def test_each_climbing_word_reads_the_climbs(person, words):
    assert "climbing" in ok(progress.review(person, words))
