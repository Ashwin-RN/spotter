"""Every page stands on 1 of 2 frames, signed_in.html or site/base.html, and wears nothing that is not reached from one. Read from the
files, with no list of pages, so a page or a file nobody thought of is held too. Made-up data, no network."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from jinja2 import nodes

from app import web
from app.services import page_reads
from tests.test_web import client, only_user, post, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures

APP = Path(web.HERE)
TEMPLATES, STATIC = APP / "templates", APP / "static"
FRAMES = {"signed_in.html", "site/base.html"}
FONTS = {"Bebas Neue", "DM Sans"}
SOURCES = {path.relative_to(TEMPLATES).as_posix(): path.read_text(encoding="utf-8") for path in TEMPLATES.rglob("*.html")}
SHEETS = {path.name: path.read_text(encoding="utf-8") for path in STATIC.rglob("*.css")}


def named(source: str, kinds) -> set[str]:
    """The templates a source names in its tags of these kinds, each side of a choice too."""
    return {const.value for tag in web.templates.env.parse(source).find_all(kinds) for const in (tag.template, *tag.template.find_all(nodes.Const))
            if isinstance(const, nodes.Const) and isinstance(const.value, str)}


def off_the_frames(sources: dict[str, str]) -> list[str]:
    """What is wrong with these templates: a frame of its own, or a page that leads to no frame."""
    parts = {name for source in sources.values() for name in named(source, (nodes.Include, nodes.Import, nodes.FromImport))}
    out = []
    for name, source in sources.items():
        above = named(source, nodes.Extends)
        if re.search(r"<!doctype|<html\b", source, re.I) and name not in FRAMES:
            out.append(f"{name} is a frame of its own")
        elif name not in FRAMES and not (above and above <= FRAMES) and (above or name not in parts):
            out.append(f"{name} stands on {sorted(above) or 'no frame'}")
    return out


def worn_outside(sources: dict[str, str], sheets: dict[str, str]) -> list[str]:
    """What a template or a sheet wears that neither frame gives: style of its own, a look by day and by night, another font."""
    out = [f"{name} has a style of its own" for name, source in sources.items() if re.search(r"<style\b|\sstyle=", source, re.I)]
    for name, text in {**sources, **sheets}.items():
        if "prefers-color-scheme" in text:
            out.append(f"{name} changes by day and by night")
    for name, text in sheets.items():
        fonts = set(re.findall(r'@font-face\s*\{[^}]*?font-family:\s*"([^"]+)"', text))
        out += [f"{name} brings the font {font}" for font in sorted(fonts - FONTS)]
    return out


def test_every_page_stands_on_1_of_the_2_frames():
    assert FRAMES <= set(SOURCES) and off_the_frames(SOURCES) == []


def test_no_page_and_no_sheet_wears_a_look_of_its_own():
    assert SHEETS and worn_outside(SOURCES, SHEETS) == []


def test_every_sheet_script_and_picture_is_reached():
    """A file that nothing names any more is what an old look leaves behind. A name can be put together, such as a painting's by its
    page or its width, so a file counts as reached when its folder's address, or its own name, stands in what is drawn or run."""
    read = "\n".join([*SOURCES.values(), *SHEETS.values(), *(p.read_text(encoding="utf-8") for p in APP.rglob("*.py")),
                      *(p.read_text(encoding="utf-8") for p in STATIC.rglob("*.js"))])
    lost = [path.relative_to(STATIC).as_posix() for path in STATIC.rglob("*") if path.is_file() and path.name not in read
            and not (path.parent not in (STATIC, STATIC / "site") and f"/static/{path.parent.relative_to(STATIC).as_posix()}/" in read)]
    assert lost == []


@pytest.mark.parametrize("name, source", [
    ("old.html", "<!doctype html><html><body></body></html>"), ("old.html", '{% extends "base.html" %}'), ("old.html", "<p>x</p>"),
    ("old.html", '{% extends "signed_in.html" if x else "base.html" %}')])
def test_a_page_off_the_frames_is_found(name, source):
    assert off_the_frames({**SOURCES, name: source})


@pytest.mark.parametrize("sources, sheets", [
    ({"a.html": "<style>p{}</style>"}, {}), ({"a.html": '<p style="color:red">'}, {}), ({}, {"a.css": "@media (prefers-color-scheme: light) {}"}),
    ({}, {"a.css": '@font-face { font-family: "Plex Sans"; src: url("x"); }'})])
def test_a_look_of_its_own_is_found(sources, sheets):
    assert worn_outside(sources, sheets)


@pytest.mark.parametrize("servings, said", [(1, "1 serving"), (2, "2 servings"), (0.5, "0.5 servings")])
def test_1_serving_is_said_as_1(servings, said):
    plain = SimpleNamespace(number=lambda value, quantity: f"{value} {quantity}")
    line = page_reads._food_line(plain, {"servings": servings, "macros_estimated": False, "protein_g": None, "carbs_g": None, "fat_g": None,
                                        "kcal": 90, "estimated": False, "saved_food_name": "Zorb", "description": "Zorb"})
    assert line == f"Zorb, {said}, 90 kcal"


def worn(markup: str) -> list[str]:
    return [address.rpartition("/")[2] for address in re.findall(r'<link rel="stylesheet" href="([^"?]+)', markup)]


def test_a_message_stands_in_the_frame_of_whoever_reads_it(client):
    out = client.get("/zqwy-nowhere")
    assert out.status_code == 404 and worn(out.text) == ["base.css", "pages.css", "app-pages.css"] and "/img/paint/" in out.text
    sign_in(client)
    missing = client.get("/zqwy-nowhere")
    day = today_of(only_user())
    refused = post(client, f"/day/{day.replace(year=day.year + 1, day=1)}/weigh-in", kg="80")
    for page, status in ((missing, 404), (refused, 400)):
        assert page.status_code == status and worn(page.text) == ["signed-in.css"] and "/img/paint/" not in page.text
        assert '<nav class="tabs"' in page.text
