"""A food logged with no figure for an amount the person keeps to: the answer asks the assistant for its own estimate, and says
nothing of what is left until one is there. And how a lift's sets read. Synthetic data only; no network."""
import pytest

from app import services
from app.services import lifts
from tests.test_undo_that import chat, logged, ok, seam, site, switched, web_client  # noqa: F401 - fixtures

CHIPS = {"description": "chips", "portion": "1 bag", "kcal": 250, "estimated": True}


def food(**more):
    return {"kind": "food", "details": {"entries": [{**CHIPS, **more}]}}


@pytest.mark.parametrize("macro", ["protein", "carbs", "fat"])
@pytest.mark.parametrize("estimated", [True, False])
def test_an_amount_they_keep_to_is_asked_for_and_the_estimate_is_marked(chat, macro, estimated):  # noqa: F811
    assert "error" not in services.update_settings(chat.uid, {f"{macro}_target_g": 120}, "web")
    out = ok(chat("log", items=[food(estimated=estimated)]))
    [row] = out["results"]
    assert f"a day's {macro}, and food {row['ids'][0]} has none" in row["note"] and f"{macro}_g and estimated true" in row["note"]
    assert not any("left today" in text for text in out.get("worth_saying", []))
    ok(chat("edit_entry", kind=row["kind"], entry_id=row["ids"][0], revision=row["revision"], **{f"{macro}_g": 3, "estimated": True}))
    entry = services.get_entry(chat.uid, "food_entry", row["ids"][0])["entry"]
    assert (entry[f"{macro}_g"], entry["macros_estimated"], entry["estimated"]) == (3, True, estimated)


def test_nothing_is_asked_with_a_figure_there_or_no_amount_kept_to(chat):  # noqa: F811
    assert "They keep to" not in str(logged(chat, food()))
    assert "error" not in services.update_settings(chat.uid, {"protein_target_g": 120}, "web")
    assert "They keep to" not in str(logged(chat, food(description="egg", protein_g=6)))


def test_a_food_sent_alone_asks_too(chat):  # noqa: F811
    assert "error" not in services.update_settings(chat.uid, {"protein_target_g": 120}, "web")
    assert "They keep to a day's protein" in ok(chat("log", **food()))["note"]


BENCH, PART = "Bench Press", {"same_set": True}


@pytest.mark.parametrize("sets, words", [
    ([(70, 5, {}), (70, 5, {}), (70, 5, {}), (60, 6, PART)], "70 kg \u00d7 5, 5, 5, then 60 \u00d7 6"),
    ([(80, 8, {}), (60, 6, PART), (80, 8, {}), (60, 6, PART)], "80 kg \u00d7 8, then 60 \u00d7 6, 80 \u00d7 8, then 60 \u00d7 6"),
    ([(100, 5, {}), (100, 5, {"technique": ["paused"]}), (90, 5, {})], "100 kg \u00d7 5, 5 (paused), 90 \u00d7 5"),
    ([(60, 5, {}), (60, 5, {}), (60, 5, {})], "3 \u00d7 5 at 60 kg"),
    ([(60, 5, {}), (60, 4, {})], "60 kg \u00d7 5, 4")])
def test_a_lift_s_sets_say_a_weight_once_and_its_unit_once(sets, words):
    assert lifts.sets_text([(BENCH, kg, reps, None, None, said) for kg, reps, said in sets]) == f"{BENCH} {words}"
