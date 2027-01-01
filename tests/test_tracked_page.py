"""The page "What you track", /tracked (app/tracked_web.py): it prints what app/services/tracking.py gives, and draws each of the 4
kinds of day. Every name and figure is made up. No network; in-process clients only."""
import re

import pytest

from app import drawn, formatting
from app.services import set_goal, taken as taken_log
from tests.signed_in import text
from tests.test_a_pill_on_a_card import one, taken
from tests.test_cards import ago, chat, food, weigh  # noqa: F401 - chat is a fixture
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_signed_in_look import main_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import of, track


def page(chat) -> str:
    return page_of(chat.client, "/tracked")


def said(chat) -> list[str]:
    """What each strip says to somebody who hears the page."""
    return re.findall(r'class="strip".*?<desc>(.*?)</desc>', page(chat))


def names(chat) -> list[str]:
    return [text(one_) for one_ in main_of(page(chat)).find_all("h2")]


def test_the_page_lists_what_they_track_and_nothing_of_another_person(chat, make_user):
    track(chat)
    chat.send(**taken("Zorb pill", holds=[one("Zorbium", 100)]))
    other = make_user(time_zone="UTC").id
    ok(taken_log.log(other, {"name": "Quell pill", "count": 1, "holds": [one("Quellium", 5)], "date": ago(0)}, "web"))
    assert names(chat) == ["Zorbium"] == [row.name for row in of(chat.uid).shown]
    assert "Quell" not in page(chat)
    words = text(main_of(page(chat)))
    assert "100\u00a0mg</b>" in page(chat) and "Today 100 mg" in words and "Pills only" in words and "To change any of this, tell your AI." in words


def test_the_page_with_nothing_in_it_says_what_to_do(chat):
    assert text(main_of(page(chat))).startswith("Progress What you track Nothing yet. Tell your AI what you want to track.")


def test_the_page_only_shows(chat):
    track(chat)
    main = main_of(page(chat))
    assert not main.find_all("form") and not main.find_all("button")


@pytest.mark.parametrize("sent, heard", [
    ([one("Zorbium", 25)], "25 mg"), ([one("Zorbium", None)], "not known"), (None, "nothing logged"),
], ids=["known", "not known", "nothing"])
def test_each_day_of_the_strip_is_read_out(chat, sent, heard):
    track(chat)
    if sent:
        chat.send(**taken("Zorb pill", holds=sent, n=1))
    [strip] = said(chat)
    each = strip.split(". ")
    assert len(each) == 7 and each[5] == f"{formatting.day(ago(1), DAY)}: {heard}" and each[6].endswith("nothing logged")


def test_a_day_that_is_not_all_known_is_read_out_with_how_much(chat):
    track(chat)
    chat.send(**taken("Zorb pill", holds=[one("Zorbium", 25)]))
    chat.send(**taken("Quell", holds=[one("Zorbium", None)]))
    assert said(chat)[0].endswith(": 25 mg, 1 of 2 not known")


def test_a_target_for_a_week_is_read_out_first_and_only_its_days_are_drawn(chat):
    track(chat, "Yorbine", unit="units")
    ok(set_goal(chat.uid, {"amount_of": "Yorbine", "high": "14 units a week"}, "claude"))
    chat.send(**taken("Yorb", holds=[one("Yorbine", 13.5, "units")]))
    [strip] = said(chat)
    assert strip.startswith("This week 13.5 of 14 units. ") and strip.count(": ") == DAY.weekday() + 1
    words = text(main_of(page(chat)))
    assert "This week 13.5 units" in words and "At most 14 units a week" in words


def test_a_figure_says_which_day_it_is_of(chat):
    chat.send(**weigh(80, n=2))
    assert f"{formatting.weekday(ago(2))} 80 kg" in text(main_of(page(chat)))


def test_a_reading_older_than_the_7_days_has_its_date(chat):
    chat.send(**weigh(80, n=20))
    assert f"{formatting.on_day(ago(20), DAY)} 80 kg" in text(main_of(page(chat)))


def test_what_is_kept_and_not_tracked_is_counted_and_named(chat):
    track(chat, "Zorbium", False), track(chat, "<b>Quell</b>", False)
    [box] = [row for row in main_of(page(chat)).find_all("details") if "Kept" in text(row)]
    assert text(box) == "Kept, not shown 2Zorbium, <b>Quell</b>"


def heights(markup: str, kind: str = "full") -> list[float]:
    return [float(y) for y in re.findall(rf'class="{kind}" d="M[\d.]+ \d+V([\d.]+)', markup)]


@pytest.mark.parametrize("values, aim", [((2250, 2500), 2300), ((299, 301), 300), ((1, 900), 10)])
def test_a_block_is_over_the_line_of_a_limit_only_where_it_is_past_it(values, aim):
    svg = str(drawn.strip([(n, v, True, False) for n, v in enumerate(values)], "a", "b", aim=aim, limit=True))
    line = float(re.search(r'class="aim" d="M0 ([\d.]+)H', svg)[1])
    under, over = heights(svg)
    assert under >= line and over <= line - 7 and "past" in svg


def test_a_number_to_reach_is_never_cut_into_stripes_and_what_is_left_of_today_is_an_outline():
    past = str(drawn.strip([(6, 500, True, False)], "a", "b", aim=400))
    left = str(drawn.strip([(6, 100, True, False)], "a", "b", aim=400))
    assert "past" not in past and "to-go" not in past and "to-go" in left


def test_at_most_0_draws_what_there_is_as_past_it():
    svg = str(drawn.strip([(5, 0, True, False), (6, 2, True, False)], "a", "b", aim=0, limit=True))
    assert svg.count('class="past"') == 1 and "to-go" not in svg
    assert "past" in str(drawn.strip([], "a", "b", week=(3, 0, False), limit=True)) and "past" not in str(drawn.strip([], "a", "b", week=(0, 0, False)))


def row_on_progress(chat) -> tuple[str, str]:
    """(what the row says, where it leads): the last link of Progress' own part."""
    links_ = main_of(page_of(chat.client, "/progress")).find_all("a")
    return text(links_[-1]), links_[-1].attrs["href"]


@pytest.mark.parametrize("things_", [0, 1, 3])
def test_the_number_on_progress_is_the_number_of_rows(chat, things_):
    for n in range(things_):
        track(chat, f"Zorbium {'abc'[n]}")
    track(chat, "Quell", follow=False)  # kept, and not a row
    assert row_on_progress(chat) == (f"What you track {things_ or ''}".strip(), "/tracked") and len(names(chat)) == things_


def test_the_row_is_the_last_on_a_progress_with_graphs_too(chat):
    chat.send(**weigh(80))
    chat.send(**food(("Stew", 300, {"protein_g": 20})))
    assert "Body weight" in page_of(chat.client, "/progress")
    assert row_on_progress(chat) == (f"What you track {len(names(chat))}", "/tracked") and len(names(chat)) == 3
