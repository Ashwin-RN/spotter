"""2 names the person says are 1 pill: the times logged before that have no figure take what 1 of it holds, as they do when its label comes
late, and the times after it hold it whichever name the label came with. Every name and figure is made up, over the app's own MCP
endpoint. No network; in-process clients only."""
from datetime import timedelta

import pytest

from app import formatting
from app.thing_store import Tally, Thing
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

PILL, TAB = "Zorb pill", "Zorb tab"


@pytest.fixture
def edit(send):  # noqa: F811
    def one(name: str, **details) -> dict:
        at = thing(send, name)
        return send("edit_entry", kind="thing", entry_id=at.id, revision=at.revision, details=details)
    return one


@pytest.fixture
def undo(send):  # noqa: F811
    def one(name: str) -> dict:
        at = thing(send, name)
        return send("restore_entry", kind="thing", entry_id=at.id, revision=at.revision, undo_edit=True)
    return one


def thing(send, name: str) -> Thing:  # noqa: F811
    return next(each for each in every(Thing, send.uid) if (each.name, each.sort) == (name, "own"))


def held(send, entry: dict) -> list:  # noqa: F811
    return [one[0] for one in total(send.uid, entry["id"])]


def day(send, entry: dict) -> str:  # noqa: F811
    on = next(row.date for row in every(Tally, send.uid) if row.id == entry["id"])
    return formatting.day(on, on)


@pytest.mark.parametrize("said", [None, "none"])
def test_a_join_fills_the_earlier_times_with_no_figure(send, take, edit, said):  # noqa: F811
    first = ok(take(PILL, 2, holds=holds(100)))
    bare = ok(take(TAB, 3, **({"holds": holds(None, source="none")} if said else {})))
    out = ok(edit(TAB, same_as=PILL))
    assert held(send, bare) == [300] and held(send, first) == [200]
    assert out["note"] == f"1 × Zorb pill holds 100 mg of Zorbium. 1 logged before, on {day(send, bare)}, now has it too. Tell them."
    assert [row.revision for row in every(Tally, send.uid)] == [1, 2]  # with a version, so it can be undone
    assert held(send, ok(take(TAB, 4))) == [400]


def test_the_label_may_have_come_with_either_name(send, take, edit):  # noqa: F811
    bare, first = ok(take(PILL, 2)), ok(take(TAB, 3, holds=holds(100)))
    out = ok(edit(TAB, same_as=PILL))
    assert held(send, bare) == [200] and held(send, first) == [300] and f"1 logged before, on {day(send, bare)}, now has it too. Tell them." in out["note"]
    assert held(send, ok(take(PILL, 1))) == [100] and held(send, ok(take(TAB, 5))) == [500]


def test_a_figure_that_is_there_stays_and_the_name_they_are_read_as_goes_first(send, take, edit):  # noqa: F811
    first, other = ok(take(PILL, 1, holds=holds(100))), ok(take(TAB, 1, holds=holds(250)))
    unknown = ok(take(PILL, 2, holds=holds(None, source="none")))  # said of this time alone, when 1 of it was known
    out = ok(edit(TAB, same_as=PILL))
    assert [held(send, each) for each in (first, other, unknown)] == [[100], [250], [None]]
    assert out["note"] == "1 logged before now keeps the amount from then."
    assert held(send, ok(take(TAB, 3))) == [300]


def test_a_separation_keeps_what_was_filled_and_says_so(send, take, edit, undo):  # noqa: F811
    ok(take(PILL, 1, holds=holds(100)))
    bare = ok(take(TAB, 3))
    ok(edit(TAB, same_as=PILL))
    out = ok(edit(TAB, same_as=""))
    assert held(send, bare) == [300] and out["note"] == "1 logged before now keeps the amount from then."
    later = ok(take(TAB, 2))
    assert held(send, later) == []
    back = ok(undo(TAB))  # joined again, so what was logged in between takes it
    assert held(send, later) == [200]
    assert back["note"] == f"1 × Zorb pill holds 100 mg of Zorbium. 1 logged before, on {day(send, later)}, now has it too. Tell them."


def test_a_join_and_a_label_in_1_call_fill_each_time_once(send, take, edit):  # noqa: F811
    first = ok(take(PILL, 1, holds=holds(100)))
    bare = ok(take(TAB, 3))
    out = ok(edit(TAB, same_as=PILL, holds=holds(5, name="Quell")))
    # they are 1 pill now, so the Quell on the label of one is in the other too
    assert sorted(held(send, bare)) == [15, 300] and sorted(held(send, first)) == [5, 100]
    assert out["note"].startswith(f"2 logged before, on {day(send, bare)}, now have it too. Tell them.") and [row.revision for row in every(Tally, send.uid)] == [2, 2]


@pytest.mark.parametrize("back", [(2, 0), (4, 2, 0), (9, 7, 5, 3, 1), (3, 3, 1)])
def test_the_days_that_a_fill_changed_are_said(send, take, edit, back):  # noqa: F811
    ok(take(PILL, 1, holds=holds(100)))
    today = every(Tally, send.uid)[0].date
    for count, ago in enumerate(back, 1):
        ok(take(TAB, count, more={"date": (today - timedelta(ago)).isoformat()}))
    days = [formatting.day(today - timedelta(ago), today) for ago in dict.fromkeys(back)]
    on = f"{days[0]} to {days[-1]}" if len(days) > 4 else f"{', '.join(days[:-1])} and {days[-1]}"
    assert ok(edit(TAB, same_as=PILL))["note"].endswith(f"{len(back)} logged before, on {on}, now have it too. Tell them.")


def test_a_join_that_would_fill_too_much_to_keep_writes_nothing(send, take, edit):  # noqa: F811
    ok(take(PILL, 1, holds=holds(1e14)))
    bare = ok(take(TAB, 1e6))
    assert edit(TAB, same_as=PILL)["error"] == "out_of_range"
    assert held(send, bare) == [] and thing(send, TAB).same_as is None and thing(send, TAB).revision == 1


def test_a_change_of_the_count_goes_by_what_1_of_it_holds_under_either_name(send, take, edit):  # noqa: F811
    ok(take(PILL, 1))
    row = ok(take(TAB, 2, holds=holds(100, source="said")))
    ok(edit(TAB, same_as=PILL))
    ok(send("edit_entry", kind="taken", entry_id=row["id"], revision=1, details={"count": 3}))
    assert held(send, row) == [300]
