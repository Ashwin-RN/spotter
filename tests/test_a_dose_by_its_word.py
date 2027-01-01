"""What a person ends up with where a dose is counted in a unit, by another word, or changed from one to the other. A count is an amount
only of the thing itself, a figure that was sent is never lost, and what 1 holds goes to the entries by its own word. Every name and
figure is made up. No network; in-process clients only."""
import pytest

from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tests.test_what_one_holds import figures  # noqa: F401 - a fixture
from app.thing_store import Tally, Thing

BEFORE = {"date": "yesterday"}


def called(send, name="Zorbium") -> Thing:  # noqa: F811
    return next(one for one in every(Thing, send.uid) if (one.sort, one.name) == ("own", name))


@pytest.fixture
def edit(send):  # noqa: F811
    """edit(an answer, **details): the same entry changed. of(name, **details): the thing."""
    def entry(out, **details):
        at = next(row for row in every(Tally, send.uid) if row.id == out["id"])
        return send("edit_entry", kind="taken", entry_id=at.id, revision=at.revision, details=details)

    def of(name, **details):
        thing = called(send, name)
        return send("edit_entry", kind="thing", entry_id=thing.id, revision=thing.revision, details=details)
    entry.of = of
    return entry


def undone(send, name="Zorbium"):  # noqa: F811
    thing = called(send, name)
    return ok(send("restore_entry", kind="thing", entry_id=thing.id, revision=thing.revision, undo_edit=True))


@pytest.mark.parametrize("name", ["Coffee", "Zorbium glycinate"])
def test_a_weight_of_what_only_holds_it_is_not_known_and_is_asked(take, figures, name):  # noqa: F811
    ok(take(name, 1, form="cup", holds=holds(95)))
    out = ok(take(name, 15, form="g", more=BEFORE))
    assert figures(out) == [None] and "is not known. Ask once" in out["note"]


@pytest.mark.parametrize("name, count, word, sent, is_", [
    ("Electrolyte mix", 5, "g", 1500, 1500), ("Zorbium glycinate", 2000, "mg", 200, 200), ("Zorb pill", 1.1, "mg", 1.1, 1.1),
    ("Zorbium", 400, "mg", 200, 400), ("Zorbium", 200, "mg", 400, 200)])
def test_a_figure_1_unit_cannot_hold_is_of_all_of_it_and_the_thing_itself_goes_by_its_count(send, take, figures, name, count, word, sent, is_):  # noqa: F811
    assert figures(ok(take(name, count, form=word, holds=holds(sent)))) == [is_] and called(send, name).unit is None


def test_of_all_of_it_the_thing_learns_nothing_for_1(take, figures):  # noqa: F811
    first = ok(take("Electrolyte mix", 5, form="g", holds=holds(1500)))
    assert "1,500 mg per 5" in first["summary"]
    assert figures(ok(take("Electrolyte mix", 2, form="scoop"))) == figures(ok(take("Electrolyte mix", 10, form="g"))) == [None]


def test_more_than_all_of_it_is_refused_and_says_why(send, take):  # noqa: F811
    out = take("Electrolyte mix", 1, form="g", holds=holds(1500))
    assert out["error"] == "out_of_range" and "1,500 mg' is more than the 1 g" in out["message"] and not every(Tally, send.uid)


def test_a_known_strength_goes_over_to_a_unit_of_the_same_kind(take, edit, figures):  # noqa: F811
    first = ok(take("Zorb powder", 5, form="g", holds=holds(0.9, "g")))
    assert figures(ok(take("Zorb powder", 5000, form="mg", more=BEFORE))) == [4.5]
    ok(edit(first, form="mg", count=2000))
    assert figures(first) == [1.8]


def test_a_figure_of_its_own_goes_over_too(take, edit, figures):  # noqa: F811
    mix = ok(take("Electrolyte mix", 5, form="g", holds=holds(1500)))
    ok(edit(mix, form="mg", count=10000))
    assert figures(mix) == [3000]
    ok(edit(mix, form="scoop", count=2))  # what a scoop holds nobody has said
    assert figures(mix) == [None]


def test_a_figure_sent_with_an_edit_goes_by_the_new_count_and_word(take, edit, figures):  # noqa: F811
    ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    one, two = ok(take("Zorbium", 200, form="mg", more=BEFORE)), ok(take("Zorbium", 1, form="tablet", more={"date": "2 days ago"}))
    ok(edit(one, count=2, form="tablet", holds=holds(200)))
    ok(edit(two, count=200, form="mg", holds=holds(200)))
    assert (figures(one), figures(two)) == ([400], [200])


def test_a_tablet_changed_to_milligrams_goes_by_the_count_whatever_the_label_says_since(take, edit, figures):  # noqa: F811
    one = ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    ok(edit.of("Zorbium", holds=holds(100)))
    ok(edit(one, count=300, form="mg"))
    assert figures(one) == [300]


def test_an_entry_with_no_figure_takes_what_its_new_word_holds(take, edit, figures):  # noqa: F811
    one = ok(take("Zorbium", 2, form="capsule"))
    ok(take("Zorbium", 1, form="tablet", holds=holds(200), more=BEFORE))
    assert figures(one) == []
    ok(edit(one, form="tablet"))
    assert figures(one) == [400]


def test_one_is_counts_where_the_figure_is_of_all_of_it(take, figures):  # noqa: F811
    ok(take("Quell drops", 1, form="drop", holds=holds(100, "IU")))
    assert figures(ok(take("Zorb pill", 10, form="mcg", holds=[{**holds(10, "mcg")[0], "one_is": 40}]))) == [400]


def test_a_unit_is_no_word_for_1_by_any_way_in(send, take, edit, figures):  # noqa: F811
    tablet = ok(take("Zorbium", 1, form="tablet"))
    milligrams = ok(take("Zorbium", 200, form="mg", more=BEFORE))
    assert called(send).unit == "tablet"
    ok(take("Zorbium", holds=holds(500, "mcg", "Vexa B")))
    assert (figures(tablet), figures(milligrams), called(send).unit) == ([500], [], "tablet")
    ok(take("Zorbium", holds=holds(200)))
    for refused in (take("Zorbium", form="mg", holds=holds(200)), edit.of("Zorbium", form="mg")):
        assert refused["error"] == "out_of_range" and called(send).unit == "tablet"
    assert figures(ok(take("Zorbium", 300, form="mg")))[-1] == 300


def test_milligrams_logged_first_are_no_word_for_1(send, take, figures):  # noqa: F811
    first = ok(take("Zorbium", 200, form="mg"))
    assert figures(ok(take("Zorbium", 300, form="mg", holds=holds(300), more=BEFORE))) == [300]
    assert figures(first) == [] and called(send).unit is None


def test_a_label_is_not_for_1_of_a_unit_that_was_only_set_as_the_word(send, take, edit, figures):  # noqa: F811
    ok(take("Zorb pill", 2))
    ok(edit.of("Zorb pill", form="mg"))
    ok(take("Zorb pill", holds=holds(500, "mcg")))
    assert called(send, "Zorb pill").unit is None and figures(ok(take("Zorb pill", 200, form="mg", more=BEFORE))) == [None]


def test_a_join_fills_by_the_word_it_brought(take, edit, figures):  # noqa: F811
    ok(take("Zorb pill", 1, form="tablet", holds=holds(200)))
    two, other = ok(take("Zorb pill", 2, form="capsule", more=BEFORE)), ok(take("Zorb pill", 2, form="scoop", more=BEFORE))
    ok(take("Quell pill", 1, form="capsule", holds=holds(50)))
    ok(edit.of("Quell pill", same_as="Zorb pill"))
    assert (figures(two), figures(other)) == ([100], [None])


def test_an_undo_of_a_label_for_another_word_fills_by_the_word_that_is_back(send, take, figures):  # noqa: F811
    ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    ok(take("Zorbium", form="capsule", holds=holds(50)))
    tablets = ok(take("Zorbium", 2, form="tablet", more=BEFORE))
    assert figures(tablets) == [None]
    undone(send)
    assert figures(tablets) == [400]


def test_another_word_for_the_thing_fills_the_entries_by_it(take, edit, figures):  # noqa: F811
    tablet = ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    capsules = ok(take("Zorbium", 2, form="capsule", more=BEFORE))
    ok(edit.of("Zorbium", form="capsule"))
    assert (figures(tablet), figures(capsules)) == ([200], [400])


def test_1_call_keeps_1_version_and_its_undo_takes_all_of_it_back(send, take):  # noqa: F811
    ok(take("Zorbium", 2))
    was = called(send)
    ok(take("Zorbium", form="tablet", holds=holds(100)))
    assert (called(send).unit, called(send).revision) == ("tablet", was.revision + 1)
    undone(send)
    assert called(send).unit is None
    assert total(send.uid, ok(take("Zorbium", 3, more=BEFORE))["id"]) in ([], [(None, "none")])
