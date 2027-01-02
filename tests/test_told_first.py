"""What a person told Spotter about a thing stands before the figures of an answer on it, whatever kind of note it was kept as; an
account that sends no notes is told of as that; and a score or a test is logged as the list says it."""
import pytest

from app import shapes, short_list
from app.services import happened
from tests.test_one_read import ask, note, said, signed_in, site  # noqa: F401 - fixtures
from tests.test_rebirth_memory import choose, ok, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NOT_SENT = "This account does not let an assistant read notes"


@pytest.mark.parametrize("words, about, question", [
    ("Vegetarian", "food", "What should I eat tonight?"), ("Nuts put me in hospital once", "food", "Any idea for a snack to eat?"),
    ("I train at home with one kettlebell", "squat", "How do I get my squat up?"), ("I work nights", "sleep", "How is my sleep?")])
@pytest.mark.parametrize("kind", ["fact", "limit", "trying"])
def test_a_note_on_the_subject_comes_before_every_figure(site, words, about, question, kind):  # noqa: F811
    note(site[1], words, kind, [about])
    out = ask(site, question)
    fields = [*out]
    [where] = [name for name in ("limits", "notes") if words in said(out.get(name, ""))]
    assert fields.index(where) < fields.index("results") and words in out[where][0]


@pytest.mark.parametrize("keep", [True, False])
def test_notes_that_are_not_sent_are_told_of_the_same_whatever_is_kept(site, keep):  # noqa: F811
    uid = site[1]
    assert NOT_SENT not in said(ask(site, "What did I tell you about my knee?"))
    choose(uid, keep, False)
    bare = ask(site, "What did I tell you about my knee?")
    assert bare["notes_off"].startswith(NOT_SENT) and "Settings" in bare["notes_off"] and "notes" not in bare
    choose(uid, True, True)
    note(uid, "Left knee sore on stairs", "limit", ["knee"])
    assert "stairs" in said(ask(site, "What did I tell you about my knee?"))
    choose(uid, keep, False)
    assert ask(site, "What did I tell you about my knee?") == bare


def test_the_list_names_every_score_and_a_test_goes_in_by_its_own_name(site):  # noqa: F811
    line = next(line for line in short_list.WRITE_LOG.splitlines() if line.startswith("number:"))
    assert all(kind.name in line for kind in shapes.of(shapes.NUMBER) if kind.top)
    kept = ok(happened.log(site[1], "number", {"about": "grip", "value": 48, "unit": "kg"}, "claude"))
    assert "grip 48 kg" in kept["summary"]
