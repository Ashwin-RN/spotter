"""An answer to a question holds more than its link draws, so its note says that the next question has a page of its own.
Asked for through the connector. Synthetic data only, no network."""
import pytest

from app.mcp_server import NEXT_QUESTION
from tests.test_first_chat_gaps import call, lifts, ok, site, switched  # noqa: F401 - fixtures

from .test_web import seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def ask(site):
    client, token, _, _ = site
    ok(call(client, token, "log", items=[
        lifts("Back Squat", kg=100), lifts("Bench Press", kg=60), {"kind": "measurement", "details": {"kind": "thigh", "value": 57}}]))

    def figures(**sent):
        return ok(call(client, token, "get_figures", **sent))
    return figures


@pytest.mark.parametrize("show", ["trends", "measurements", ["squat", "bench"]])
def test_a_question_s_answer_sends_the_next_question_to_a_page_of_its_own(ask, show):
    out = ask(show=show, question="How is my training going?")
    assert out["links"]["view"] and out["note"].endswith(NEXT_QUESTION)


@pytest.mark.parametrize("part", ["legs", "chest area", "thigh", "squat"])
def test_the_next_question_has_a_link_to_its_own_part(ask, part):
    whole = ask(show="measurements", question="How am I doing?")
    own = ask(show=part, question=f"And just my {part}?")
    assert own["links"]["view"] != whole["links"]["view"]


def test_figures_with_no_question_say_nothing_of_it(ask):
    """Nothing stands beside them, so their link draws all of them."""
    assert NEXT_QUESTION not in ask(show="measurements").get("note", "")


def test_an_answer_with_no_link_promises_none(ask):
    out = ask(show=[{"area": "lift_sets", "filters": {"exercise": "my own odd lift"}}], question="How is my odd lift?")
    assert "links" not in out and NEXT_QUESTION not in out["note"]
