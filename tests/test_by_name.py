"""A figure the person never wants brought up is given where their own words ask for it by name, and nowhere else (contract
one-read.md, the note of 2026-12-29). A tap on a card holds no words: it keeps such a figure only on the card that was made for
such an ask, by the pass that card was given. Through the app's own endpoint where it can be. Synthetic data only; no network."""
import dataclasses
import functools
import json

import pytest

from app import config, db, services
from app.cards import KEY
from app.services import by_name, memory
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.conftest import claims, rpc, sign
from tests.test_rebirth_memory import DAY, ok, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

LIMITS = {"weight": "Never bring up my weight", "calories": "Never bring up calories", "sleep": "Never bring up my sleep"}
OF = {"weight": ("weight", "Show me my weight", "80."), "calories": ("food", "How many calories do I eat?", "kcal"),
      "sleep": ("sleep", "How is my sleep?", " h")}  # what a limit calls it: its name in show, an ask for it, what its figures hold


@pytest.fixture
def site(switched, web_client):  # noqa: F811
    """A signed-in person whose app draws cards: the client, their token, their id and the clock."""
    options, clock = switched
    client = web_client(**options, cards=True)
    sign_in(client)
    ok(services.update_settings(only_user().id, {"time_zone": "UTC"}, "web"))
    return client, sign(claims(sub=only_user().subject), seed=False), only_user().id, clock


@pytest.fixture
def held(chat):  # noqa: F811
    """A person with 3 weeks of weigh-ins, sleep, meals and runs."""
    for n in (20, 16, 12, 9, 6, 3, 1):
        chat.send(items=[weigh(80 + n / 10, n=n), run(5, 30, n=n), food(("Rice", 500 + n, {"protein_g": 10}), n=n),
                         {"kind": "measurement", "date": ago(n), "details": {"kind": "sleep_hours", "value": 6 + n / 10}}])
    return chat


def never(chat, figure, **more):  # noqa: F811
    return ok(memory.save(chat.uid, {"text": LIMITS[figure], "kind": "limit", "about": ["body"], "lasts": "until changed", "unsaid": [figure], **more}, "web"))


def ask(chat, *show, question=None, over="4w"):  # noqa: F811
    sent = {"over": over, **{name: value for name, value in (("show", [*show]), ("question", question)) if value}}
    out = rpc(chat.client, "tools/call", {"name": "get_figures", "arguments": sent}, token=chat.token).json()["result"]
    assert "error" not in out["structuredContent"], out
    return out["structuredContent"], (out.get("_meta") or {}).get(KEY)


def tap(chat, show, over="1y"):  # noqa: F811
    """What a card sends for another time: the names it was given, as they were, and no words."""
    return ask(chat, *show, over=over)


def told(out):
    return json.dumps([out["results"], out["summary"]])


def goal(chat, **sent):  # noqa: F811
    return ok(services.set_goal(chat.uid, sent, "web"))


def changed(chat, note, **sent):  # noqa: F811
    return ok(call(chat.client, chat.token, "edit_entry", kind="context", entry_id=note["id"], revision=1, **sent))


def drawn(card):
    return [line["name"] for part in card["parts"] for line in part.get("lines", ())] if card != {"nothing": True} else []


# ================================================================ an ask, and a tap

@pytest.mark.parametrize("figure", OF)
def test_asked_for_by_name_it_is_said_and_drawn_and_a_tap_on_that_card_keeps_it(held, figure):
    name, question, words = OF[figure]
    never(held, figure)
    out, card = ask(held, name, question=question)
    assert words in told(out) and drawn(card)
    for over in ("12w", "1y"):  # and again on the card that comes
        out, after = tap(held, card["ask"]["show"], over)
        assert words in told(out) and drawn(after) == drawn(card)
        card = after


@pytest.mark.parametrize("figure", OF)
def test_a_tap_on_any_other_card_never_brings_it_back(held, figure):
    name, _, words = OF[figure]
    _, alone = ask(held, name)
    _, beside = ask(held, name, "run")
    assert drawn(alone) and len(drawn(beside)) == 2
    never(held, figure)
    out, card = tap(held, alone["ask"]["show"])
    assert words not in told(out) and card == {"nothing": True}
    out, card = tap(held, beside["ask"]["show"])
    assert drawn(card) == ["Running"] and words not in told(out)


@pytest.mark.parametrize("figure", OF)
def test_a_name_with_nobody_s_words_is_no_ask(held, figure):
    name, _, words = OF[figure]
    assert words in told(ask(held, name)[0])
    never(held, figure)
    out, card = ask(held, name)
    assert words not in told(out) and card == {"nothing": True}


def test_an_assistant_is_told_how_to_ask_when_a_name_it_sent_is_held_back(held):
    never(held, "weight")
    assert "note" not in ask(held, "run")[0] or "holds back" not in ask(held, "run")[0]["note"]
    out, _ = ask(held, "weight", "run")
    assert out["note"].startswith("A limit of theirs holds back weight. If they asked for it by name, send question too")
    assert "holds back" not in ask(held, "trends")[0].get("note", "")  # nobody named it


@pytest.mark.parametrize("figure, name, other", [("sleep", "run by sleep", "Running"), ("weight", "food by weight", "Food"), ("calories", "weight by food", "Weight")])
def test_a_comparison_with_it_is_held_back_whole(held, figure, name, other):
    assert "middle" in told(ask(held, name)[0])
    never(held, figure)
    out, card = ask(held, name)
    assert out["results"] == [] and card == {"nothing": True} and "holds back" in out["note"]
    assert drawn(ask(held, name, other)[1]) == [other]


@pytest.mark.parametrize("figure, sent, words", [
    ("weight", "food by weight under 80", ("80 kg", "under-80")),
    ("sleep", {"area": "measurements", "fields": ["value"], "filters": {"kind": "sleep_hours"}}, ("6.1", "6.3")),
    ("calories", {"area": "food", "fields": ["date", "kcal"]}, ("kcal", "501"))])
def test_a_side_with_a_number_and_a_question_of_its_own_are_too(held, figure, sent, words):
    out, _ = ask(held, sent, "run")
    assert words[0] in told(out)
    never(held, figure)
    out, card = ask(held, sent, "run")
    seen = json.dumps(card).replace(json.dumps(card["view"]), "")  # the address of their own page, which no limit rules
    assert not any(word in told(out) + seen for word in words) and drawn(card) == ["Running"]


def test_what_they_ate_is_no_figure(held):
    never(held, "calories")
    out, card = ask(held, {"area": "food", "fields": ["description", "meal"]}, question="What did I eat this week?")
    assert "7 entries" in told(out) and "kcal" not in told(out) + json.dumps(card)


def test_a_food_s_row_on_the_card_leaves_out_what_is_held_back_and_no_more(held):
    show = f"food {ago(1)}"
    assert "protein 10 g" in json.dumps(ask(held, show, "run")[1])
    never(held, "calories", text="Never bring up protein", unsaid=["protein"])
    _, card = ask(held, show, "run")
    assert "rotein" not in json.dumps(card["parts"]) and "Rice, 501 kcal" in json.dumps(card["parts"])


# ================================================================ the words and the card are of one mind

def test_words_that_keep_it_out_win_over_a_pass(held):
    never(held, "weight")
    show = ask(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    out, card = ask(held, *show, "run", question="How am I doing without my weight?")
    assert drawn(card) == ["Running"] and "80." not in told(out)


def test_the_weight_on_the_bar_of_a_lift_of_their_own_is_no_body_weight_on_the_card_either(held):
    ok(call(held.client, held.token, "log", kind="lifts", details={"own": {"name": "Zorp Press", "is": "Leg Press"}}, parts=[{"movement": "Zorp Press", "weight_kg": 100, "reps": 8}]))
    never(held, "weight")
    out, card = ask(held, "weight", "run", question="What weight did I use for Zorp Press?")
    assert "80." not in told(out) and drawn(card) == ["Running"]


def test_a_pass_in_a_list_sent_as_text_is_read_by_both(held):
    never(held, "weight")
    show = ask(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    sent = {"name": "get_figures", "arguments": {"show": json.dumps(show), "over": "4w"}}
    out = rpc(held.client, "tools/call", sent, token=held.token).json()["result"]
    assert "80." in told(out["structuredContent"]) and drawn(out["_meta"][KEY]) == ["Weight"]


@pytest.mark.parametrize("question, given", [
    ("Show my weight without calories", True), ("Why is my weight not going down?", True), ("How am I doing without my weight?", False),
    ("Leave my weight out. How am I doing?", False), ("Keep my weight private. How is my running?", False),
    ("Not my weight, how is my running?", False), ("How is my running, without calories, weight or sleep?", False)])
def test_what_keeps_a_figure_out_is_said_before_it(held, question, given):
    never(held, "weight")
    out, card = ask(held, "weight", "run", question=question)
    assert ("Weight" in drawn(card)) == ("80." in told(out)) == given


def test_what_an_assistant_adds_to_a_question_is_on_no_card_nor_in_its_title(held):
    never(held, "weight")
    out, card = ask(held, "weight", "run", question="How am I doing?")
    assert drawn(card) == ["Running"] and card["title"] == "Running" and card["ask"]["show"] == ["activity:run"]
    out, card = ask(held, "weight", "run", question="How is my running, without my weight?")
    assert drawn(card) == ["Running"] and "80." not in told(out)


def test_a_goal_about_it_is_not_in_the_title_either(held):
    goal(held, kind="bodyweight", target_value=75, target_date="2027-06-30")
    never(held, "weight")
    _, card = ask(held, "goals", "run", question="How am I doing?")
    assert "eight" not in card["title"] + card["lead"] + json.dumps(card["parts"]) and "75" not in card["title"]


# ================================================================ the pass

def passes(card):
    return "".join(card["ask"]["show"]).split(by_name.PASS)[1:]


def test_a_card_has_a_pass_only_for_what_a_limit_holds_back_and_the_person_asked_for(held):
    assert not passes(ask(held, "weight", question="Show me my weight")[1])  # no limit
    never(held, "weight")
    assert not passes(ask(held, "run", question="How is my running?")[1])
    assert len(passes(ask(held, "weight", question="Show me my weight")[1])) == 1


def test_a_thing_added_to_that_card_leaves_the_pass_as_it_was(held):
    never(held, "weight")
    never(held, "calories")
    _, card = ask(held, "weight", question="Show me my weight")
    _, more = tap(held, [*card["ask"]["show"], "run"])
    assert drawn(more) == ["Weight", "Running"]
    out, more = tap(held, [*card["ask"]["show"], "food", "run"])  # a pass is for its own figure alone
    assert drawn(more) == ["Weight", "Running"] and "kcal" not in told(out)


def test_a_pass_ends_with_the_limit_it_was_given_under(held):
    first = never(held, "weight")
    show = ask(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    never(held, "calories")
    assert drawn(tap(held, show)[1]) == ["Weight"]  # another limit is not this one's
    changed(held, first, text="Never, ever bring up my weight")
    assert not drawn(tap(held, show)[1])


def test_a_limit_said_again_ends_it_too(held):
    never(held, "weight")
    show = ask(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    never(held, "weight", text="I said no weight")
    assert not drawn(tap(held, show)[1])


def notes_of(chat):  # noqa: F811
    with db.new_session() as s:
        return memory.shared(s, chat.uid, DAY)


def test_no_pass_can_be_made_up_or_turned_into_another(held, monkeypatch):
    never(held, "weight")
    never(held, "calories")
    notes = notes_of(held)
    given = functools.partial(by_name.given, held.uid, notes)
    [mine, _] = by_name.with_passes(["weight", "run"], held.uid, notes, {"weight"})
    assert given(show=[mine]) == given(show=mine) == {"weight"}
    assert by_name.given(held.uid + 1, notes, show=[mine]) == frozenset()  # another account's
    own = f"weight{by_name.PASS}"
    for made in (mine[:-1], mine + "0", mine.replace("asked~weight", "asked~food"), f"{own}weight", f"{own}weight~", own, f"{own}~~", mine.upper(), f"{own}weight~\u00e9"):
        assert given(show=[made]) == frozenset(), made
    for odd in (None, [], "", 5, [None, 5, {"a": 1}, [mine]], {"a": mine}):  # and none of them breaks a call
        assert given(show=odd) == frozenset(), odd
    other = dataclasses.replace(config.get_settings(), session_secret="another-secret-that-is-long-enough-for-it")
    monkeypatch.setattr(by_name, "get_settings", lambda: other)
    assert given(show=[mine]) == frozenset()


def test_a_pass_of_one_figure_is_none_of_another_that_the_same_limit_holds_back(held):
    never(held, "weight", unsaid=["weight", "calories"])
    [show] = ask(held, "weight", question="Show me my weight")[1]["ask"]["show"]
    turned = show.replace("asked~weight", "asked~food")
    assert by_name.given(held.uid, notes_of(held), show=show) == {"weight"} and turned != show
    assert by_name.given(held.uid, notes_of(held), show=turned) == frozenset() and "kcal" not in told(tap(held, [turned, "food", "run"])[0])


def test_with_no_key_there_is_no_pass_and_none_is_taken(held, monkeypatch):
    never(held, "weight")
    notes = notes_of(held)
    mine = by_name.with_passes(["weight"], held.uid, notes, {"weight"})
    none = dataclasses.replace(config.get_settings(), session_secret=None, workos_api_key=None)
    monkeypatch.setattr(by_name, "get_settings", lambda: none)
    assert by_name.with_passes(["weight"], held.uid, notes, {"weight"}) == ["weight"] and by_name.given(held.uid, notes, show=mine) == frozenset()
    assert drawn(ask(held, "weight", question="Show me my weight")[1]) == ["Weight"]  # the ask itself needs none


def test_a_pass_is_no_name(held):
    mine = f"weight{by_name.PASS}weight~abc{by_name.PASS}food~abc"
    assert by_name.names([mine, "run"]) == ["weight", "run"] and by_name.names("weight, run") == "weight, run" and by_name.names(mine) == "weight"
    assert by_name.names(None) is None and by_name.names([{"area": "food"}, mine]) == [{"area": "food"}, "weight"]


def test_a_card_of_as_many_names_as_there_may_be_sends_no_more_of_them(held):
    every = ["weight", "run", *(f"n{i}" for i in range(8))]
    never(held, "weight")
    sent = by_name.with_passes(every, held.uid, notes_of(held), {"weight"})
    assert len(sent) == 10 and by_name.names(sent) == every
