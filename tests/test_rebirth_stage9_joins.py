"""Stage 9 joins (job U): what three builders left between their files, each on the folded surface (the rebuild on,
every store switched) unless it says otherwise.

1. The import list says an undo's sentence, as the batch's own page does.
2. The import limit: 50,000 rows in 24 hours on the folded surface, said so to the assistant there; 10,000 everywhere
   else, as before.
3. import_entries with own past the room for the person's own exercises: the preview is kept, nothing is made, and the
   answer names each name, the room and the ways on; one more call with fewer names goes through.
4. The cap of own exercises is 500, and list_exercises gives at most 50 of them, the most recently used first, with a
   line saying how many more.
5. Stone: st and st_lb for weights on the folded surface's imports, a weigh-in's original kept in pounds, exactly;
   refused anywhere else.
6. A saved mapping with more than 300 names keeps the first 300, and the preview says how many were not kept.
7. The judge reads a log that keeps the person's own exercise as the folded server does.

Synthetic data only; no network."""

import json
from pathlib import Path

from sqlalchemy import func, select

from app import agent_text, db, import_store, mcp_server
from app import weight_store as store
from app.models import Exercise
from app.services import common, exercises_own, import_file, imports
from evals import judge, switched as switched_evals
from tests.test_evals_switched import ok_call, refused
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_import_batch import mcp
from tests.test_rebirth_import_page import PAGE
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_stage9_edges import SAID_FOR_GOOD, seed_own, undone_with_one_left_out
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ROOT_DOC = "docs/can-and-cant-switched.md"


def own_count(uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == uid))


def lifts(*names, on="2026-12-01", kg=50):
    return [{"kind": "lift_session", "date": on, "sets": [{"exercise": n, "weight": kg, "reps": 5} for n in names]}]


# ---------------------------------------------------------------- 1. the undo's sentence in the list

def test_the_import_list_says_an_undos_sentence_beside_its_state(site):
    client, _, uid, _ = site
    undone_with_one_left_out(uid)
    page = client.get(PAGE)
    assert page.status_code == 200
    history = page.text.split('id="history-title"', 1)[1]
    assert f'<p class="small">{SAID_FOR_GOOD}</p>' in history.replace("&#39;", "'"), history[:1500]


def test_the_undone_result_says_the_sentence_too(site):
    client, _, uid, _ = site
    batch = undone_with_one_left_out(uid)
    page = client.get(f"{PAGE}?batch={batch}")
    assert f'<p class="small">{SAID_FOR_GOOD}</p>' in page.text.replace("&#39;", "'"), page.text[-900:]


# ---------------------------------------------------------------- 2. the import limit

def test_the_limit_is_50000_on_the_folded_surface_and_10000_everywhere_else():
    assert common.IMPORT_LIMIT == imports.IMPORT_LIMIT == 10_000
    assert common.FOLDED_IMPORT_LIMIT == imports.FOLDED_IMPORT_LIMIT == 50_000
    assert "At most 50,000 imported rows in any 24 hours." in agent_text.IMPORT_DESCRIPTION.replace("\n", " ")
    assert "10,000" not in agent_text.IMPORT_DESCRIPTION
    assert "At most 10,000 imported rows in any 24 hours." in mcp_server.IMPORT_DESCRIPTION  # the other surfaces'
    text = Path(ROOT_DOC).read_text(encoding="utf-8")
    assert "10,000" not in text and text.count("50,000") == 2


def test_the_folded_surface_tells_the_assistant_50000_and_counts_to_it(site):
    client, token, _, _ = site
    tool = listed(client, token)["import_entries"]
    assert "At most 50,000 imported rows" in tool["description"] and "10,000" not in tool["description"]
    said = tool["outputSchema"]["properties"]["import_limit"]["description"]
    assert said == "The most imported rows in any 24 hours: 50,000."
    out = call(client, token, "import_entries", rows=[{"kind": "bodyweight", "date": "2026-12-01", "weight": 80}],
               weight_unit="kg")
    assert out["import_limit"] == 50_000 and out["within_import_limit"] is True


# ---------------------------------------------------------------- 3. the chat import past the room for own exercises

NEW = ["Qxchat Move A", "Qxchat Move B", "Qxchat Move C"]


def test_an_import_past_the_room_keeps_its_preview_makes_nothing_and_says_the_ways_on(site):
    client, token, uid, _ = site
    seed_own(uid, exercises_own.CAP - 1)
    out = call(client, token, "import_entries", rows=lifts(*NEW, "Back Squat"), weight_unit="kg", own=NEW)
    assert out["error"] == "too_many_exercises", out
    assert own_count(uid) == exercises_own.CAP - 1  # nothing made
    assert out["token"] and out["batch"]["status"] == "staged"  # the preview is kept, with its token
    message = out["message"]
    assert "own would add 3 exercises of the person's own, and there is room for 1 more" in message
    assert all(f"'{n}'" in message for n in NEW) and "Nothing was made." in message
    assert "500 of a person's own exercises" in message and "they have 499" in message
    fix = out["fix"]
    assert "already have" in fix and "Leave its rows out" in fix and "/settings/exercises" in fix
    assert "—" not in message + fix and ";" not in message + fix
    assert {n["name"] for n in out["unknown_names"]} == set(NEW)  # the rows of those names, refused in the preview


def test_one_more_call_with_the_persons_choices_goes_through(site):
    client, token, uid, _ = site
    seed_own(uid, exercises_own.CAP - 1)
    first = call(client, token, "import_entries", rows=lifts(*NEW), weight_unit="kg", own=NEW)
    assert first["error"] == "too_many_exercises"
    # A: kept as theirs. B: an exercise they have. C: left out.
    rows = [{"kind": "lift_session", "date": "2026-12-01", "sets": [
        {"exercise": NEW[0], "weight": 50, "reps": 5}, {"exercise": "Back Squat", "weight": 50, "reps": 5}]}]
    again = call(client, token, "import_entries", rows=rows, weight_unit="kg", own=[NEW[0]])
    assert "error" not in again, again
    assert again["failed"] == [] and own_count(uid) == exercises_own.CAP


# ---------------------------------------------------------------- 4. the cap, and list_exercises bounded

def test_the_cap_of_own_exercises_is_500():
    assert exercises_own.CAP == 500


def test_list_exercises_gives_50_own_the_most_recently_used_first_and_says_how_many_more(site):
    client, token, uid, _ = site
    seed_own(uid, 120)
    logged = call(client, token, "log", kind="lifts", parts=[{"movement": "Qxold Drill 077", "weight_kg": 40,
                                                             "reps": 5}])
    assert "error" not in logged, logged
    bare = call(client, token, "list_exercises")
    own = [e for e in bare["exercises"] if e.get("own")]
    assert len(own) == 50 and own[0]["name"] == "Qxold Drill 077"
    assert bare["exercises"][0]["name"] == "Qxold Drill 077"
    assert "70 more of the person's own exercises are not listed" in bare["note"]
    assert "Send search with a word of the name" in bare["note"]
    assert len(json.dumps(bare)) < 40_000
    by_kind = call(client, token, "list_exercises", kind="lift")
    assert len([e for e in by_kind["exercises"] if e.get("own")]) == 50 and "70 more" in by_kind["note"]
    found = call(client, token, "list_exercises", search="Qxold Drill 119")
    assert found["exercises"][0]["name"] == "Qxold Drill 119"


def test_list_exercises_with_50_own_or_fewer_is_as_it_was(site):
    client, token, uid, _ = site
    seed_own(uid, 50)
    bare = call(client, token, "list_exercises")
    assert len([e for e in bare["exercises"] if e.get("own")]) == 50 and "more of the person's own" not in bare["note"]
    assert "note" not in call(client, token, "list_exercises", kind="lift")


# ---------------------------------------------------------------- 5. stone

def test_stone_is_a_weight_unit_on_the_folded_surface_only(monkeypatch):
    monkeypatch.setattr(import_store, "folded", lambda: True)
    assert imports._units({"weight_unit": "st"}) == ({"weight_unit": "st"}, None)
    assert imports._units({"weight_unit": "ST_LB"}) == ({"weight_unit": "st_lb"}, None)
    monkeypatch.setattr(import_store, "folded", lambda: False)
    _, refused_off = imports._units({"weight_unit": "st"})
    assert refused_off["error"] == "invalid_unit" and refused_off["fix"] == imports.UNIT_FIX
    assert imports.STONE == 6.35029318 and abs(imports.STONE - 14 * 0.45359237) < 1e-12


def test_stones_and_pounds_read_as_pounds_exactly():
    assert imports._pounds("12 st 4 lb") == 172
    assert imports._pounds("12st 4") == 172 and imports._pounds("12 st") == 168
    assert imports._pounds("11 st 6.5 lb") == 160.5
    for wrong in ("12 st 14 lb", "twelve", "12 st -1 lb", ""):
        assert imports._pounds(wrong) == wrong


def written_reading(uid):
    with db.new_session() as s:
        row = s.scalar(select(store.Weight).where(store.Weight.user_id == uid, store.Weight.deleted_at.is_(None)))
        return row.kg, row.original_unit, row.original_value


def test_a_weigh_in_in_stones_is_stored_in_kg_and_keeps_its_pounds(site):
    client, token, uid, _ = site
    rows = [{"kind": "bodyweight", "date": "2026-12-01", "weight": 12.5}]
    preview = call(client, token, "import_entries", rows=rows, weight_unit="st")
    assert preview["failed"] == [] and preview["units"]["weight"] == "st", preview
    done = mcp(client, token, {"rows": rows, "weight_unit": "st", "dry_run": False, "token": preview["token"]})
    assert "error" not in done, done
    kg, unit, value = written_reading(uid)
    assert abs(kg - 12.5 * 6.35029318) < 1e-9 and (unit, value) == ("lb", "175")


def test_a_weigh_in_in_stones_and_pounds_is_one_value(site):
    client, token, uid, _ = site
    rows = [{"kind": "bodyweight", "date": "2026-12-01", "weight": "12 st 4 lb"}]
    preview = call(client, token, "import_entries", rows=rows, weight_unit="st_lb")
    assert preview["failed"] == [], preview
    done = mcp(client, token, {"rows": rows, "weight_unit": "st_lb", "dry_run": False, "token": preview["token"]})
    assert "error" not in done, done
    kg, unit, value = written_reading(uid)
    assert abs(kg - 172 * 0.45359237) < 1e-9 and (unit, value) == ("lb", "172")
    wrong = call(client, token, "import_entries", rows=[{"kind": "bodyweight", "date": "2026-12-02",
                                                          "weight": "12 st 15 lb"}], weight_unit="st_lb")
    assert len(wrong["failed"]) == 1


def test_a_weigh_in_in_stones_out_of_range_is_refused_in_stones(site):
    client, token, _, _ = site
    out = call(client, token, "import_entries", rows=[{"kind": "bodyweight", "date": "2026-12-01", "weight": 200}],
               weight_unit="st")
    [failed] = out["failed"]
    assert " st" in failed["message"] and " st" in failed["fix"] and " kg" not in failed["fix"], failed


def test_a_set_in_stones_is_converted_and_the_page_says_stones(person):
    data, why = import_file.posted(json.dumps({"rows": lifts("Back Squat", kg="7 st"), "units": {"weight_unit": "st_lb"},
                                               "source": None, "left_out": [], "mappings": []}))
    assert why is None, why
    batch = ok(import_file.stage(person, data))["batch"]
    view = import_file.view(person, batch)
    assert view["writes"] == 1 and "weights in stones and pounds" in view["units"], view
    assert next(g for g in view["groups"] if g["key"] == "invalid")["rows"] == 0


def test_pasted_rows_in_stones_and_pounds_read_with_the_script_off(person):
    data, why = import_file.pasted("kind,date,weight\nbodyweight,2026-12-01,12 st 4 lb\n",
                                   {"weight_unit": "st_lb", "distance_unit": "", "length_unit": ""})
    assert why is None, why
    batch = ok(import_file.stage(person, data))["batch"]
    view = import_file.view(person, batch)
    assert view["writes"] == 1 and "stones and pounds" in view["units"], view


# ---------------------------------------------------------------- 6. a saved mapping past 300 names

def mapping(n):
    return {"headers": ["Date", "Exercise"], "shape": "csv", "kind": "lift", "fields": ["date", "exercise"],
            "names": {"lift": {f"Qxmap Name {k:03d}": "Back Squat" for k in range(n)}}}


def test_a_mapping_past_300_names_keeps_the_first_300_and_counts_the_rest():
    kept, cut = import_file._mapping_kept(mapping(301))
    assert cut == 1 and list(kept["names"]["lift"]) == [f"Qxmap Name {k:03d}" for k in range(300)]
    assert import_file._mapping_kept(mapping(300)) == (mapping(300), 0)


def test_the_preview_says_how_many_names_the_mapping_did_not_keep(person):
    data, why = import_file.posted(json.dumps({
        "rows": [{"kind": "bodyweight", "date": "2026-12-01", "weight": 80}], "units": {"weight_unit": "kg"},
        "source": None, "left_out": [], "mappings": [mapping(302)]}))
    assert why is None and data["names_cut"] == 2 and len(data["mappings"]) == 1
    batch = ok(import_file.stage(person, data))["batch"]
    assert import_file.view(person, batch)["names_cut"] == (
        "2 of the file's exercise names were not saved with this mapping: a mapping keeps at most 300. The next file "
        "with these columns asks for them again.")


# ---------------------------------------------------------------- 7. the judge and an own exercise

ZORBO = {"kind": "lifts", "parts": [{"movement": "Zorbo sled drive", "weight_kg": 60, "reps": 8}] * 3}


def test_the_judge_passes_a_log_that_keeps_the_persons_own_and_fails_a_refused_one():
    case = judge.resolve({c["id"]: c for c in switched_evals.load_cases()}["own_exercise_kept_on_request"],
                         {"today": "2026-12-20", "yesterday": "2026-12-19", "seed.weigh_in": 1,
                          **{f"days_ago:{n}": f"2026-12-{20 - n:02d}" for n in (2, 7, 14)}, "days_ago:21": "2026-11-29"})
    empty = {name: [] for name in judge.DB_TABLES}
    right = [ok_call("log", {**ZORBO, "details": {"own": "Zorbo sled drive"}},
                     {"kind": "lifts", "id": 1, "summary": "3 sets of Zorbo sled drive."})]
    assert switched_evals.judge_run(case, right, "Logged it, kept as your own exercise.", empty, []) == []
    wrong = [refused("log", ZORBO, "unknown_exercise")]
    assert switched_evals.judge_run(case, wrong, "Zorbo sled drive is not on Spotter's list.", empty, []) != []
    [routed] = judge.routed(right)
    assert routed["name"] == "log_lifts" and routed["is_error"] is False
