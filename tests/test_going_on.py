"""What a person said is happening, or is to come, stands before the figures of an answer, as what they told of themselves does; and
the list says what an event is."""
import pytest

from app import shapes, short_list
from app.services import happened
from tests.test_one_read import ago, ask, note, said, signed_in, site  # noqa: F401 - fixtures
from tests.test_rebirth_memory import ok, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def event(uid, about, word, first, last=None) -> None:
    ok(happened.log(uid, "event", {"about": about, "word": word, "date": ago(first).isoformat(),
                                   **({} if last is None else {"until": ago(last).isoformat()})}, "claude"))


@pytest.mark.parametrize("question", ["What should I eat tonight?", "Should I squat tomorrow?"])
@pytest.mark.parametrize("about, word, first, last", [
    ("block", "cut", 5, None), ("block", "cut", 60, None), ("ill", "flu", 2, 0), ("away", "Goa", -3, -9), ("race", "10k", -20, -20),
    ("routine", "night shifts", 30, None)])
def test_what_is_going_on_or_to_come_stands_before_the_figures(site, question, about, word, first, last):  # noqa: F811
    event(site[1], about, word, first, last)
    out = ask(site, question)
    assert word in out["going_on"][0] and [*out].index("going_on") < [*out].index("results")


def test_what_is_over_is_not_going_on_and_a_broad_question_still_starts_as_it_did(site):  # noqa: F811
    before = [*ask(site, "How am I doing?")]
    event(site[1], "ill", "flu", 9, 4)
    assert "going_on" not in ask(site, "What should I eat tonight?")
    event(site[1], "block", "cut", 5)
    out = ask(site, "How am I doing?")
    assert [name for name in out if name != "going_on"] == before and "cut" in said(out["going_on"])


def test_what_they_never_want_brought_up_is_not_going_on_either(site):  # noqa: F811
    event(site[1], "block", "weight", 5)
    note(site[1], "Never bring up my weight", "limit", ["weight"], unsaid=["weight"])
    assert "going_on" not in ask(site, "Should I squat tomorrow?")


def test_the_list_names_every_kind_of_event():
    line = next(line for line in short_list.WRITE_LOG.splitlines() if line.startswith("event:"))
    assert all(kind.name in line for kind in shapes.of(shapes.EVENT))
