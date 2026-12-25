"""Stage 9, package P4a: the import page on the folded surface. The browser reads the file (app/static/import.js) and
posts only mapped rows; the server checks and stages them (app/services/import_file.py), previews them, and one yes
publishes exactly the staged set. The browser side has its own tests in tests/browser/. Synthetic data only; no
network; in-process clients only; the clock is frozen at the neighbours' NOW."""

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import calllog, db, fitness_store, import_store, rules, services
from app import weight_store as store
from app.models import Exercise, User
from app.services import account, common, consent, import_file, import_undo, imports, lifts
from tests import old_import_flow
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import (  # noqa: F401 - fixtures among them
    batches, count, food, imported, items, live, proposals, run, waist, weigh)
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}
PAGE = "/settings/import"


def sent(*rows, units=None, source=None, left_out=None, mappings=None) -> str:
    """The rows field as the page's script posts it."""
    return json.dumps({"rows": list(rows), "units": UNITS if units is None else units, "source": source,
                       "left_out": left_out or [], "mappings": mappings or []}, separators=(",", ":"))


def staged(uid, *rows, **extra) -> int:
    data, why = import_file.posted(sent(*rows, **extra))
    assert why is None, why
    return ok(import_file.stage(uid, data))["batch"]


def shown(uid, batch, review=False) -> dict:
    out = import_file.view(uid, batch, review)
    assert out is not None
    return out


def yes(uid, batch) -> dict:
    return import_file.confirm(uid, batch, shown(uid, batch)["version"])


def group(view, key) -> dict:
    return next(g for g in view["groups"] if g["key"] == key)


def post(client, **fields):
    return client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], **fields})


def batch_of(response) -> int:
    assert response.status_code == 303, response.text[-600:]
    return int(re.search(r"batch=(\d+)", response.headers["location"]).group(1))


def stages(uid) -> int:
    return count(import_store.Stage, uid)


# ---------------------------------------------------------------- what a send holds

@pytest.mark.parametrize("text", ["", "[]", "{}", '{"rows": []}', '{"rows": [{}], "extra": 1}',
                                  '{"rows": [{}], "units": {"pace": "kg"}}', '{"rows": [{}], "source": "no way"}',
                                  '{"rows": [{}], "left_out": [{"reason": "x"}]}'])
def test_a_send_that_is_not_rows_as_the_page_posts_them_is_refused_whole(text):
    data, why = import_file.posted(text)
    assert data is None and why


def test_a_send_takes_1_to_2000_rows_and_says_so_past_that():
    data, why = import_file.posted(sent(*[weigh("2026-12-01", 80)] * 2001))
    assert why is None and len(data["rows"]) == 2001
    data, why = import_file.posted(sent(*[{}] * 200_001))
    assert data is None and "200,000" in why and "date ranges" not in why
    data, why = import_file.posted(sent(*[weigh("2026-12-01", 80)] * 2000))
    assert why is None and len(data["rows"]) == 2000


def test_a_saved_mapping_keeps_headers_and_choices_and_drops_anything_else():
    good = {"headers": ["Date", "Weight"], "shape": "mfp_measurement", "kind": "body", "fields": ["date", "weight"],
            "date_format": "iso", "zone": "local", "units": {"weight_unit": "lb"}, "options": {}}
    holding_a_value = {**good, "units": {"weight_unit": "Back Squat 100"}}
    data, _ = import_file.posted(sent(weigh("2026-12-01", 80), mappings=[good, holding_a_value, {"rows": [1]}]))
    assert data["mappings"] == [good]


# ---------------------------------------------------------------- staging and the preview

def test_a_send_stages_its_rows_for_24_hours_its_preview_for_30_minutes_and_writes_nothing(person):
    batch = staged(person, weigh("2026-12-14", 80), waist("2026-12-14", 82))
    assert batches(person) == [(batch, "staged")] and stages(person) == 2 and proposals(person) == 1
    assert live(store.Weight, person) == 0 and items(person) == []
    with db.new_session() as s:
        b = s.get(import_store.Batch, batch)
        assert b.expires_at == NOW + timedelta(hours=24) and b.ready == 2
        assert all(e == NOW + timedelta(hours=24) for e in s.scalars(select(import_store.Stage.expires_at)))
        assert s.scalar(select(store.pending.c.expires_at).where(store.pending.c.user_id == person)) == NOW + timedelta(minutes=30)
    view = shown(person, batch)
    assert view["status"] == "staged" and group(view, "ready")["rows"] == 2 and view["writes"] == 2


def test_the_same_rows_sent_again_are_their_one_staged_batch(person):
    first = staged(person, weigh("2026-12-14", 80))
    assert staged(person, weigh("2026-12-14", 80)) == first and len(batches(person)) == 1 and proposals(person) == 1


def test_staging_refuses_a_quantity_with_no_unit_and_a_unit_spotter_does_not_take(person):
    data, _ = import_file.posted(sent(weigh("2026-12-14", 80), units={}))
    out = import_file.stage(person, data)
    assert "error" in out and "Choose the unit on the page" in out["message"]
    data, _ = import_file.posted(sent(weigh("2026-12-14", 80), units={"weight_unit": "stone"}))
    assert "error" in import_file.stage(person, data)
    assert batches(person) == [] and stages(person) == 0


def test_the_preview_counts_each_outcome_with_its_reason_and_examples(person):
    imported(person, weigh("2026-12-10", 80), run("2026-12-11", 30))
    batch = staged(person, weigh("2026-12-10", 80), run("2026-12-11", 45), weigh("2026-12-12", 81),
                   {"kind": "lift_session", "date": "2026-12-12", "sets": [{"exercise": "Moon Press", "weight": 1,
                                                                            "reps": 1}]},
                   left_out=[{"reason": "Warm-up sets", "rows": 4}])
    view = shown(person, batch)
    rows = {g["key"]: g["rows"] for g in view["groups"]}
    assert rows == {"ready": 1, "duplicate": 1, "changed": 0, "held": 1, "left_out": 4, "invalid": 1}
    assert group(view, "left_out")["examples"] == ["Warm-up sets: 4"]
    assert group(view, "held")["examples"] and group(view, "invalid")["examples"]
    assert view["unknown"] and view["unknown"][0]["name"] == "Moon Press"
    assert view["units"].startswith("Read as you chose: weights in kg")


def test_unusual_lifts_are_flagged_beside_the_persons_own_heaviest(person):
    imported(person, {"kind": "lift_session", "date": "2026-12-01",
                      "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]})
    batch = staged(person, {"kind": "lift_session", "date": "2026-12-12",
                            "sets": [{"exercise": "Back Squat", "weight": 220, "reps": 5},
                                     {"exercise": "Bench Press", "weight": 60, "reps": 5}]})
    lifts = {x["name"]: x for x in shown(person, batch)["lifts"]}
    assert lifts["Back Squat"]["flag"] is True and lifts["Back Squat"]["spotter"]
    assert lifts["Bench Press"]["flag"] is False and lifts["Bench Press"]["spotter"] is None


def test_the_yes_never_accepts_very_old_weigh_ins_unreviewed(person):
    """Weigh-ins more than 2 years old, or far from the person's own, are named above the yes, and the yes is bound to
    the preview that named them: a yes without that preview's version writes nothing."""
    imported(person, weigh("2026-12-01", 80), weigh("2026-12-02", 80), weigh("2026-12-03", 80))
    batch = staged(person, weigh("2016-12-05", 95), weigh("2016-12-06", 95), weigh("2026-12-04", 110))
    view = shown(person, batch)
    assert "more than 2 years old" in view["weigh_ins"]["older"] and len(view["weigh_ins"]["unusual"]) == 1
    for version in (None, "", "0" * 64):
        assert import_file.confirm(person, batch, version)["error"] == "preview_changed"
    assert live(store.Weight, person) == 3 and stages(person) == 3
    assert ok(yes(person, batch))["published"] is True and live(store.Weight, person) == 6


# ---------------------------------------------------------------- the yes

def test_the_yes_writes_exactly_the_staged_set_and_never_a_row_its_preview_skipped(person):
    imported(person, weigh("2026-12-10", 80), food("2026-12-11", 400))
    batch = staged(person, weigh("2026-12-10", 80), food("2026-12-11", 900), weigh("2026-12-12", 81),
                   {"kind": "bodyweight", "date": "2026-12-13", "weight": "heavy"})
    view = shown(person, batch)
    assert view["writes"] == 1 and group(view, "held")["rows"] == 1 and group(view, "invalid")["rows"] == 1
    before = (count(store.Weight, person), len(items(person)))
    assert ok(yes(person, batch))["published"] is True
    assert count(store.Weight, person) == before[0] + 1 and len(items(person)) == before[1] + 1
    with db.new_session() as s:
        Food = fitness_store.foods()[1]
        kcal = s.scalars(select(Food.kcal).where(Food.user_id == person, Food.deleted_at.is_(None))).all()
    assert kcal == [400]  # the held day keeps Spotter's
    assert batches(person)[-1] == (batch, "published") and stages(person) == 0 and proposals(person) == 0


def test_a_second_yes_or_a_reload_answers_the_batchs_status_and_writes_nothing_again(site):
    client, _, uid, _ = site
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80))))
    page = client.get(f"{PAGE}?batch={batch}")
    version = re.search(r'name="version" value="([0-9a-f]{64})"', page.text).group(1)
    for _ in range(2):
        assert batch_of(post(client, action="confirm", batch=str(batch), version=version)) == batch
    assert count(store.Weight, uid) == 1
    again = client.get(f"{PAGE}?batch={batch}")
    assert again.status_code == 200 and "Imported" in again.text and "1 row was written" in again.text


def test_something_changed_since_the_preview_decides_again_and_writes_nothing(person):
    batch = staged(person, weigh("2026-12-14", 80))
    old = shown(person, batch)["version"]
    imported(person, weigh("2026-12-14", 79))
    out = import_file.confirm(person, batch, old)
    assert out.get("changed") is True and live(store.Weight, person) == 1
    view = shown(person, batch)
    assert view["status"] == "staged" and view["version"] != old and group(view, "held")["rows"] == 1


def test_cancel_clears_the_staged_rows_and_a_later_yes_writes_nothing(person):
    batch = staged(person, weigh("2026-12-14", 80))
    version = shown(person, batch)["version"]
    ok(import_file.cancel(person, batch))
    assert batches(person) == [(batch, "cancelled")] and stages(person) == 0 and proposals(person) == 0
    assert import_file.confirm(person, batch, version)["error"] == "expired" and live(store.Weight, person) == 0


def test_an_ended_preview_says_so_writes_nothing_and_the_sweep_clears_it(person, switched, monkeypatch):
    _, clock = switched
    batch = staged(person, weigh("2026-12-14", 80))
    version = shown(person, batch)["version"]
    clock[0] = NOW + timedelta(minutes=31)
    assert shown(person, batch)["status"] == "expired"
    assert import_file.confirm(person, batch, version)["error"] == "expired" and live(store.Weight, person) == 0
    clock[0] = NOW + timedelta(hours=24, minutes=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert stages(person) == 0 and proposals(person) == 0


def test_a_restart_loses_nothing_a_fresh_app_on_the_same_database_publishes_the_batch(site, switched, web_client):
    client, _, uid, _ = site
    options, _ = switched
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80), run("2026-12-14"))))
    version = re.search(r'name="version" value="([0-9a-f]{64})"', client.get(f"{PAGE}?batch={batch}").text).group(1)
    cookies = dict(client.cookies)
    db.dispose()
    fresh = web_client(**options)  # the same database, a new app: nothing held in the old process
    for name, value in cookies.items():
        fresh.cookies.set(name, value)
    assert batch_of(fresh.post(PAGE, data={"csrf_token": session_of(fresh)["csrf"], "action": "confirm",
                                           "batch": str(batch), "version": version})) == batch
    assert live(store.Weight, uid) == 1 and batches(uid) == [(batch, "published")]


# ---------------------------------------------------------------- the quota

def test_the_quota_is_charged_at_publication_and_holds_at_its_edge(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    first = staged(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80))
    second = staged(person, weigh("2026-12-12", 80))
    assert shown(person, second)["quota"] == {"imported": 0, "limit": 2, "within": True}
    ok(yes(person, first))
    assert live(store.Weight, person) == 2  # exactly at the edge
    assert yes(person, second).get("changed") is True  # its neighbours' weigh-ins came after its preview
    view = shown(person, second)
    assert view["quota"] == {"imported": 2, "limit": 2, "within": False}
    assert import_file.confirm(person, second, view["version"]) == {"batch": second, "accepted": True}
    assert live(store.Weight, person) == 2 and stages(person) == 0


# ---------------------------------------------------------------- clashes and the person's choice

def test_a_held_day_is_one_line_with_a_review_link_and_the_review_sets_both_sides(site):
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-14", 80))
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 82), weigh("2026-12-15", 81))))
    page = client.get(f"{PAGE}?batch={batch}")
    assert "1 day already had entries in Spotter" in page.text and f"batch={batch}&amp;review=1" in page.text
    review = client.get(f"{PAGE}?batch={batch}&review=1")
    assert "In Spotter" in review.text and "In the file" in review.text and "Take the file" in review.text


def test_taking_the_files_version_replaces_spotters_and_undo_puts_it_back(person):
    imported(person, weigh("2026-12-14", 80), run("2026-12-14", 30))
    batch = staged(person, weigh("2026-12-14", 82), run("2026-12-14", 45))
    view = shown(person, batch)
    assert view["writes"] == 0 and view["clash_days"] == 1
    ok(import_file.choose(person, batch, view["version"], "day", "2026-12-14", "bodyweight", "file"))
    view = shown(person, batch, review=True)
    assert view["writes"] == 1 and view["chosen"] == {"file": 1, "both": 0}
    assert {d["kind"]: d["choice"] for d in view["review"]["days"]} == {"bodyweight": "file", "cardio_entry": "spotter"}
    ok(yes(person, batch))
    with db.new_session() as s:
        kgs = s.scalars(select(store.Weight.kg).where(store.Weight.user_id == person,
                                                       store.Weight.deleted_at.is_(None))).all()
    assert [float(k) for k in kgs] == [82.0]
    assert "updated" in [i[2] for i in items(person)]
    code = ok(import_undo.preview(person, batch))["code"]
    ok(import_undo.confirm(person, batch, code))
    with db.new_session() as s:
        kgs = s.scalars(select(store.Weight.kg).where(store.Weight.user_id == person,
                                                       store.Weight.deleted_at.is_(None))).all()
    assert [float(k) for k in kgs] == [80.0]


def test_keeping_both_writes_the_files_session_beside_spotters_and_never_merges_them(person):
    imported(person, run("2026-12-14", 30))
    batch = staged(person, run("2026-12-14", 45))
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "all", None, None, "both"))
    ok(yes(person, batch))
    assert live(fitness_store.cardio_model(), person) == 2


@pytest.mark.parametrize("row", [food("2026-12-14", 900), waist("2026-12-14", 90)])
def test_keeping_both_is_refused_for_totals_food_and_measurements(person, row):
    imported(person, food("2026-12-14", 400), waist("2026-12-14", 82))
    batch = staged(person, row)
    out = import_file.choose(person, batch, shown(person, batch)["version"], "day", "2026-12-14", row["kind"], "both")
    assert out["error"] == "invalid_choice" and "never adds two sources' totals" in out["message"]


def test_a_choice_against_a_stale_page_is_refused_and_records_nothing(person):
    imported(person, weigh("2026-12-14", 80))
    batch = staged(person, weigh("2026-12-14", 82))
    out = import_file.choose(person, batch, "0" * 64, "all", None, None, "file")
    assert out["error"] == "preview_changed" and count(import_store.Choice, person) == 0


def test_more_than_a_third_of_the_days_clashing_is_said_above_the_yes(site):
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-10", 80), weigh("2026-12-11", 80))
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-10", 81), weigh("2026-12-11", 81),
                                                            weigh("2026-12-12", 81), weigh("2026-12-13", 81))))
    assert shown(uid, batch)["many"] is True
    page = client.get(f"{PAGE}?batch={batch}").text
    assert page.index("more than a third") < page.index('value="confirm"')
    few = staged(uid, weigh("2026-12-10", 81), *[weigh(f"2026-11-{d:02d}", 81) for d in range(1, 4)])
    assert shown(uid, few)["many"] is False


# ---------------------------------------------------------------- the page with scripts off, and the off states

def test_with_scripts_off_pasted_rows_are_read_by_the_server_and_previewed(site):
    client, _, uid, _ = site
    page = client.get(PAGE)
    assert page.status_code == 200 and "read on this device" in page.text and 'id="import-file"' in page.text
    assert re.search(r'<section class="card" id="import-file"[^>]*hidden', page.text)
    text = "kind,date,weight\nbodyweight,2026-12-14,176\nbodyweight,not a date,80\n"
    batch = batch_of(post(client, action="paste", pasted=text, weight_unit="lb"))
    view = shown(uid, batch)
    assert view["writes"] == 1 and group(view, "left_out")["rows"] == 1 and "weights in lb" in view["units"]
    assert stages(uid) == 1


def test_a_yes_once_health_consent_is_taken_back_saves_nothing(person):
    batch = staged(person, weigh("2026-12-14", 80))
    version = shown(person, batch)["version"]
    consent.take_back(person, "health")
    assert import_file.confirm(person, batch, version)["error"] == "consent_required"
    assert live(store.Weight, person) == 0


def test_a_pasted_line_is_read_by_its_kind_or_left_out_with_its_reason():
    text = """Kind,date,WEIGHT,exercise,reps,description,kcal,meal
bodyweight,2026-12-14T07:00:00+05:30,80,,,,,
bodyweight,2026-12-14T07:00:00,80,,,,,
bodyweight,14/12/2026,80,,,,,
bodyweight,,80,,,,,
dance,2026-12-14,80,,,,,
lift_session,2026-12-14,60,Back Squat,5,,,
lift_session,2026-12-14,65,Back Squat,4,,,
food_entry,2026-12-14,,,,Oats,350, Snacks
food_entry,2026-12-14,,,,Oats,350,brunch
bodyweight,2026-12-14,80
"""
    data, why = import_file.pasted(text, {"weight_unit": " kg "})
    assert why is None and data["units"] == {"weight_unit": "kg"}
    assert data["rows"] == [
        {"kind": "bodyweight", "date": "2026-12-14T07:00:00+05:30", "weight": "80"},
        {"kind": "lift_session", "date": "2026-12-14", "sets": [
            {"exercise": "Back Squat", "weight": "60", "reps": "5"}, {"exercise": "Back Squat", "weight": "65", "reps": "4"}]},
        {"kind": "food_entry", "date": "2026-12-14", "entries": [{"description": "Oats", "kcal": "350", "meal": "snack"}]}]
    assert {x["reason"]: x["rows"] for x in data["left_out"]} == {
        "Use an ISO date or timestamp with its offset.": 2, "Missing date.": 1, "This row kind is not supported.": 1,
        "Use a standard meal: breakfast, lunch, dinner or snack.": 1, "A line does not have one cell for each column": 1}


def test_a_send_too_large_for_one_post_is_refused_by_the_request_limit_not_raised(site):
    client, _, uid, _ = site
    big = sent(*[{"kind": "bodyweight", "date": "2026-12-14", "weight": 80, "notes": "x" * 4000}] * 2200)
    assert len(big) > 8 * 1024 * 1024 + 64 * 1024
    r = client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "stage"},
                    files={"rows": (None, big)})
    assert r.status_code in (400, 413) and batches(uid) == []


def test_412_workouts_wide_fit_one_post_under_1_mib_as_the_page_sends_them(site):
    """The wide fixture's rows as import.js builds them (one session a workout, a set a row, repeated sets kept
    apart): sized here, sent as the page sends them, and staged whole."""
    client, _, uid, _ = site
    rows = [{"kind": "lift_session", "date": (NOW.date() - timedelta(days=d)).isoformat(),
             "sets": [{"exercise": "Bench Press", "weight": str(60 + k % 7 * 2.5), "reps": str(5 + k % 4)}
                      for k in range(3)]} for d in range(1, 413)]
    body = sent(*rows)
    assert len(body.encode()) < 1_000_000
    batch = batch_of(client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "stage"},
                                 files={"rows": (None, body)}))
    assert stages(uid) == 412 and shown(uid, batch)["status"] == "staged"


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_on_a_mixed_surface_the_page_is_the_old_upload(mixed):
    client, _, _ = mixed
    page = client.get(PAGE)
    assert page.status_code == 200 and "Import a CSV" in page.text and "/static/import.js" not in page.text


OLD_FLOW = Path(__file__).resolve().parent / "fixtures" / "imports" / "old_flow_d4013f0.json"


NOTES_0035 = ("weight_reading", "measurement_event", "food_log", "activity_climb")  # 0035 gave each a notes column


def before_0035(table, rows):
    """The rows without 0035's notes column, which must be empty on a mixed surface."""
    if table not in NOTES_0035:
        return rows
    assert all(row["notes"] == "" for row in rows), table
    return [{k: v for k, v in row.items() if k != "notes"} for row in rows]


def with_the_records_policy_date(table, rows):
    """A yes names the policy pages of its day: consent.POLICY_DATE here, which moves with every change of the pages'
    words, and 15 December 2026 in the record."""
    if table != "consent_event":
        return rows
    assert all(row["policy_version"] == consent.POLICY_DATE.isoformat() for row in rows)
    return [{**row, "policy_version": "2026-12-15"} for row in rows]


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_on_a_mixed_surface_get_and_post_answer_and_store_as_at_d4013f0(mixed, request):
    """With the rebuild on and a store not switched, every answer of GET and POST /settings/import, and every row
    stored after them, is as d4013f0 gives it (tests/old_import_flow.py, the steps). The record was made by running
    tests/old_import_flow.py's record() in this test's mixed fixture on a clean export of d4013f0 (git archive
    d4013f0), with this repository's virtual environment, and written to OLD_FLOW as {state: record}. A table d4013f0
    does not have (the imports' own, 0029 and 0030) must stay empty."""
    client, _, uid = mixed
    with db.session_scope() as s:  # the record was made with no time zone set, as the sign-in leaves an account
        s.get(User, uid).time_zone = None
    then = json.loads(OLD_FLOW.read_text(encoding="utf-8"))[request.node.callspec.params["mixed"]]
    now = json.loads(json.dumps(old_import_flow.record(client, uid), sort_keys=True))
    for step in then:
        if step.startswith("stored"):
            assert {t: with_the_records_policy_date(t, before_0035(t, now[step][t])) for t in then[step]} == then[step], \
                step
            assert all(rows == [] for t, rows in now[step].items() if t not in then[step]), step
        else:
            assert now[step] == then[step], step
    assert set(now) == set(then)


@pytest.mark.old_side
def test_with_the_rebuild_off_there_is_no_import_page_as_before(web_client):
    client = web_client()
    sign_in(client)
    assert client.get(PAGE).status_code == 404
    assert post(client, action="stage", rows=sent(weigh("2026-12-14", 80))).status_code == 404


def test_another_persons_batch_is_not_found(site, make_user):
    client, _, _, _ = site
    other = make_user(time_zone="UTC").id
    theirs = staged(other, weigh("2026-12-14", 80))
    assert client.get(f"{PAGE}?batch={theirs}").status_code == 404
    r = post(client, action="confirm", batch=str(theirs), version=shown(other, theirs)["version"])
    assert r.status_code == 400 and live(store.Weight, other) == 0


# ---------------------------------------------------------------- saved mappings and erasure

MAPPING = {"headers": ["Date", "Weight"], "shape": "mfp_measurement", "kind": "body", "fields": ["date", "weight"],
           "date_format": "iso", "zone": "local", "units": {"weight_unit": "lb"}, "options": {}}


def test_a_mapping_is_saved_by_its_headers_fingerprint_and_given_back_to_the_page(site):
    client, _, uid, _ = site
    post(client, action="stage", rows=sent(weigh("2026-12-14", 176), units={"weight_unit": "lb"},
                                           mappings=[MAPPING]))
    post(client, action="stage", rows=sent(weigh("2026-12-15", 176), units={"weight_unit": "lb"},
                                           mappings=[{**MAPPING, "zone": "utc"}]))
    with db.new_session() as s:
        saved = s.scalars(select(import_store.Mapping).where(import_store.Mapping.user_id == uid)).all()
    assert len(saved) == 1 and saved[0].fingerprint == import_file.fingerprint(["Date", "Weight"])
    assert json.loads(saved[0].mapping)["zone"] == "utc"
    page = client.get(PAGE).text
    assert json.loads(re.search(r'id="import-saved">(.*?)</script>', page, re.S).group(1))[0]["zone"] == "utc"


def test_erasure_takes_staged_and_published_batches_choices_and_mappings(person, make_user):
    other = make_user(time_zone="UTC").id
    for uid in (person, other):
        imported(uid, weigh("2026-12-13", 80))
        ok(yes(uid, staged(uid, weigh("2026-12-14", 80), mappings=[MAPPING])))
        held = staged(uid, weigh("2026-12-13", 82))
        ok(import_file.choose(uid, held, shown(uid, held)["version"], "all", None, None, "file"))
    rows = ok(account.purge(person))["rows"]
    assert rows["import_mapping"] == 1 and rows["import_choice"] == 1
    for model in (import_store.Batch, import_store.Item, import_store.Stage, import_store.Choice,
                  import_store.Mapping):
        assert count(model, person) == 0 and count(model, other) > 0, model
    assert proposals(person) == 0 and proposals(other) == 1


def test_deleting_the_account_takes_its_mappings_and_choices(person, make_user):
    other = make_user(time_zone="UTC").id
    for uid in (person, other):
        imported(uid, weigh("2026-12-13", 80))
        held = staged(uid, weigh("2026-12-13", 82), mappings=[MAPPING])
        ok(import_file.choose(uid, held, shown(uid, held)["version"], "all", None, None, "file"))
    ok(account.delete_account(person))
    with db.new_session() as s:
        for model in (import_store.Choice, import_store.Mapping, import_store.Stage):
            assert s.scalar(select(func.count()).select_from(model)) == 1, model


# ---------------------------------------------------------------- exercise names, read as Spotter reads them

def test_the_page_carries_spotters_matcher_and_a_plain_words_pick_is_logs_pick(person):
    """The empty page carries, for the script, each list's keys (names and aliases), its plain words and the texts
    close names are found among, as rules builds them; a plain word's pick is the lift log picks for a set of reps
    at no added weight, from the person's own history (rules.check_session with logging)."""
    today = NOW.date()

    def logs_pick(word, uid):
        names = lifts_now()
        with db.new_session() as s:
            _, sets, err = rules.check_session(today, [{"exercise": word, "weight_kg": 0, "reps": 1}], names, today,
                                               logging=True,
                                               last_logged=lambda n: lifts.last_logged(s, uid, n))
        return sets[0]["exercise"] if not err else None

    data = import_file.page_data(person)
    lift, cardio = data["names"]["lift"], data["names"]["cardio"]
    assert lift["logging"] is True and cardio["logging"] is False
    assert lift["names"][rules.name_key("Bench Press")] == "Bench Press"
    assert lift["records"]["Plank"] == "time" and lift["records"]["Farmer's Carry"] == "distance and time"
    assert "Back Squat" not in lift["records"]
    assert [p for p in lift["close"] if p[1] == "Hack Squat"]
    squat = lift["words"][rules.name_key("squat")]
    assert squat["pick"] == logs_pick("squat", person) == "Back Squat"  # no history: the first that fits
    ok(services.log_lifts(person, {"date": "2026-12-10", "sets": [{"exercise": "Smith Squat", "exact": True,
                                                                   "weight_kg": 60, "reps": 5}]}, "web"))
    squat = import_file.page_data(person)["names"]["lift"]["words"][rules.name_key("squat")]
    assert squat["pick"] == logs_pick("squat", person) == "Smith Squat"  # the person's own history picks it


def lifts_now() -> list[str]:
    with db.new_session() as s:
        return [e.name for e in common.exercises(s, "lift")]


def test_the_rendered_page_holds_the_matcher_and_both_lists_and_no_request_is_needed(site):
    client, _, uid, _ = site
    page = client.get(PAGE).text
    held = json.loads(re.search(r'id="import-names">(.*?)</script>', page, re.S).group(1))
    assert held["lists"]["lift"] == lifts_now() and "Outdoor Run" in held["lists"]["cardio"]
    assert held["lift"] == json.loads(json.dumps(import_file.page_data(uid)["names"]["lift"]))


def test_a_saved_mapping_keeps_each_name_the_person_chose_when_it_is_on_spotters_list(site):
    client, _, uid, _ = site
    names = {"lift": {"Squat (Machine)": "Hack Squat", "Odd Lift": "Not A Lift", "Pull Up": "-"},
             "cardio": {"Cycling": "Stationary Bike"}}
    mapping = {**MAPPING, "names": names}
    post(client, action="stage", rows=sent(weigh("2026-12-14", 176), units={"weight_unit": "lb"}, mappings=[mapping]))
    page = client.get(PAGE).text
    saved = json.loads(re.search(r'id="import-saved">(.*?)</script>', page, re.S).group(1))[0]
    assert saved["names"] == {"lift": {"Squat (Machine)": "Hack Squat", "Pull Up": "-"},
                              "cardio": {"Cycling": "Stationary Bike"}}


@pytest.mark.parametrize("names", [[], {"other": {}}, {"lift": []}, {"lift": {"": "Hack Squat"}},
                                   {"lift": {"x" * 121: "Hack Squat"}}, {"lift": {"Squat": "Hack\nSquat"}}])
def test_a_mapping_whose_names_are_not_names_is_not_saved(names):
    data, why = import_file.posted(sent(weigh("2026-12-01", 80), mappings=[{**MAPPING, "names": names}]))
    assert why is None and data["mappings"] == []


# ---------------------------------------------------------------- a set with no weight

def test_a_set_at_0_kg_is_bodyweight_and_never_a_heaviest_set_on_either_side(person):
    """Spotter keeps a bodyweight set at 0 kg (models.py, LiftSet.weight_kg is not nullable; rules.check_session: "Weight
    may be 0 (bodyweight work)"), and its bests never count 0 (metrics.max_weight, metrics.epley). The preview reads
    the same way: a session of 0 kg sets has no heaviest set, a lift of only 0 kg sets is not listed, and the person's
    own 0 kg sets are no heaviest of theirs."""
    imported(person, {"kind": "lift_session", "date": "2026-12-01",
                      "sets": [{"exercise": "Pull-Up", "weight": 0, "reps": 8}]})
    batch = staged(person, {"kind": "lift_session", "date": "2026-12-12",
                            "sets": [{"exercise": "Pull-Up", "weight": 0, "reps": 10}]},
                   {"kind": "lift_session", "date": "2026-12-13",
                    "sets": [{"exercise": "Pull-Up", "weight": 10, "reps": 5},
                             {"exercise": "Push-Up", "weight": 0, "reps": 20}]})
    view = shown(person, batch)
    assert view["lifts"] == [{"name": "Pull-Up", "file": "10 kg", "spotter": None, "flag": False}]
    examples = group(view, "ready")["examples"]
    assert any("1 set, no weighted set" in e for e in examples) and any("heaviest 10 kg" in e for e in examples)
    with db.new_session() as s:
        Set = fitness_store.lifts()[1]
        assert 0.0 in s.scalars(select(Set.weight_kg)).all()  # stored as Spotter stores bodyweight


# ---------------------------------------------------------------- sets of time and distance

PLANK = {"exercise": "Plank", "weight": 0, "time_s": 60}
CARRY = {"exercise": "Farmer's Carry", "weight": 24, "distance": "0.04", "time_s": 30}


def sets_of(uid) -> list[tuple]:
    Session, Set = fitness_store.lifts()
    with db.new_session() as s:
        return [(str(on), name, w, r, t, d) for on, name, w, r, t, d in s.execute(
            select(Session.date, Exercise.name, Set.weight_kg, Set.reps, Set.time_s, Set.distance_m)
            .join(Session, Set.session_id == Session.id).join(Exercise, Exercise.id == Set.exercise_id)
            .where(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Session.date, Set.id))]


def test_the_page_takes_a_holds_time_and_a_carrys_distance_and_the_chat_import_still_does_not(person):
    batch = staged(person, {"kind": "lift_session", "date": "2026-12-12", "sets": [PLANK, CARRY]})
    view = shown(person, batch)
    assert view["writes"] == 1 and group(view, "invalid")["rows"] == 0
    ok(yes(person, batch))
    assert sets_of(person) == [("2026-12-12", "Plank", 0.0, None, 60, None),
                               ("2026-12-12", "Farmer's Carry", 24.0, None, 30, 40.0)]
    chat = services.import_entries(person, {"rows": [{"kind": "lift_session", "date": "2026-12-13", "sets": [
        {"exercise": "Plank", "weight": 0, "time_s": 60}]}], "weight_unit": "kg"}, "claude")
    assert "error" not in chat and chat["failed"] == [] and chat["row_outcomes"]["written"] == 1  # a chat Plank time


def test_a_sets_distance_in_the_calls_unit_needs_the_unit_and_a_lift_of_reps_refuses_a_time(person):
    data, _ = import_file.posted(sent({"kind": "lift_session", "date": "2026-12-12", "sets": [CARRY]},
                                      units={"weight_unit": "kg"}))
    out = import_file.stage(person, data)
    assert out["error"] == "missing_unit" and "distance_unit" in out["message"] and batches(person) == []
    batch = staged(person, {"kind": "lift_session", "date": "2026-12-12",
                            "sets": [{"exercise": "Bench Press", "weight": 60, "reps": 5, "time_s": 40}]})
    invalid = group(shown(person, batch), "invalid")
    assert invalid["rows"] == 1 and "Bench Press records reps, not time" in invalid["examples"][0]


# ---------------------------------------------------------------- the file's food day, and keep both

def test_taking_the_files_food_day_replaces_spotters_food_and_undo_puts_it_back(person):
    imported(person, food("2026-12-14", 400))
    batch = staged(person, food("2026-12-14", 900))
    view = shown(person, batch)
    assert view["writes"] == 0 and view["clash_days"] == 1
    ok(import_file.choose(person, batch, view["version"], "day", "2026-12-14", "food_entry", "file"))
    view = shown(person, batch, review=True)
    assert view["writes"] == 1 and [d["choice"] for d in view["review"]["days"]] == ["file"]
    ok(yes(person, batch))
    Food = fitness_store.foods()[1]
    with db.new_session() as s:
        assert s.scalars(select(Food.kcal).where(Food.user_id == person, Food.deleted_at.is_(None))).all() == [900]
    ok(import_undo.confirm(person, batch, ok(import_undo.preview(person, batch))["code"]))
    with db.new_session() as s:
        assert s.scalars(select(Food.kcal).where(Food.user_id == person, Food.deleted_at.is_(None))).all() == [400]


def test_keep_both_is_never_offered_for_food_or_a_measurement_and_a_choice_of_both_keeps_spotters(site):
    client, _, uid, _ = site
    imported(uid, food("2026-12-14", 400), waist("2026-12-14", 82))
    batch = batch_of(post(client, action="stage", rows=sent(food("2026-12-14", 900), waist("2026-12-14", 90))))
    review = client.get(f"{PAGE}?batch={batch}&review=1").text
    assert "Take the file" in review and 'value="both"' not in review and "Keep both" not in review
    version = shown(uid, batch)["version"]
    ok(import_file.choose(uid, batch, version, "all", None, None, "both"))
    view = shown(uid, batch, review=True)
    assert view["writes"] == 0 and [d["choice"] for d in view["review"]["days"]] == ["spotter", "spotter"]
    imported(uid, weigh("2026-12-14", 80))
    weighed = batch_of(post(client, action="stage", rows=sent(food("2026-12-14", 900), weigh("2026-12-14", 81))))
    review = client.get(f"{PAGE}?batch={weighed}&review=1").text
    days = review.split('<ul class="held-days">')[1].split("\n  </ul>")[0].split("\n  </li>")[:-1]
    assert len(days) == 2
    by_kind = {("Food" if "Food" in d.split("</h3>")[0] else "Weigh-in"): d for d in days}
    assert 'value="both"' not in by_kind["Food"] and 'value="both"' in by_kind["Weigh-in"]
    assert 'value="both">Keep both' in review.split('<ul class="held-days">')[0]  # the every-day choice, for weigh-ins
