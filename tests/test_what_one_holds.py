"""What one of a thing holds belongs to the word it was said for: 1 tablet holds 200 mg, and 200 mg of it are 200 mg, and how much 1 capsule
holds nobody has said. Every name and figure is made up. No network; in-process clients only."""
import pytest

from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from app.thing_store import Tally, Thing


@pytest.fixture
def figures(send):  # noqa: F811
    """figures(answer): the figure of each thing that an entry holds."""
    return lambda out: [row[0] for row in total(send.uid, out["id"])]


def own(send) -> Thing:  # noqa: F811
    return next(one for one in every(Thing, send.uid) if one.sort == "own")


@pytest.fixture
def tablet(take):  # noqa: F811
    return ok(take("Zorbium", 1, form="tablet", holds=holds(200)))


@pytest.mark.parametrize("count, word, is_", [(200, "mg", 200), (0.2, "g", 200), (400, "milligrams", 400), (2, "tablets", 400)])
def test_a_count_in_the_amount_s_own_unit_is_that_amount(send, take, tablet, figures, count, word, is_):  # noqa: F811
    out = ok(take("Zorbium", count, form=word, more={"date": "yesterday"}))
    assert out["summary"].endswith("400 mg of Zorbium (200 mg for 1)." if word == "tablets" else f"{is_} mg of Zorbium.")
    assert figures(out) == [is_] and own(send).unit == "tablet" and figures(tablet) == [200]
    assert figures(ok(take("Zorbium", 3))) == [600]  # with no word, it is the thing's own


def test_by_another_word_it_is_not_known_and_the_answer_says_so(send, take, tablet, figures):  # noqa: F811
    out = ok(take("Zorbium", 2, form="capsule", more={"date": "yesterday"}))
    assert figures(out) == [None] and out["entry"]["form"] == "capsule" and own(send).unit == "tablet"
    assert "How much Zorbium 1 × capsule holds is not known. Ask once" in out["note"] and "form capsule" in out["note"]
    assert "still not known" in ok(take("Zorbium", 3, form="capsule"))["note"]


def test_what_one_capsule_holds_is_said_then_and_no_tablet_moves(send, take, tablet, figures):  # noqa: F811
    capsules = ok(take("Zorbium", 2, form="capsule", more={"date": "yesterday"}))
    milligrams = ok(take("Zorbium", 300, form="mg", more={"date": "yesterday"}))
    said = ok(take("Zorbium", form="capsule", holds=holds(50)))
    assert said["kind"] == "thing" and "1 logged before" in said["summary"] + said.get("note", "")
    assert [figures(one) for one in (tablet, capsules, milligrams)] == [[200], [100], [300]] and own(send).unit == "capsule"
    assert figures(ok(take("Zorbium", 1, form="tablet", more={"date": "yesterday"}))) == [None]
    back = send("restore_entry", kind="thing", entry_id=said["id"], revision=own(send).revision, undo_edit=True)
    assert "error" not in back and own(send).unit == "tablet" and figures(ok(take("Zorbium", 5))) == [1000]


def test_a_figure_sent_with_a_count_by_another_word_is_of_that_time_alone(send, take, tablet, figures):  # noqa: F811
    assert figures(ok(take("Zorbium", 2, form="capsule", holds=[*holds(50), *holds(5, name="Quell")]))) == [50 * 2, 10]
    assert own(send).unit == "tablet" and figures(tablet) == [200] and figures(ok(take("Zorbium", 3))) == [600]


def test_a_figure_that_came_later_goes_to_the_entries_by_its_own_word(send, take, figures):  # noqa: F811
    unknown = holds(None, source="none")
    capsule = ok(take("Zorbium", 2, form="capsule", holds=unknown))
    tablet = ok(take("Zorbium", 2, form="tablet"))
    ok(take("Zorbium", holds=holds(200)))  # for 1 tablet, the last word they used
    assert (figures(capsule), figures(tablet)) == ([None], [400])


def test_200_mg_sent_with_200_mg_is_no_40000(send, take, figures):  # noqa: F811
    first = ok(take("Zorbium", 200, form="mg", holds=holds(200)))
    assert figures(first) == [200] and own(send).unit is None
    assert figures(ok(take("Zorbium", 300, form="mg"))) == [300]
    assert figures(ok(take("Zorbium", 2, form="tablet"))) == [400]


def test_what_one_holds_never_goes_to_milligrams_logged_before(send, take, figures):  # noqa: F811
    first = ok(take("Zorbium", 200, form="mg"))
    ok(take("Zorbium", holds=holds(150)))
    assert figures(first) == [] and figures(ok(take("Zorbium", 2, form="tablet"))) == [300]


def test_a_powder_whose_gram_holds_less_than_a_gram_goes_by_the_gram(take, figures):  # noqa: F811
    assert figures(ok(take("Zorb powder", 5, form="g", holds=holds(0.9, "g")))) == [4.5]
    assert figures(ok(take("Zorb powder", 10, form="g"))) == [9]


def test_of_several_only_the_one_it_is_named_for_is_known_by_its_unit(take, figures):  # noqa: F811
    ok(take("Zorbium", 1, form="tablet", holds=[*holds(200), *holds(5, name="Quell")]))
    assert figures(ok(take("Zorbium", 300, form="mg"))) == [300, None]


def test_another_word_on_an_entry_works_it_out_by_the_same_rule(send, take, tablet, figures):  # noqa: F811
    at = {"kind": "taken", "entry_id": tablet["id"]}
    edit = lambda **details: ok(send("edit_entry", **at, revision=every(Tally, send.uid)[0].revision, details=details))  # noqa: E731
    edit(form="capsule")
    assert figures(tablet) == [None]
    edit(form="mg", count=300)
    assert figures(tablet) == [300]
    edit(count=150)
    assert figures(tablet) == [150]
    edit(form="tablet", count=2)
    assert figures(tablet) == [400]


def test_an_own_figure_of_an_entry_stays_when_its_word_changes(send, take, tablet, figures):  # noqa: F811
    out = ok(take("Zorbium", 2, holds=holds(70), more={"date": "yesterday"}))
    ok(send("edit_entry", kind="taken", entry_id=out["id"], revision=1, details={"form": "capsule"}))
    assert figures(out) == [140]


def test_sent_again_it_is_the_same_one(take, tablet):  # noqa: F811
    first = ok(take("Zorbium", 200, form="mg"))
    assert ok(take("Zorbium", 200, form="mg"))["duplicate"] is True and ok(take("Zorbium", 1))["id"] == tablet["id"] != first["id"]


def test_a_call_that_was_logged_already_leaves_the_thing_as_it_is(send, take):  # noqa: F811
    """Its word for 1 is a unit, and the same time came before with no word."""
    ok(take("Zorbium", 200))
    thing = every(Thing, send.uid)[0]
    ok(send("edit_entry", kind="thing", entry_id=thing.id, revision=thing.revision, details={"form": "mg"}))
    was = next(one for one in every(Thing, send.uid) if one.id == thing.id)
    out = ok(take("Zorbium", 200, holds=holds(200)))
    now = next(one for one in every(Thing, send.uid) if one.id == thing.id)
    assert out["duplicate"] is True and (now.unit, now.revision) == (was.unit, was.revision) == ("mg", was.revision)
