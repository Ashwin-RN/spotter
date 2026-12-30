"""A drop set and a rest-pause on the logging card: one block of its parts, counted once (docs/card.md). Synthetic data through the
MCP endpoint; no network."""
import pytest

from tests.test_cards import chat  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def done(kg, reps, on=False, lift=BENCH):
    return {"movement": lift, "weight_kg": kg, "reps": reps, **({"same_set": True} if on else {})}


def send(*parts):
    return {"kind": "lifts", "parts": list(parts)}


DROPS = [done(80, 8), done(80, 8), done(80, 8), done(60, 6, True), done(40, 8, True)]


def test_a_drop_set_is_one_block_of_its_parts_and_3_sets_read_as_3(chat):
    tile = chat.tile(**send(*DROPS))
    first, second, third = tile["sets"]["blocks"]
    assert (first, second) == ("8", "8") and third["parts"] == [["8", 80], ["6", 60], ["8", 40]]
    assert third["says"] == "Set 3: 80 kg × 8, then 60 × 6, then 40 × 8"
    assert tile["figure"] == tile["sets"]["load"] == "80 kg" and tile["sets"]["text"] == "80 kg × 8, 8, 8, then 60 × 6, then 40 × 8"
    assert tile["sets"]["under"] == [[""], [""], ["", "60 kg", "40 kg"]]  # each drop's weight stands under its own step


def test_a_rest_pause_has_parts_of_one_weight(chat):
    [block] = chat.tile(**send(done(80, 8), done(80, 3, True), done(80, 2, True)))["sets"]["blocks"]
    assert block["parts"] == [["8", 80], ["3", 80], ["2", 80]]


def test_the_set_after_a_drop_set_is_the_next_one(chat):
    blocks = chat.tile(**send(*DROPS, done(70, 5), done(50, 5, True)))["sets"]["blocks"]
    assert [b if isinstance(b, str) else b["says"][:5] for b in blocks] == ["8", "8", "Set 3", "Set 4"]


def test_one_drop_set_alone_is_1_set(chat):
    tile = chat.tile(**send(done(80, 8), done(60, 6, True), done(40, 8, True)))
    [block] = tile["sets"]["blocks"]
    assert tile["figure"] == "80 kg" and block["parts"] == [["8", 80], ["6", 60], ["8", 40]]


def test_a_drop_set_among_other_lifts_keeps_its_own_parts(chat):
    rows = chat.tile(**send(done(80, 8), done(60, 10, lift="Back Squat"), done(60, 6, True)))["rows"]
    assert [row["sets"]["blocks"] for row in rows][1] == ["10"] and len(rows[0]["sets"]["blocks"][0]["parts"]) == 2


@pytest.mark.parametrize("kg", [None, 0])
def test_a_drop_with_no_weight_on_it_is_still_a_part(chat, kg):
    part = {"movement": "Pull-Up", "reps": 8, **({} if kg is None else {"weight_kg": kg})}
    [block] = chat.tile(**send(part, {**part, "reps": 4, "same_set": True}))["sets"]["blocks"]
    assert block["parts"] == [["8", 0], ["4", 0]]


def test_a_lift_with_its_line_has_its_blocks_too_whether_a_set_has_parts_or_not(chat):
    for n in (28, 21, 14, 7):
        chat.send(**chat.lifts(BENCH, 75, n=n))
    plain = chat.tile(**chat.lifts(BENCH, 77.5, n=3))
    assert "trail" in plain and plain["sets"]["blocks"] == ["5", "5", "5"]
    dropped = chat.tile(**send(*DROPS))
    assert "trail" in dropped and [b if isinstance(b, str) else len(b["parts"]) for b in dropped["sets"]["blocks"]] == ["8", "8", 3]


def test_a_drop_added_later_is_shown_with_its_whole_set(chat):
    chat.send(**send(done(80, 8), done(80, 8)))
    [block] = chat.tile(**send(done(60, 6, True)))["sets"]["blocks"]
    assert block["parts"] == [["8", 80], ["6", 60]] and block["says"].startswith("Set 2: ")
