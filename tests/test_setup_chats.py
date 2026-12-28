"""What the set-up's own test chats of 26 December 2026 showed, held in place (contract first-time-set-up.md, section G): an answer
on the set-up has to change what an assistant says, so the words it reads say so where it looks. Made-up records in the switched
stores, on Thu 17 Dec 2026. No network, no clock but the test's."""
import re

import pytest

from app import agent_text, db, services, wants as questions
from app.models import User
from app.services import log as log_service, progress, review, wants
from tests.test_figures_targets import sets  # noqa: F401 - a fixture
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_review import MISSED, aims_to, chat, full, keep, page, put, said_in  # noqa: F401 - full is a fixture
from tests.test_switched_surface_rules import listed
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

LEFT_OUT = re.compile(r"Left out until asked: [^.]*\.")


def left_out(uid) -> list[str]:
    """What a review says it left out, wherever the review stands."""
    texts = [ok(review.get_trends(uid))["summary"], chat(uid, "trends")["results"][0]["says"][0], page(uid, "trends")["lead"],
             ok(log_service.get_log_page(uid))["standing"]["trend"]]
    return [" ".join(LEFT_OUT.findall(text)) for text in texts]


# ================================================================ a missed target that is left out

@pytest.mark.parametrize("way", [*MISSED, None])
@pytest.mark.parametrize("detail", ["takeaway", "key_numbers"])
def test_what_is_left_out_until_asked_is_named_by_its_kind_and_with_no_figure(full, way, detail):  # noqa: F811
    keep(full, missed=way, detail=detail)
    *reviews, standing = left_out(full)
    if way != "when_asked":
        assert [*reviews, standing] == [""] * 4
        return
    assert reviews == ["Left out until asked: targets for protein, workouts and cardio, and 2 goals."] * 3
    assert standing == "Left out until asked: targets for protein, workouts and cardio, and 1 goal."  # it has no limits


def test_a_target_that_is_met_is_said_and_nothing_is_left_out(diary, sets):  # noqa: F811
    sets(diary.uid, 60, workouts=1)
    for n in range(0, 40, 3):
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()
    keep(diary.uid, missed="when_asked")
    assert ok(review.get_trends(diary.uid))["sessions"]["target_per_week"] == 1 and left_out(diary.uid) == [""] * 4


@pytest.mark.parametrize("target", ["workouts", "cardio"])
def test_a_target_left_out_of_its_field_is_always_named(diary, sets, target):  # noqa: F811
    """Also one the review calls nothing missed, as it was set today: an empty field reads as none set."""
    sets(diary.uid, 0, **{target: 6 if target == "workouts" else 300})
    diary.lift(ago(1), ("Bench Press", 80, 5)), diary.cardio(ago(1), "Outdoor Run", 20)
    diary.save()
    keep(diary.uid, missed="when_asked")
    out = ok(review.get_trends(diary.uid))
    assert (out["sessions"]["target_per_week"], out["cardio"]["target_minutes"]) == (None, None)
    assert left_out(diary.uid) == [f"Left out until asked: a target for {target}."] * 4
    blocks = [ok(log_service.get_log_page(diary.uid))["standing"], out]
    for name, block in (("workouts", "sessions"), ("cardio", "cardio")):
        assert ["target_left_out" in held[block] for held in blocks] == [name == target] * 2, name
    run = ok(review.told(diary.uid, progress.review(diary.uid, "Outdoor Run")))["cardio"]
    assert run["week"]["target_minutes"] is None and ("target_left_out" in run) == (target == "cardio")


def test_it_stays_in_an_answer_however_short(full):  # noqa: F811
    keep(full, missed="when_asked")
    with db.new_session() as s:
        whole = review.build(s, s.get(User, full), DAY, wants.of(s, full))
    assert LEFT_OUT.search(whole.within(lambda text: False))


def test_the_wish_says_where_a_target_and_a_goal_are_and_both_are_there(site):  # noqa: F811
    client, token, uid, _ = site
    ok(services.update_settings(uid, {"target_sessions_per_week": 6}, "web"))
    wish = questions.BY_NAME[questions.MISSED].of("when_asked").wish
    tools = listed(client, token)
    assert re.findall(r"\b(\w+) has (targets|goals)", wish) == [("whoami", "targets"), ("get_figures", "goals")]
    assert {"whoami", "get_figures"} <= set(tools)
    assert services.whoami(uid)["targets"]["target_sessions_per_week"] == 6 and chat(uid, "goals")["results"][0]["show"] == "goals"


# ================================================================ what comes first

@pytest.mark.parametrize("about, part", [("Bench Press", "lifts"), ("sets", "muscles"), ("weight", "body"), ("cardio", "cardio"),
                                         ("workouts", "sessions"), ("food", "food")])
def test_what_an_aim_is_about_is_what_the_review_starts_with_after_its_words(full, about, part):  # noqa: F811
    put(full, None)
    aims_to(full, "My own aim", about)
    for detail in ("full", "key_numbers", "takeaway"):
        keep(full, detail=detail, missed="when_asked")
        said = ok(review.get_trends(full))["summary"]
        assert said.startswith('"My own aim": ') and said_in(said)[0] == part, said


# ================================================================ "What should I lift today?"

def test_every_read_assistants_go_to_says_where_todays_workout_is_and_the_words_it_gives_are_read(site):  # noqa: F811
    client, token, uid, _ = site
    tools = listed(client, token)
    for name in ("get_figures", "get_progress", "get_log"):
        assert agent_text.TODAY_RULE in tools[name]["description"], name
    [show] = re.findall(r"with show (.*)\.$", agent_text.TODAY_RULE)
    assert show in agent_text.SHOW_WORDS
    assert "No workouts logged yet, and no program saved." in chat(uid, show)["results"][0]["says"]
