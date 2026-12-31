"""A unit stands right after its number, as the person said it, and after 1 with its plural s off. The × stands before a thing: "6 min", "1 session", "1 × tablet"
(formatting.of_so_many, amounts.unit_of). Every name is made up. No network; in-process clients only."""
import pytest

from app import db, formatting
from app.services import set_goal, things
from tests.signed_in import text
from tests.test_a_pill_on_a_card import one, row_of, taken
from tests.test_cards import ago, chat  # noqa: F401 - chat is a fixture
from tests.test_places import part, sent
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_signed_in_look import main_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import rows


def aim(chat, name, low) -> None:
    ok(set_goal(chat.uid, {"amount_of": name, "low": low}, "claude"))


@pytest.mark.parametrize("value, unit, said", [
    (1, "sessions", "1 session"), (1, "session", "1 session"), (2, "session", "2 session"), (2, "sessions", "2 sessions"), (1.5, "session", "1.5 session"), (1, "tablets", "1 tablet"),
    (1, "glasses", "1 glass"), (1, "glass", "1 glass"), (1, "boxes", "1 box"), (1, "doses", "1 dose"), (0.5, "tablet", "0.5 tablet"),
    (6, "min", "6 min"), (1, "min", "1 min"), (2, "h", "2 h"), (400, "mg", "400 mg"), (400, "IU", "400 IU"), (400, "iu", "400 iu"), (5, "cfu", "5 cfu"), (10, "kcal", "10 kcal"), (150, "bpm", "150 bpm"),
    (5, "CFU", "5 CFU"), (1, "berries", "1 berries"), (2, "half", "2 half"), (3, "big scoops", "3 big scoops"), (1, None, "1"),
    (2, "katori", "2 katori"), (2, "goli", "2 goli"), (1, "drops", "1 drop"), (1, "bus", "1 bus"), (1, "series", "1 series"), (1, "कटोरी", "1 कटोरी")])
def test_a_unit_is_said_as_they_said_it_and_after_1_with_its_plural_s_off(value, unit, said):
    assert formatting.amount(value, unit) == said


@pytest.mark.parametrize("unit", sorted(set(things.MEASURED)))
def test_a_unit_spotter_measures_with_stands_as_it_is_written(unit):
    assert formatting.amount(2, unit) == f"2 {unit}"


def test_a_measure_has_no_sign_before_it_on_a_card_a_page_and_in_the_answer(chat):
    card = part(chat, **taken("Zorbing", 6, "min"))
    assert card["answer"]["words"] == "6 min" and "Logged Zorbing, 6 min" in str(chat.said) and "6 ×" not in str(chat.said)
    day = text(main_of(page_of(chat.client, f"/day/{ago(0)}"))).replace("\u00a0", " ")
    assert "6 min Zorbing" in day and "×" not in day


def test_a_thing_tracked_in_sessions_says_1_session(chat):
    aim(chat, "Zorbing", "3 sessions a week")
    assert part(chat, **taken("Zorbing", 1, "session"))["answer"]["words"] == "1 session"
    assert "This week 1 session" in text(main_of(page_of(chat.client, "/tracked"))) and "1 sessions" not in page_of(chat.client, "/tracked")


def test_the_same_unit_is_said_1_way_wherever_it_stands(chat):
    """The AI sends the word for 1, and they keep the thing in the word they said."""
    for name, low, said in (("Zorbing", "3 sessions a week", "2 sessions"), ("Quellium", "3 katori a day", "2 katori")):
        aim(chat, name, low)
        card = sent(chat, **taken(name, 2, low.split()[1].removesuffix("s")))
        assert card["parts"][0]["answer"]["words"] == said and f"Logged {name}, {said}," in str(chat.said)
        assert rows(chat.uid)[name].now["words"] == said
        assert f"{said} {name}" in text(main_of(page_of(chat.client, f"/day/{ago(0)}"))).replace("\u00a0", " ")


def test_another_name_of_the_thing_is_said_in_its_unit_too(chat):
    aim(chat, "Zorbing", "3 sessions a week")
    chat.send(**taken("Zorbing", 1, "session"))
    with db.session_scope() as s:
        own, kept = (things.find(s, chat.uid, "Zorbing", sort) for sort in (things.OWN, things.SUBSTANCE))
        assert things.add_name(s, own, "Rolling")[1] is None and kept.name == "Zorbing"
    assert part(chat, **taken("Rolling", 2, "session"))["answer"]["words"] == "2 sessions"


def test_a_tablet_is_a_unit_where_it_is_tracked_in_tablets_alone(chat):
    aim(chat, "Quellium", "400 IU")
    assert part(chat, **taken("Quellium", 1, "tablet"))["answer"]["words"] == "1 × tablet"
    aim(chat, "Yorbine", "2 tablets a day")
    card = sent(chat, **taken("Yorbine", 1, "tablet"))
    assert card["parts"][0]["answer"]["words"] == "1 tablet" and row_of(card)[0][1:3] == ("1 tablet", "2 tablets")


def test_what_nobody_tracks_in_its_own_word_keeps_the_sign(chat):
    assert part(chat, **taken("Sauna", 1.5, form="session"))["answer"]["words"] == "1.5 × session"
    chat.send(**taken("Blip pill", 2, holds=[one("Quellium", 5)]))
    day = text(main_of(page_of(chat.client, f"/day/{ago(0)}"))).replace("\u00a0", " ")
    assert "2 × Blip pill" in day and "1.5 × Sauna" in day


def test_a_target_of_1_says_1(chat):
    aim(chat, "Yorbine", "1 tablets a day")
    assert rows(chat.uid)["Yorbine"].goal == "At least 1 tablet a day"
