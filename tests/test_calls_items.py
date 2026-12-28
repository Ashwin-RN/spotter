"""Several entries in one call, as an assistant sends them (contract calls, T4, T5, T9, T10, T13 and T14): log,
edit_entry and restore_entry with items, through the app's own MCP endpoint, every store switched. Each rule once: the
runner's own tests (tests/test_calls_runner.py) hold every case below the functions. Synthetic data only; no network."""

import json
from datetime import timedelta

import pytest

from app import agent_text, db, items, log_shape, measure_store, reading, rules
from app.services import common, memory, usda, weight
from app.weight_store import writer
from tests.conftest import claims, sign
from tests.test_calls_runner import (
    BENCH, CLOSED, HELD, KEY, SQUAT, Usda, change, everything, history_of, lift, meal, on_the_rows, refused_items, rice,
    rows_left, rows_of, run_of, scale, tape, usda_food, weights)
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

FUNCTIONS = ("log", "edit_entry", "restore_entry")


@pytest.fixture
def ask(site):
    """ask(function, *items, key=None, **more): one published call of items by the signed-in person."""
    client, token, uid, _ = site

    def asked(function, *sent, key=None, **more):
        return call(client, token, function, items=list(sent), **({"key": key} if key else {}), **more)
    asked.uid, asked.client, asked.token = uid, client, token
    raw(client, token, "whoami")  # the account's row takes its sign-in's issuer on the first call
    asked.one = lambda function, **arguments: call(client, token, function, **arguments)
    return asked


def answer(ask, asked, action="confirm", key="the-persons-answer"):
    return ask.one("log", kind="bodyweight", details={"action": action, "proposal": asked["proposal"]}, key=key)


def day_of(ask, date=DAY) -> dict:
    return ok(ask.one("get_log", date=date.isoformat()))["days"][0]


# ---------------------------------------------------------------- all or none (T4)

def test_a_day_of_every_kind_is_one_call_and_comes_back_by_its_key(ask):
    sent = [lift(SQUAT, {"movement": "Zorb Press", "weight": 40, "reps": 5}, own=["Zorb Press"]), scale(80.4), tape(84),
            tape(500, "water_ml", mode="increment"), meal(rice()), run_of(distance=5)]
    out = ok(ask("log", *sent, key=KEY))
    assert [r["kind"] for r in out["results"]] == ["lift_session", "bodyweight", "measurement", "measurement",
                                                   "food_entry", "cardio_entry"]
    assert out["summary"].startswith("6 entries written for Thu 17 Dec.")
    before = everything()
    assert ask("log", *sent, key=KEY) == out and everything() == before
    day = day_of(ask)
    assert {x["exercise"] for x in day["sessions"][0]["sets"]} == {"Back Squat", "Zorb Press"}
    assert day["cardio"][0]["distance_km"] == 5


def test_a_duplicate_is_said_on_its_row_and_two_of_a_kind_go_in_with_allow_repeat(ask):
    glass = {"kind": "water", "details": {"value": 250, "mode": "increment"}}
    out = ok(ask("log", glass, glass, meal(rice())))
    assert out["results"][1]["duplicate"] is True and "duplicate" not in out["results"][0]
    assert "1 item was there already." in out["summary"]
    out = ok(ask("log", glass | {"allow_repeat": True}, glass | {"allow_repeat": True}))
    assert out["summary"].startswith("2 entries written") and "750 ml in all" in out["summary"]


# ---------------------------------------------------------------- a day's whole total, and amounts to add

WAY_OUT = ("Send the day's total alone, or each amount to add with mode increment, and allow_repeat true in the second of two "
           "that are the same.")
ADDS = {"water": (250, 500), "steps": (3000, 4500)}  # every kind that takes mode, by the word a person uses


def drunk(kind, value, back=None, **more):
    """An item as an assistant writes it: the date only when it is not today's."""
    mode = {"mode": more.pop("mode")} if "mode" in more else {}
    on = {} if back is None else {"date": (DAY - timedelta(days=back)).isoformat()}
    return {"kind": kind, "details": {"value": value, **mode}, **on, **more}


def test_every_kind_that_takes_mode_is_tried_below():
    assert {rules.KIND_WORDS[k].lower() for k in measure_store.ADDING} == set(ADDS)


@pytest.mark.parametrize("kind", ADDS)
@pytest.mark.parametrize("back", (None, 0, 3))
def test_two_totals_of_one_kind_for_one_day_are_refused_and_nothing_is_written(ask, kind, back):
    one, two = ADDS[kind]
    before = everything()
    for sent in ([drunk(kind, one, back), drunk(kind, one, back, allow_repeat=True)],  # two alike, meant
                 [drunk(kind, one, back), drunk(kind, one, back)],                      # two alike, said by nothing
                 [drunk(kind, one, back), drunk(kind, two, back)],                      # two that differ
                 [drunk(kind, two, back, mode="total"), drunk(kind, one, back)]):       # the mode said and left out
        out = ask("log", sent[0], meal(rice()), sent[1], key=KEY)
        assert out["error"] == "day_taken" and refused_items(out) == [2], sent
        assert "items[2]: items[0] is " in out["message"] and "in all" not in out["message"]
        assert out["fix"].startswith(WAY_OUT)
        assert everything() == before
    out = ask("log", *(drunk(kind, one + n, back) for n in range(4)))  # each that cannot stand beside the first is named
    assert refused_items(out) == [1, 2, 3] and everything() == before


def test_two_totals_are_one_day_however_the_day_is_written(ask):
    before = everything()
    assert refused_items(ask("log", drunk("water", 250), drunk("water", 500, 0))) == [1]
    tape_named = {"kind": "measurement", "details": {"kind": "water_ml", "value": 500}}
    assert refused_items(ask("log", drunk("water", 250), tape_named)) == [1]
    assert everything() == before


@pytest.mark.parametrize("kind", ADDS)
def test_a_total_and_an_amount_beside_it_are_refused_in_either_order(ask, kind):
    """The day would come to total and amount, or to the total alone, by which was sent first."""
    one, two = ADDS[kind]
    before = everything()
    whole, more = drunk(kind, two), drunk(kind, one, mode="increment")
    for sent, wrong, total in (([whole, more], [1], 0), ([more, whole], [0], 1), ([more, whole, more], [0, 2], 1)):
        out = ask("log", *sent)
        assert out["error"] == "day_taken" and refused_items(out) == wrong, sent
        assert f"items[{total}] is " in out["message"]
        assert "goes in a call of its own, after this one" in out["fix"]
        assert everything() == before


@pytest.mark.parametrize("kind", ADDS)
def test_the_way_out_comes_out_right(ask, kind):
    one, two = ADDS[kind]
    glass = drunk(kind, one, mode="increment")
    out = ok(ask("log", glass, glass | {"allow_repeat": True}))
    assert out["summary"].startswith("2 entries written") and "duplicate" not in out["results"][1]
    [held] = [m for m in day_of(ask)["measurements"] if m["value"] == 2 * one]
    assert len(held["events"]) == 2
    ok(ask("log", drunk(kind, one, 3)))  # the day's total alone, then what came after it in a call of its own
    ok(ask("log", drunk(kind, two, 3, mode="increment")))
    assert [m["value"] for m in day_of(ask, DAY - timedelta(days=3))["measurements"]] == [one + two]


def test_a_total_a_day_and_two_kinds_a_day_go_in_together(ask):
    ok(ask("log", *(drunk(kind, two, back) for kind, (_, two) in ADDS.items() for back in (0, 1, 2)), tape(84)))
    for back in range(3):
        held = day_of(ask, DAY - timedelta(days=back))["measurements"]
        assert {500, 4500} <= {m["value"] for m in held}


def test_the_example_the_words_give_comes_out_right(ask):
    """What log's own words say of two glasses of water, sent as they say it."""
    words = agent_text.LOG_ITEMS_WORDS
    glass = json.loads(words[words.index('{"kind": "water"'):words.index("}}", words.index('{"kind": "water"')) + 2])
    out = ok(ask("log", glass, glass | {"allow_repeat": True}))
    assert f"Water on Thu 17 Dec: {2 * glass['details']['value']} ml in all." in out["summary"]


def three(ask, function):
    """(3 items that pass, one that is refused) for the function."""
    if function == "log":
        return [lift({**SQUAT, "movement": "Zorb Press"}, own=["Zorb Press"]), tape(84), meal(rice())], tape(9999)
    held = ok(ask("log", tape(84), meal(rice()), scale(80)))["results"]
    ids = [(r["kind"], r["id"] if "id" in r else r["ids"][0]) for r in held]
    if function == "edit_entry":
        fields = ({"value": 85}, {"kcal": 250}, {"notes": "after breakfast"})
        return [change(k, i, **f) for (k, i), f in zip(ids, fields)], change("measurement", 999, value=80)
    ok(ask("edit_entry", *(change(k, i, notes="x") for k, i in ids)))
    return [change(k, i, 2, undo_edit=True) for k, i in ids], change("measurement", 999, undo_edit=True)


@pytest.mark.parametrize("function", FUNCTIONS)
def test_a_refused_item_at_any_place_leaves_nothing_and_its_key_free(ask, function):
    good, bad = three(ask, function)
    before = everything()
    for place in range(4):
        out = ask(function, *good[:place], bad, *good[place:], key=KEY)
        assert refused_items(out) == [place] and out["message"].startswith(f"items[{place}]: ")
        assert out["fix"].endswith("Nothing was written: send every item again, the right ones too.")
        assert everything() == before  # entries, histories, own exercises, kept answers, questions
    done = ok(ask(function, *good, key=KEY))
    assert [r["item"] for r in done["results"]] == [0, 1, 2] and ask(function, *good, key=KEY) == done


@pytest.mark.parametrize("function", FUNCTIONS)
def test_what_is_beside_items_and_the_shape_of_the_list_are_refused_together(ask, function):
    ok(memory.set_choices(ask.uid, keep=False, share=False, revision=0))  # on from joining, so the person turns notes off
    before = everything()
    out = ask(function, *[{"kind": "context"}] * 21, kind="food")
    assert "kind does not go beside items." in out["message"] and "items holds 21: it takes 1 to 20." in out["message"]
    for wrong in ([], "items", {"kind": "food"}, 7):
        assert "error" in ask.one(function, items=wrong), wrong
    note = ask(function, {"kind": "note", "details": {"text": "x"}, "entry_id": 1, "revision": 1})
    if function == "log":  # a note goes in items there, and with notes off nothing of it is judged
        assert note["results"] == [{"item": 0, "kind": "context", "saved": False, "message": memory.NOTES_OFF}]
    else:
        assert "a change of a note does not go in items." in note["message"]
    assert "One key goes beside items" in ask(function, {"kind": "food", "key": KEY})["fix"]
    assert everything() == before
    # A field of the single call that says nothing is no field beside items.
    [glass] = [tape(250, "water_ml", mode="increment")]
    if function == "log":
        ok(ask(function, glass, kind=None, parts=[], details={}, notes="", allow_repeat=False))


def test_items_sent_as_text_are_read_as_the_list(ask):
    out = ok(ask.one("log", items=json.dumps([scale(80), tape(84)])))
    assert len(out["results"]) == 2


def test_one_mistake_an_item_is_put_right_as_in_a_single_call(ask):
    """A field in the wrong place, a word for a field, a number with its unit: section 4's reader runs in every item."""
    out = ok(ask("log", {"kind": "weight", "weight": "80 kg"}, {"kind": "waist", "value": "84 cm"},
                 {"kind": "lifts", "parts": [{"exercise": "bench press", "weight": "60kg", "reps": "8"}]},
                 {"kind": "food", "entries": [{"description": "dal", "calories": 300}]},
                 {"kind": "bodyweight", "date": "yesterday", "details": {"weight": 80}}))
    assert len(out["results"]) == 5 and [kg for _, kg in weights(ask.uid)] == [80, 80]


def test_the_longest_real_answer_is_kept_and_comes_back_byte_for_byte(ask):
    with db.session_scope() as s:
        s.execute(writer.update().values(last_id=2_000_000_000))
    names = [f"{k:02d} {'W' * 64}"[:64] for k in range(20)]
    parts = [{"movement": n, "weight_kg": 100, "reps": 5} for n in names]
    ok(ask("log", lift(*parts, own=names, back=30)))
    sent = [lift(*[{**p, "weight_kg": 100 + n} for p in parts for _ in range(3)], back=n) for n in range(20)]
    first = raw(ask.client, ask.token, "log", items=sent, key=KEY)
    assert len(json.loads(first)["results"]) == 20 and len(first.encode()) <= 29_215
    assert raw(ask.client, ask.token, "log", items=sent, key=KEY) == first


# ---------------------------------------------------------------- the same as one by one (T5)

def test_a_call_of_items_leaves_the_rows_the_single_calls_leave(ask, make_user):
    other = make_user(time_zone="UTC")
    token = sign(claims(sub=other.subject), seed=False)
    sent = [scale(80), meal(rice(), rice(200)), lift(SQUAT, back=1), run_of(), lift(BENCH, back=1), tape(84),
            tape(300, "water_ml", mode="increment"), meal(rice(150), back=2)]
    ok(ask("log", *sent))
    for item in sent:
        ok(call(ask.client, token, "log", **item))
    assert rows_left(ask.uid) == rows_left(other.id)


# ---------------------------------------------------------------- the weigh-ins that wait (T9)

@pytest.mark.parametrize("said", ["confirm", "cancel"])
def test_one_answer_settles_every_weigh_in_that_waits(ask, said):
    history_of(ask.uid, 80, 80, 80)
    held = weights(ask.uid)
    sent = [scale(95), tape(84), scale(96, 1)]
    out = ok(ask("log", *sent, key=KEY))
    assert [r.get("waiting") for r in out["results"]] == [True, None, True] and out["note"] == weight.HELD_BESIDE
    assert "2 weigh-ins wait for the person's answer." in out["summary"] and weights(ask.uid) == held
    assert ask("log", *sent, key=KEY) == out  # before the answer: the same question
    done = ok(answer(ask, out, said))
    assert len(weights(ask.uid)) == len(held) + (2 if said == "confirm" else 0)
    assert answer(ask, out, said) == done
    again = ok(ask("log", *sent, key=KEY))
    assert again["note"] == CLOSED and again["results"] == out["results"] and "proposal" not in again


def test_an_edit_far_off_waits_too_and_the_rest_of_the_call_is_undone_by_its_undo(ask):
    history_of(ask.uid, 80, 80, 80)
    waist = ok(ask("log", tape(84), scale(80)))["results"]
    out = ok(ask("edit_entry", change("measurement", waist[0]["id"], value=85),
                 change("bodyweight", waist[1]["id"], weight=95)))
    assert out["results"][1]["waiting"] is True and [u["entry_id"] for u in out["undo"]] == [waist[0]["id"]]
    ok(answer(ask, out))
    assert weights(ask.uid)[-1][1] == 95
    ok(ask("restore_entry", *out["undo"]))
    assert "84" in str(day_of(ask)["measurements"])


def test_no_weigh_in_in_a_list_replaces_another(ask):
    out = ask("log", scale(80), scale(81, mode="replace_day"))
    assert refused_items(out) == [1] and "it replaces no other" in out["message"] and weights(ask.uid) == []
    ok(ask("log", scale(80), scale(81)))
    assert [kg for _, kg in weights(ask.uid)] == [80, 81]


def test_a_question_asked_at_the_limit_can_be_answered_and_a_write_cannot(ask):
    history_of(ask.uid, 80, 80)
    rows_of(ask.uid, 118)
    out = ok(ask("log", scale(95), scale(96, 1), key=KEY))
    assert on_the_rows(ask.uid) == 120 and ask("log", tape(84))["error"] == "too_many_writes"
    assert len(ok(answer(ask, out))["results"]) == 2 and len(weights(ask.uid)) == 4


@pytest.mark.parametrize("nested", [True, False], ids=["in details", "at the top"])
def test_with_no_restart_the_door_lets_the_answer_in_too(ask, nested):
    """The count in memory has the same room as the rows, for an answer whose fields are in the wrong place as well."""
    history_of(ask.uid, 80, 80)
    for n in (20, 20, 20, 20, 20, 18):
        ok(ask("log", *({**w, "allow_repeat": True} for w in waters(n))))
    out = ok(ask("log", scale(95), scale(96, 1)))
    assert on_the_rows(ask.uid) == 120 and ask("log", tape(84))["error"] == "too_many_writes"
    yes = {"action": "confirm", "proposal": out["proposal"]}
    sent = {"kind": "bodyweight", **({"details": yes} if nested else yes), "key": "the-persons-answer"}
    assert len(ok(ask.one("log", **sent))["results"]) == 2 and len(weights(ask.uid)) == 4


@pytest.mark.parametrize("shape", [{"details": True}, {"details": False}], ids=["details", "top"])
def test_the_eleventh_answer_over_the_limit_is_refused(ask, shape):
    history_of(ask.uid, 80, 80)
    out = ok(ask("log", scale(95), scale(96, 1), key=KEY))
    rows_of(ask.uid, 120 + common.YES_ROOM - on_the_rows(ask.uid) - 1)
    yes = {"action": "confirm", "proposal": out["proposal"]}
    sent = {"kind": "bodyweight", **({"details": yes} if shape["details"] else yes)}
    rows_of(ask.uid, 1)
    assert ask.one("log", **sent, key="eleventh-answer-1")["error"] == "too_many_writes"
    assert len(weights(ask.uid)) == 2


# ---------------------------------------------------------------- the count (T10)

def waters(n):
    return [tape(100 + k, "water_ml", mode="increment") for k in range(n)]


def test_each_item_is_a_write_and_a_call_over_the_limit_counts_as_one(ask):
    rows_of(ask.uid, 115)  # left by a process before this one: its memory is gone
    assert ask("log", *waters(6))["message"].startswith("121 write calls") and on_the_rows(ask.uid) == 116
    assert ask("log", *waters(5))["message"].startswith("121 write calls") and on_the_rows(ask.uid) == 117
    ok(ask("log", *waters(3)))
    assert on_the_rows(ask.uid) == 120 and ask("log", tape(84))["error"] == "too_many_writes"


def test_with_no_restart_the_door_counts_items_too(ask):
    for n in (20, 20, 20, 20, 20, 15):
        ok(ask("log", *({**w, "allow_repeat": True} for w in waters(n))))
    assert on_the_rows(ask.uid) == 115
    assert ask("log", *waters(6))["message"].startswith("121 write calls") and on_the_rows(ask.uid) == 115
    ok(ask("log", *({**w, "allow_repeat": True} for w in waters(5))))
    assert on_the_rows(ask.uid) == 120


# ---------------------------------------------------------------- a USDA food, never fetched under the lock (T13)

@pytest.fixture
def foods_of_usda(monkeypatch):
    stand_in = Usda()  # it asserts that no transaction is open when it is asked
    monkeypatch.setattr(usda, "food", stand_in)
    return stand_in


def test_foods_are_looked_up_before_the_lock_and_never_for_a_call_sent_again(ask, foods_of_usda):
    several = [meal(usda_food(1), usda_food(2)), meal(usda_food(1, 50)), tape(84)]
    out = ok(ask("log", *several, key=KEY))
    assert sorted(foods_of_usda.asked) == [1, 2]
    one = {**meal(usda_food(3)), "key": "one-usda-food-1"}
    single = ok(ask.one("log", **one))
    assert foods_of_usda.asked[2:] == [3]
    assert ask("log", *several, key=KEY) == out and ask.one("log", **one) == single
    assert len(foods_of_usda.asked) == 3


def test_a_refused_food_stops_the_look_up(ask, foods_of_usda):
    assert "error" in ask("log", meal(usda_food(1)), meal(rice(-5))) and foods_of_usda.asked == []


# ---------------------------------------------------------------- judged by the final state (T14)

def test_two_items_for_one_place_are_refused_and_two_moves_that_make_room_are_not(ask):
    out = ask("log", tape(84), tape(85))
    assert refused_items(out) == [0] and "a day holds one" in out["message"], out
    ids = [ok(ask("log", tape(84 + n, back=n)))["results"][0]["id"] for n in (2, 1)]
    moves = [change("measurement", ids[1], date="2026-12-15"), change("measurement", ids[0], date="2026-12-17")]
    ok(ask("edit_entry", *moves))
    back = [change("measurement", i, 2, undo_edit=True) for i in ids]
    ok(ask("restore_entry", *back))
    trade = [change("measurement", ids[0], 3, date="2026-12-16"), change("measurement", ids[1], 3, date="2026-12-15")]
    assert refused_items(ask("edit_entry", *trade)) == [0, 1]


def test_two_lifts_items_of_one_day_are_one_session(ask):
    out = ok(ask("log", lift(SQUAT), lift(BENCH)))
    assert out["results"][0]["id"] == out["results"][1]["id"]
    assert out["summary"].count("now has 2 sets") == 1 and len(day_of(ask)["sessions"]) == 1
    assert [r["revision"] for r in out["results"]] == [2, 2]


def test_no_way_a_call_of_items_is_wrong_reaches_the_runner(ask):
    """A list of anything at all is answered, never a server error."""
    for odd in ([None], [7], [[]], [{}], [{"kind": None}], [{"kind": ["food"]}], [{"kind": "food", "details": [1]}],
                [{"kind": "lifts", "parts": "60x8"}], [{"kind": "bodyweight", "details": {"weight": {}}}],
                [{"kind": "food", "items": [{}]}], [{"kind": "food", "nonsense": 1}], [meal(), None, scale("x")]):
        for function in FUNCTIONS:
            out = ask(function, *odd)
            assert out["error"] != "internal_error" and items.AGAIN in out["fix"], (function, odd, out)


# ---------------------------------------------------------------- the word of a kind

OF_AN_ENTRY = ("edit_entry", "delete_entry", "restore_entry")


@pytest.mark.parametrize("function", OF_AN_ENTRY)
@pytest.mark.parametrize("word", log_shape.KIND_WORDS)
def test_an_entry_is_named_by_an_everyday_word_that_can_mean_it_alone(function, word):
    """Each word log takes for a kind, whatever is done with the entry. A word for one measurement names that kind. One that
    could mean a routine or a saved food as well goes on as it was sent, and is refused."""
    kind = log_shape.resolve_kind(word)[0]
    table = log_shape.TABLE_WORDS[kind]
    own = {kind, table.replace("_", " ")}
    for said in (word, word.replace(" ", "_"), word.title()):
        for sent in ({"kind": said, "entry_id": 1}, {"items": [{"kind": said, "entry_id": 1}]}):
            read = reading.tidy(function, sent).arguments
            read = (read["items"][0] if "items" in read else read)["kind"]
            assert log_shape.table_word(read) == table if word in own or kind not in ("lifts", "food") else read == said, sent


@pytest.mark.parametrize("function", OF_AN_ENTRY)
def test_the_entry_an_everyday_word_names_is_found(ask, function):
    out = ask("log", scale(80), tape(84), meal(rice()), run_of(distance=5), lift(SQUAT))
    ids = {row["kind"]: row.get("id") or row["ids"][0] for row in out["results"]}
    more = {"revision": 99, "notes": "after a walk"} if function == "edit_entry" else {}
    for word, table in {"weight": "bodyweight", "waist": "measurement", "run": "cardio_entry"}.items():
        named = ask.one(function, kind=word, entry_id=ids[table], **more)
        assert named["error"] == ("stale_revision" if more else "missing_field"), word
        assert named == ask.one(function, kind=table, entry_id=ids[table], **more), word
    for word, table in {"workout": "lift_session", "meal": "food_entry", "lunch": "food_entry"}.items():
        assert ask.one(function, kind=word, entry_id=ids[table], **more)["error"] == "unknown_kind", word
