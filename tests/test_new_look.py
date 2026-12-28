"""The new look, slice 1 (docs/contracts/new-look-slice-1.md, section 7): the font files served from /static with
the page policy, the head's day and night metas on every page, and the chart width table at least as wide as Plex
Sans draws. The stylesheet's own checks are in tests/test_css.py."""

import re

import pytest

from app import charts, web

from .test_charts import EMS, WIDE_EMS
from .test_css import FONTS, FONTS_DIR, NIGHT_TOKENS, OFL_FILES, TOKENS
from .test_page_rules import sweep
from .test_pages_text import ERROR_PAGES, render_error_page
from .test_web import CSP, client, seam, web_client  # noqa: F401 - fixtures


# ---------------------------------------------------------------- the fonts

@pytest.mark.parametrize("name", sorted(f"{n}.woff2" for n in FONTS) + sorted(OFL_FILES))
def test_each_font_file_and_its_licence_answers_from_static(client, name):
    r = client.get(f"/static/site/fonts/{name}")
    assert r.status_code == 200, name
    assert r.content == (FONTS_DIR / name).read_bytes()
    assert r.headers["content-security-policy"] == CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == web.STATIC_CACHE


def test_the_policy_lets_the_page_load_its_own_fonts_and_no_others():
    policy = web.PAGE_HEADERS["Content-Security-Policy"]
    assert policy == CSP
    assert [d.strip() for d in policy.split(";") if d.strip().startswith("font-src")] == ["font-src 'self'"]


# ---------------------------------------------------------------- the head, day and night

# The three metas of section 4, in this order: the colour scheme, then the day bar colour, then the night one.
THEME = ['<meta name="color-scheme" content="light dark">',
         '<meta name="theme-color" content="#fff3dc" media="(prefers-color-scheme: light)">',
         '<meta name="theme-color" content="#101010" media="(prefers-color-scheme: dark)">']
_THEME_META = re.compile(r'<meta name="(?:color-scheme|theme-color)"[^>]*>')


# The public pages' frame is dark by day and by night (2026-12-27): one scheme, one bar colour. So are the 4 pages behind
# the tabs (2026-12-28), each also as the answer to a form of its own sent back with its error, and no other page.
ALWAYS_DARK = ("/day/{date}", "/progress", "/goals", "/settings",
               "/day/{date}/food", "/day/{date}/cardio", "/day/{date}/weigh-in", "/day/{date}/measurement",
               "/settings/targets", "/settings/claude-can")
PUBLIC_THEME = ['<meta name="color-scheme" content="dark">', '<meta name="theme-color" content="#07080b">']


def theme_of(markup: str) -> list[str]:
    return PUBLIC_THEME if re.search(r'href="/static/site/(?:base|signed-in)\.css\?v=', markup) else THEME


def theme_metas(markup: str) -> list[str]:
    head, found, _ = markup.partition("</head>")
    assert found, "no head"
    return _THEME_META.findall(head)


def test_each_bar_colour_is_its_schemes_page_colour():
    assert f'content="{TOKENS["--bg"]}"' in THEME[1] and f'content="{NIGHT_TOKENS["--bg"]}"' in THEME[2]


def test_every_page_carries_the_day_and_night_metas_in_order(client, monkeypatch):
    """Every page one sweep reads on the account with the most pages: / and /hi signed out and in, every GET page,
    the 404s, the 403s and each form sent back with its error."""
    monkeypatch.setattr(web, "PAGE_LIMIT", 10_000)  # one sweep loads every page: more than the page limit allows
    seen = sweep(client, "four weeks")
    assert len(seen) >= 20
    wrong = [s.address for s in seen if theme_metas(s.markup) != theme_of(s.markup)]
    dark = {s.address.split("?")[0] for s in seen if theme_of(s.markup) == PUBLIC_THEME and not s.message}
    assert {re.sub(r"\d{4}-\d\d-\d\d", "{date}", address) for address in dark} == {"/", "/hi", *ALWAYS_DARK}
    assert not wrong, wrong


@pytest.mark.parametrize("case", sorted(ERROR_PAGES))
def test_each_error_and_message_page_carries_the_day_and_night_metas(case, web_client, seam, monkeypatch):
    page = render_error_page(case, web_client, seam, monkeypatch)
    assert page.response.status_code == ERROR_PAGES[case][0], case
    assert theme_metas(page.response.text) == PUBLIC_THEME, case


def test_a_head_without_them_is_caught():
    good = "<html><head>" + "".join(THEME) + "</head><body></body></html>"
    assert theme_metas(good) == THEME
    assert theme_metas(good.replace(THEME[2], "")) != THEME
    assert theme_metas(good.replace(THEME[1] + THEME[2], THEME[2] + THEME[1])) != THEME


# ---------------------------------------------------------------- chart widths

def test_the_chart_width_table_is_never_narrower_than_plex_draws():
    """The app's widths are at least the test's measured Plex Sans widths, so a chart label is never given less
    room than Plex takes."""
    for kind, width in EMS.items():
        assert charts.EMS[kind] >= width, kind
    for ch, width in WIDE_EMS.items():
        assert charts.EMS["wide"] >= width, ch
        assert charts.text_width(ch, 1) >= width, ch
