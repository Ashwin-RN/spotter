"""/robots.txt and /sitemap.xml (web.listing_routes): every crawler may read the public pages, the signed-in, owner and
sign-in paths and /mcp are closed, and both answers are built from the site address, never the request's host. No
session is read or set, no database is read, and both answer in every arm main.create_app builds."""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import pytest
from sqlalchemy import event
from starlette.routing import Route

from app import db, web

from .conftest import settings
from .test_web import NO_WEB, SITE, WEB, client, seam, sign_in, web_client  # noqa: F401 - fixtures

# The four settings the policy pages need, made up, as tests/test_policy_pages.py's FILLED.
FILLED = {"operator_name": "Asha Example", "operator_city": "Testpur", "operator_state": "Teststate",
          "contact_email": "help@spotter.example.app"}
NO_ADDRESS = {"authkit_domain": None, "mcp_resource_url": None}
FORGED = "evil.example"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}

ROBOTS = """User-agent: *
Disallow: /mcp
Disallow: /.well-known
Disallow: /sign-in
Disallow: /auth
Disallow: /consent
Disallow: /sign-out
Disallow: /settings
Disallow: /today
Disallow: /day
Disallow: /foods
Disallow: /routines
Disallow: /entries
Disallow: /progress
Disallow: /goals
Disallow: /owner
Disallow: /tracked
Disallow: /view

Sitemap: https://spotter.example.app/sitemap.xml
"""
PUBLIC = ["/", "/setup", "/hi", "/faq", "/why", "/what-it-can-do", "/food-photos", "/privacy", "/health-data", "/terms"]
# Every path a built app answers that is not a page to close: the public pages, the files and the two answers here.
OPEN_ROUTES = {*PUBLIC, "/favicon.ico", "/static", "/robots.txt", "/sitemap.xml", "/health", "/ready"}


def parser(text: str) -> RobotFileParser:
    robots = RobotFileParser()
    robots.parse(text.splitlines())
    return robots


def locs(text: str) -> list[str]:
    root = ET.fromstring(text.encode("utf-8"))
    assert root.tag == f"{{{NS['s']}}}urlset"
    assert [child.tag for child in root] == [f"{{{NS['s']}}}url"] * len(root)
    assert root.findall("s:url/s:lastmod", NS) == []
    return [loc.text for loc in root.findall("s:url/s:loc", NS)]


def statements_during(fn) -> tuple[object, int]:
    seen = []
    engine = db.get_engine()
    count = lambda *a: seen.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", count)
    try:
        return fn(), len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", count)


def wait_for_retry(client) -> None:
    """Wait, through the app's own loop, for its start-up retry to end (its read of marked accounts races a request),
    as tests/test_account_delete.py does."""
    task = client.app.state.delete_retry

    async def done() -> None:
        await asyncio.wait_for(asyncio.shield(task), 10)

    client.portal.call(done)


def filled(path: str) -> str:
    """A route's path with each parameter given a made-up value."""
    return re.sub(r"{[^}]+}", "x1", path)


# ---------------------------------------------------------------- robots.txt

def test_robots_txt_is_plain_text_closing_the_private_paths_and_naming_the_sitemap(client):
    r = client.get("/robots.txt")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.text == ROBOTS


def test_robots_txt_closes_mcp_and_the_signed_in_and_owner_pages_and_opens_the_public_ones(client):
    robots = parser(client.get("/robots.txt").text)
    for path in ("/mcp", "/mcp/", "/.well-known/oauth-protected-resource", "/today", "/day/2026-01-05",
                 "/day/2026-01-05/food", "/settings", "/settings/delete", "/progress/back-squat", "/goals",
                 "/owner/accounts", "/owner/feedback/delete", "/sign-in/go", "/auth/callback", "/consent"):
        assert not robots.can_fetch("*", SITE + path), path
        assert not robots.can_fetch("GPTBot", SITE + path), path  # one group for every crawler
    for path in PUBLIC + ["/favicon.ico", "/static/style.css", "/health", "/ready"]:
        assert robots.can_fetch("*", SITE + path), path
        assert robots.can_fetch("GPTBot", SITE + path), path
    assert robots.site_maps() == [f"{SITE}/sitemap.xml"]


@pytest.mark.parametrize("state", [{}, NO_WEB, NO_ADDRESS], ids=["web sign-in on", "no web sign-in", "no address"])
def test_every_route_the_app_builds_is_closed_unless_it_is_public(web_client, state):
    """Walks the built app's routes, so a new signed-in page left open is caught."""
    built = web_client(**state)
    robots = parser(built.get("/robots.txt").text)
    paths = {route.path for route in built.app.routes if isinstance(route, Route)}
    assert set(web.PUBLIC_PAGES) <= paths
    for path in sorted(paths - OPEN_ROUTES):
        assert not robots.can_fetch("*", SITE + filled(path)), path
    for path, _, _ in web.PAGES + web.OWNER_PAGES:
        assert not robots.can_fetch("*", SITE + filled(path)), path


def test_no_closed_path_closes_a_public_page():
    for closed in web.closed_paths():
        assert closed.startswith("/") and "{" not in closed and closed != "/", closed
        assert not [path for path in web.PUBLIC_PAGES if path.startswith(closed)], closed


def test_robots_txt_takes_its_sitemap_line_from_the_site_address_not_the_host(web_client):
    for forged in (web_client(base_url=f"http://{FORGED}"), web_client()):
        r = forged.get("/robots.txt", headers={"host": FORGED, "x-forwarded-host": FORGED})
        assert r.status_code == 200 and r.text == ROBOTS
        assert FORGED not in r.text


# ---------------------------------------------------------------- sitemap.xml

def test_sitemap_xml_lists_the_public_pages_from_the_site_address(client):
    r = client.get("/sitemap.xml")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/xml"
    assert r.text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n')
    assert locs(r.text) == [SITE + path for path in PUBLIC]


def test_sitemap_xml_takes_its_addresses_from_the_site_address_not_the_host(web_client):
    for forged in (web_client(base_url=f"http://{FORGED}"), web_client()):
        r = forged.get("/sitemap.xml", headers={"host": FORGED, "x-forwarded-host": FORGED})
        assert r.status_code == 200 and locs(r.text) == [SITE + path for path in PUBLIC]
        assert FORGED not in r.text


def test_every_sitemap_address_answers_200_signed_out_and_is_open_to_crawlers(web_client):
    site = web_client(**FILLED)
    robots = parser(site.get("/robots.txt").text)
    for address in locs(site.get("/sitemap.xml").text):
        assert address.startswith(SITE + "/")
        assert robots.can_fetch("*", address), address
        r = site.get(urlsplit(address).path)
        assert r.status_code == 200, (address, r.status_code)


# ---------------------------------------------------------------- no session, no database, the header

@pytest.mark.parametrize("path", ["/robots.txt", "/sitemap.xml"])
def test_no_cookie_is_read_or_set_and_no_database_is_read(client, path):
    wait_for_retry(client)
    plain, statements = statements_during(lambda: client.get(path))
    assert plain.status_code == 200 and statements == 0 and "set-cookie" not in plain.headers
    client.cookies.set(web.SESSION_COOKIE, "junk")
    junk = client.get(path)
    assert (junk.status_code, junk.text) == (200, plain.text) and "set-cookie" not in junk.headers
    client.cookies.clear()
    sign_in(client)
    signed, statements = statements_during(lambda: client.get(path))
    assert (signed.status_code, signed.text) == (200, plain.text)
    assert statements == 0 and "set-cookie" not in signed.headers


@pytest.mark.parametrize("path", ["/robots.txt", "/sitemap.xml"])
def test_both_carry_the_page_header_and_answer_head(client, path):
    r = client.get(path)
    for name, value in web.headers_for(settings(**WEB)).items():
        assert r.headers[name.lower()] == value, name
    assert r.headers["strict-transport-security"] == web.HSTS["Strict-Transport-Security"]
    head = client.head(path)
    assert head.status_code == 200 and head.content == b"" and head.headers["content-type"] == r.headers[
        "content-type"]


def test_both_are_left_out_of_the_pinned_page_routes():
    """They are added by main.create_app beside routes(), whose rows test_hi_there.py pins."""
    paths = {getattr(r, "path", None) for r in web.routes(settings(**WEB))}
    assert not paths & {"/robots.txt", "/sitemap.xml"}


# ---------------------------------------------------------------- the other arms

def test_with_no_web_sign_in_both_answer_as_on_the_full_site(web_client):
    off = web_client(**NO_WEB)
    assert off.get("/sign-in").status_code == 503  # the off site it is
    robots = off.get("/robots.txt")
    assert robots.status_code == 200 and robots.text == ROBOTS
    sitemap = off.get("/sitemap.xml")
    assert sitemap.status_code == 200 and locs(sitemap.text) == [SITE + path for path in PUBLIC]
    assert "set-cookie" not in robots.headers and "set-cookie" not in sitemap.headers


def test_with_no_site_address_robots_has_no_sitemap_line_and_there_is_no_sitemap(web_client):
    off = web_client(**NO_ADDRESS)
    robots = off.get("/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"] == "text/plain; charset=utf-8"
    assert robots.text == ROBOTS.split("\n\nSitemap:")[0] + "\n"
    assert "Sitemap" not in robots.text and parser(robots.text).site_maps() is None
    sitemap = off.get("/sitemap.xml")
    unrouted = off.get("/no-such-page")
    assert sitemap.status_code == unrouted.status_code == 404
    assert sitemap.headers["content-type"] == unrouted.headers["content-type"] == "text/html; charset=utf-8"
