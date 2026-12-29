"""The public pages' own facts, against the code they speak of: each number, each promise of time, the files Spotter reads, and
that no answer is folded away. The frame, the links and the text rules of these pages are in test_site.py."""
import html
import re
from datetime import timedelta

import pytest

from app import agent_text, calllog, metrics, site, site_apps, web
from app.services import body, entries

from .test_pages_text import parse
from .test_web import client, plain_words, seam, web_client  # noqa: F401 - fixtures

PAGES = [path for path, _ in site.PAGES]


def said(client, path):
    return plain_words(client.get(path).text)


def test_each_number_of_the_pages_is_the_codes_own():
    assert web.PAGE_NUMBERS == {
        "epley_min": 1, "epley_max": metrics.EPLEY_MAX_REPS, "pace_days": body.PACE_DAYS, "pace_weeks": body.PACE_WEEKS,
        "maintenance_days": metrics.MAINTENANCE_DAYS, "maintenance_logged": metrics.MAINTENANCE_MIN_LOGGED,
        "maintenance_weeks": metrics.MAINTENANCE_DAYS // 7, "undo_days": calllog.VERSION_DAYS}
    assert metrics.MAINTENANCE_DAYS % 7 == 0


def test_the_epley_line_holds_at_both_ends():
    low, high = web.PAGE_NUMBERS["epley_min"], web.PAGE_NUMBERS["epley_max"]
    assert metrics.epley(100, low - 1) is None and metrics.epley(100, high + 1) is None
    assert metrics.epley(100, low) == 100 and metrics.epley(100, high) == 133.33


def test_every_number_of_a_page_is_drawn_and_none_is_typed():
    for name in ("food_photos.html", "what_it_can_do.html"):
        source = (web.HERE / "templates" / name).read_text(encoding="utf-8")
        assert not re.search(r"\{\{ numbers\.\w+ \}\}", source), name  # each through show("count")
    both = "".join((web.HERE / "templates" / name).read_text(encoding="utf-8") for name in ("food_photos.html", "what_it_can_do.html"))
    assert all(f'{{{{ numbers.{name}|show("count") }}}}' in both for name in web.PAGE_NUMBERS)


def test_what_an_ai_deletes_by_itself_is_what_it_logged_in_the_last_hour(client):
    assert entries.JUST_LOGGED == timedelta(hours=1)
    assert "It can delete what it logged in the last hour." in said(client, "/faq")


@pytest.mark.parametrize("path", PAGES)
def test_no_public_page_folds_its_words_away(client, path):
    assert not parse(client.get(path).text).find_all("details")


def test_each_app_has_a_place_of_its_own_on_set_up_and_its_makers_guide(client):
    page = client.get("/setup").text
    dom = parse(page)
    ids = [n.attrs["id"] for n in dom.iter() if "id" in n.attrs]
    named = [a.attrs["href"] for nav in dom.find_all("nav", "names") for a in nav.find_all("a")]
    assert named == [f"#{app['key']}" for app in site_apps.APPS] + ["#other", "#terminal"]
    assert all(ids.count(place[1:]) == 1 for place in named)
    assert all(f'href="{html.escape(app["guide"][1])}"' in page for app in site_apps.APPS)
    assert f"Last checked: {site_apps.LAST_CHECKED.day} {site_apps.LAST_CHECKED:%B %Y}" in plain_words(page)


def test_the_rule_to_paste_stands_whole_where_its_address_points(client):
    [place] = [n for n in parse(client.get("/setup").text).iter() if n.attrs.get("id") == "forgets"]
    [rule] = [n for n in place.iter() if n.attrs.get("id") == "paste-rule"]
    assert rule.tag == "code" and rule.text() == agent_text.PASTE_RULE


def test_an_address_said_in_a_step_is_a_link_and_nothing_else_in_it_is_markup():
    assert site.linked("Open grok.com/connectors.") == (
        'Open <a href="https://grok.com/connectors" target="_blank" rel="noreferrer">grok.com/connectors</a>.')
    assert site.linked('Press "<b>Add</b>". Then stop.') == "Press &#34;&lt;b&gt;Add&lt;/b&gt;&#34;. Then stop."
