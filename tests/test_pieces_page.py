"""The page of a link, /view, as it is printed (Stage 10, the page contract, T8, T9, T11, and the sizes of section 12 that are
the page's). Synthetic data only; no network; in-process clients only."""
import re
import time
from dataclasses import replace
from datetime import timedelta
from html.parser import HTMLParser
from pathlib import Path

import pytest
from sqlalchemy import select

from app import charts, db, exercises, links, pieces, rules, services, view_web, web, web_auth
from app.models import Exercise, User
from app.services import areas, page_reads, usda
from tests import test_page_rules as page_rules
from tests.test_css import Sheet
from tests.test_notes_entries import eat, log_run, log_waist, log_weight
from tests.test_pieces_areas import Diary, ago
from tests.test_pieces_reads import ASKS, ask, full
from tests.test_pieces_sign_in import longest_link
from tests.test_rebirth_memory import DAY, choose, ok, raw, save, site, switched  # noqa: F401 - fixtures
from tests.test_web import SITE, client, post, seam, sign_in, web_client  # noqa: F401 - fixtures

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
MARKS_OFF = {"section", "article", "fieldset", "aside", "hr", "dialog"}


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    async def deleted(subject):
        return None

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(usda, "urlopen", no_usda)


# ---------------------------------------------------------------- a page as its elements

class Node:
    def __init__(self, tag: str, attrs: dict, parent: "Node | None"):
        self.tag, self.attrs, self.parent, self.held = tag, attrs, parent, []

    def all(self, *tags):
        """Every element in here of these tags (none given: every one), in the page's order."""
        for child in self.held:
            if isinstance(child, Node):
                if not tags or child.tag in tags:
                    yield child
                yield from child.all(*tags)

    def having(self, name: str, value: str | None = None):
        """Every element in here with this attribute, and with this value: for a class, among its classes."""
        return [n for n in self.all() if name in n.attrs and (
            value is None or (value in (n.attrs[name] or "").split() if name == "class" else value == n.attrs[name]))]

    def inside(self, tag: str) -> bool:
        node = self.parent
        while node is not None and node.tag != tag:
            node = node.parent
        return node is not None

    def text(self, *, less=("svg", "script", "form")) -> str:
        """Its words as a person reads them, a drawing's own and a form's left out."""
        out = []
        for child in self.held:
            if isinstance(child, str):
                out.append(child)
            elif child.tag not in less:
                out.append(f" {child.text(less=less)} ")
        return plain("".join(out))


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("", {}, None)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs), self.at)
        self.at.held.append(node)
        if tag not in VOID:
            self.at = node

    def handle_startendtag(self, tag, attrs):
        self.at.held.append(Node(tag, dict(attrs), self.at))

    def handle_endtag(self, tag):
        assert self.at.tag == tag, f"</{tag}> closes <{self.at.tag} {self.at.attrs}>"
        self.at = self.at.parent

    def handle_data(self, data):
        self.at.held.append(data)


def plain(text: str) -> str:
    """Text with every kind of space one space, and none before a stop."""
    return re.sub(r" (?=[.,:])", "", " ".join(text.replace("\u00a0", " ").split()))


def tree(html: str) -> Node:
    built = _Tree()
    built.feed(html)
    assert built.at is built.root, f"<{built.at.tag}> is never closed"
    return built.root


def main_of(html: str) -> Node:
    [main] = tree(html).all("main")
    return main


def link(uid, *show, over=None, on=None) -> str:
    return web.view_path(ask(uid, *show, over=over, on=on))


def opened(client, path: str) -> str:
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[-600:])
    return r.text


def names_of(uid) -> set[str]:
    """Every name a heading may have: an exercise's, a kind's, a piece's, an area's or a meal's."""
    with db.new_session() as s:
        held = {e.name for e in s.scalars(select(Exercise).where(Exercise.user_id.is_(None) | (Exercise.user_id == uid)))}
    words = {word for word in rules.KIND_WORDS.values()} | {area.capitalize() for area in exercises.AREAS}
    pieces_own = {p.name.replace("-", " ").capitalize() for p in pieces.PIECES}
    return held | {w[:1].upper() + w[1:] for w in words | pieces_own | set(rules.MEALS)}


A_DAY = re.compile(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) [0-9]{1,2} [A-Z][a-z]{2}( [0-9]{4})?")


# ================================================================ T8: one page

def check_one_page(html: str, uid: int, asked: tuple = ()) -> Node:
    """asked: the names of the questions the page answers, which are headings too."""
    page = tree(html)
    [main] = page.all("main")
    assert len(list(page.all("h1"))) == 1 and len(list(main.all("h1"))) == 1
    assert not page.having("class", "tabs") and not page.having("class", "tab"), "the tab bar is on the page"
    assert not list(main.all(*MARKS_OFF))
    assert len(main.having("class", "periods")) <= 1 and not main.having("class", "seg")
    for periods in main.having("class", "periods"):
        assert periods.attrs["aria-label"] == "How far back"
        assert [n.tag for n in periods.all() if n.attrs.get("aria-current") == "true"] == ["b"]
    [foot] = main.having("class", "foot")
    assert [(a.attrs["href"], a.text()) for a in foot.all("a")] == [("/today", "Today"), ("/settings", "Settings")]
    assert re.fullmatch(r"Today Settings Read at [0-9]{2}:[0-9]{2}", foot.text())
    assert [a.attrs["href"] for a in page.having("class", "brand")] == ["/today"]
    for wrapper in main.having("data-state"):
        assert set(wrapper.attrs) == {"id", "data-state"} and wrapper.tag == "div" and wrapper.parent is main
        assert wrapper.attrs["data-state"] in ("ready", "empty", "failed")
    ids = [n.attrs["id"] for n in page.all() if "id" in n.attrs]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    allowed = names_of(uid) | set(asked)
    for heading in main.all("h2", "h3", "h4"):
        words = heading.text()
        assert words in allowed or A_DAY.fullmatch(words), f"{words!r} is no name from the record"
    return main


def words_printed(drawings, lead) -> list[tuple[str, tuple]]:
    """(each sentence and line compose gave the page, the names it may stand under), in its order."""
    out = [(lead, ())]
    for d in drawings:
        out += [(s, (d.heading, *(r.said for r in d.data))) for s in d.says]
        for r in d.data:
            out += [(s, (d.heading, r.said)) for s in r.says]
            out += [(e["text"], ()) for e in r.entries or ()]
    return [(plain(text), tuple(filter(None, names))) for text, names in out if text.strip()]


def as_shown(sentence: str, names, text: str) -> str:
    """A sentence as the page has it: whole, or without the name it starts with when that name stands over it."""
    if sentence in text:
        return sentence
    for name in names:
        rest = re.sub(rf"\A{re.escape(name)}(?:: |, | (?=[0-9]))", "", sentence)
        rest = rest[:1].upper() + rest[1:]
        if rest != sentence and rest in text:
            return rest
    day = A_DAY.match(sentence)  # a session's line, under its day
    return sentence[day.end():].removeprefix(": ") if day else sentence


def test_each_way_of_asking_is_one_page_with_everything_on_it_once(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in ASKS:
        for over in (None, "all"):
            wanted = ask(uid, *show, over=over)
            title, lead, drawings = page_reads.read(uid, wanted, page=True)
            questions = [r.said for d in drawings for r in d.data if r.which and "question" in pieces.read_name(r)]
            # goals asked for beside another thing have their amounts for each day and week folded under them, so they have their name
            beside = [pieces.TITLES["goals"]] if "goals" in show[1:] else []
            main = check_one_page(opened(client, web.view_path(wanted)), uid, [*questions, *beside])
            assert [h.text() for h in main.all("h2", "h3", "h4")].count("Goals") == len(beside), show
            assert next(main.all("h1")).text() == plain(title), show
            ids = {n.attrs["id"] for n in main.all() if "id" in n.attrs}
            assert {d.id for d in drawings} <= ids, (show, "a drawing is left out")
            text = main.text().replace("The rest of the answer ", "")  # the row that opens what follows its first sentences
            given = words_printed(drawings, lead)
            whole = [as_shown(s, (title, *names), text) for s, names in given]
            for said in whole:
                assert said in text, (show, over, said, "is not on the page")
                if len(said) > 30 and " kg \u00d7 " not in said:  # two sessions may truly hold the same sets
                    assert text.count(said) == sum(x.count(said) for x in whole), (show, over, said, "is printed twice")


def test_a_thing_beside_another_starts_with_its_name_which_leads_to_it_over_the_same_period(site):
    client, _, uid, _ = site
    full(Diary(uid))
    main = main_of(opened(client, link(uid, "weight", "waist", "sleep", "food", "bench", "hips", over="1y")))
    for name, show in (("Weight", "weight"), ("Waist", "waist"), ("Sleep", "sleep"), ("Food", "food"), ("Bench Press", "bench"),
                       ("Hips", "hips")):
        href = link(uid, show, over="1y")
        named = [a for a in main.all("a") if a.attrs["href"] == href]
        assert named and all(a.text() == name for a in named), name
        assert named[0].parent.text().startswith(name) and named[0].parent.tag in ("p", "li", "span"), name
        [more] = main.having("class", "moves")
        assert not {a.attrs["href"] for a in more.all("a")} & {a.attrs["href"] for a in main.all("a") if not a.inside("nav")}, name


def test_a_strip_with_a_name_and_a_figure_has_the_ones_the_chart_would_write(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in (["body"], ["bench by sleep"], ["thigh area"]):
        held = page_reads.shown(uid, ask(uid, *show))
        [drawing] = [d for d in held.drawings if d.picture == "strips"]
        own = tree(str(charts.strips_svg(drawing.data, held.first, held.last, held.today))).having("class", "strip-name")
        page = main_of(opened(client, link(uid, *show))).having("class", "strip-name")
        assert own and [n.text() for n in page] == [n.text() for n in own], show


def test_what_a_figure_shows_in_words_is_in_the_fold_out_alone(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in (["body"], ["thigh area"], ["muscles"], ["muscles", "sleep"]):
        main = main_of(opened(client, link(uid, *show)))
        [behind] = main.having("class", "behind")
        assert "Sets by muscle, " in behind.text() and main.text().count("Sets by muscle, ") == 1, show
        assert len(main.having("class", "body-figure")) == 1
    diary = Diary(uid)
    main = main_of(opened(client, link(uid, "muscles", on=(ago(200), ago(199)))))  # none then: that is said at the top
    assert "No sets" in main.text() and not main.having("class", "behind") and diary


def test_which_days_a_lifts_figures_are_of_stands_under_the_lifts(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in (["thigh area"], ["bench"], ["progress"], ["goal bench"], ["squat", "bench"], ["body"]):
        main = main_of(opened(client, link(uid, *show)))
        assert "two figures are" not in main.having("class", "lead")[0].text(), show
        notes = [n for n in main.all("p") if "two figures are" in n.text()]
        several = show in (["thigh area"], ["progress"], ["body"])
        assert len(notes) == several, show
        # A lift asked for by itself names the day its earlier best was done, once for each.
        assert main.text().casefold().count("its best is up 9.8 kg since 24 sep. ") == (0 if several else len(show)), show
        if several and show != ["body"]:  # there the lifts are in the list of areas
            order = [n for n in main.all() if "strip-line" in (n.attrs.get("class") or "").split() or n in notes]
            assert order[0] not in notes, show
    says = page_reads.answer(uid, ask(uid, "bench"))["results"][0]["says"]
    assert "Bench Press: its best is up 9.8 kg since 24 Sep. " in says[0] and not any("two figures are" in text for text in says)


def test_a_lift_by_itself_is_one_drawing_and_what_is_noted_of_it_stands_under_its_line(site):
    client, _, uid, _ = site
    full(Diary(uid))
    held = page_reads.shown(uid, ask(uid, "bench"))
    [drawing] = held.drawings
    assert held.under == {}  # the sentence before its line names the day its two figures go by
    main = main_of(opened(client, link(uid, "bench")))
    [line] = main.having("id", drawing.id)
    assert line.all("p") and "Its best is up 9.8 kg since 24 Sep. " in main.having("class", "lead")[0].text()
    note = "A note on this lift."
    held = replace(held, under={"lift:bench-press": note})
    [part] = view_web._Page(ask(uid, "bench"), held).parts()
    [(_, under)] = part["strips"].values()
    assert under.count(note) == 1 and note not in part["drawing"].says
    # A lift with no line has the sentence after its own: none is ever dropped.
    page = view_web._Page(ask(uid, "bench"), replace(held, drawings=[replace(drawing, picture=None)]))
    assert [note in part["drawing"].says for part in page.parts()] == [True]


def test_an_exercise_of_the_persons_own_is_read_in_every_way_it_can_be_asked_for(site):
    """Alone, on a day, beside, inside and against another: what an answer can read, the page can."""
    client, _, uid, _ = site
    diary = Diary(uid)
    diary.mine("Sled Row")
    diary.mine("Box Hold", "time")
    for n in range(0, 140, 7):
        diary.lift(ago(n), ("Sled Row", 60 + (140 - n) / 10, 5), ("Box Hold", 0, None, 40 + n % 3), ("Bench Press", 80 - n / 10, 5))
        diary.measure(ago(n), "sleep_hours", 6 + (n % 3))
    diary.save()
    goal = ok(services.set_goal(uid, {"kind": "lift", "exercise": "Sled Row", "target_value": 90,
                                      "target_date": (DAY + timedelta(days=60)).isoformat()}, "claude"))
    ways = (["Sled Row"], ["Box Hold"], ["Sled Row", "Box Hold"], ["Sled Row by Box Hold"], ["Sled Row by bench"],
            ["bench by Sled Row"], ["Sled Row by sleep"], ["Sled Row by weekday"], ["Sled Row today"], ["goal Sled Row"],
            ["Sled Row today", "Box Hold"], ["sleep by Sled Row"], ["progress"], ["day"], ["goals"])
    assert goal
    for show in ways:
        wanted, missed = page_reads.asked(uid, show)
        assert not missed, show
        for ask_ in (wanted, replace(wanted, over="all"), replace(wanted, over=None, on=(DAY, DAY))):
            if ask_.on and any(w.day for w in ask_.wants):
                continue
            main = main_of(opened(client, web.view_path(ask_)))
            assert pieces.FAILED not in main.text(), (show, ask_.over, ask_.on)
            assert not main.having("data-state", "failed"), show
            assert pieces.FAILED not in repr(page_reads.answer(uid, ask_)), show


def test_a_source_that_fails_says_so_and_how_to_try_again_once(site, monkeypatch):
    client, _, uid, _ = site
    full(Diary(uid))
    real, broken = page_reads._over_time, set()

    def over_time(m, name):
        if name in broken:
            raise RuntimeError("a made-up fault")
        return real(m, name)
    monkeypatch.setattr(page_reads, "_over_time", over_time)
    again = "Reload the page."
    own = pieces.FAILED.count(again)  # what FAILED itself says of it
    for show, fails in ((["sleep", "waist"], ["sleep"]), (["sleep", "waist"], ["waist"]), (["sleep"], ["sleep"]),
                        (["sleep", "waist", "steps"], ["sleep", "steps"]), (["sleep", "waist"], [])):
        broken.clear()
        path = link(uid, *show)
        broken.update(fails)
        main = main_of(opened(client, path))
        assert main.text().count(pieces.FAILED) == len(fails), show
        assert main.text().count(again) == own * len(fails) + bool(fails), show
        links_ = [a for a in main.all("a") if a.text() == again]
        assert [a.attrs["href"] for a in links_] == [path] * bool(fails), show
        answer = page_reads.answer(uid, ask(uid, *show))
        assert repr(answer).count(again) == own * repr(answer).count(pieces.FAILED), show
    # What Spotter was asked and does not show was read: to reload would change nothing.
    broken.clear()
    main = main_of(opened(client, "/view?q=food,by:zzgrblx"))
    assert pieces.NOT_SHOWN in main.text() and again not in main.text()


@pytest.mark.parametrize("record_too", [False, True])
def test_a_thing_that_fails_keeps_its_own_name(site, monkeypatch, record_too):
    """A page and an answer say what could not be read, by its name. record_too: the record of exercises fails as well, the
    one thing that can name a lift of the person's own. Goals are left out there: their days are the page's."""
    client, _, uid, _ = site
    full(Diary(uid))
    shows = [list(show) for show in ASKS if len(show) == 1 and not (record_too and str(show[0]).startswith("goal"))]
    asks = [ask(uid, *show) for show in shows]
    titles = [page_reads.read(uid, a, page=True)[0] for a in asks]

    def broken(*args, **kwargs):
        raise RuntimeError("a made-up fault")
    for name in ("_wanted", "_question"):
        monkeypatch.setattr(page_reads, name, broken)
    if record_too:
        monkeypatch.setattr(page_reads.lifts, "once", broken)
    for show, wanted, was in zip(shows, asks, titles):
        out = page_reads.answer(uid, wanted)
        title, _, drawings = page_reads.read(uid, wanted, page=True)
        assert [d.state for d in drawings] == ["failed"], show
        if wanted.questions:
            assert title == "A question" and out["summary"] == f"A question: {pieces.FAILED}", show
        elif not record_too:
            assert title == was and pieces.FAILED in out["summary"] and "Something else" not in repr(out), (show, title, was)
        assert out["results"][0]["says"] == [pieces.FAILED], show


@pytest.mark.parametrize("word", [*exercises.AREAS, *exercises.WIDER])
def test_an_area_is_outlined_whole_by_a_word_for_several_too(site, word):
    client, _, uid, _ = site
    full(Diary(uid))
    body = main_of(opened(client, link(uid, f"{word} area")))
    picked = {re.search(r"area:([a-z]+)", el.attrs["href"])[1] for el in body.having("class", "is-picked")}
    assert picked == (set(areas.places(word)) if body.having("class", "body-figure") else set())


def test_every_entry_shown_has_its_change_and_its_place_once(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in (["squat", "bench", "Sandbag Walk"], ["day"], ["bench"]):
        html = opened(client, link(uid, *show))
        held = page_reads.shown(uid, ask(uid, *show))
        changed = {(web.entry_place(e["kind"], e["id"]), at) for d in held.drawings for at, r in enumerate(d.data)
                   for e in r.entries or () if e["id"]}
        main = main_of(html)
        words = [n for n in main.having("class", "change")]
        assert len(words) == len(changed), show
        places = [n.attrs["id"] for n in main.all("li") if "id" in n.attrs and re.fullmatch(r"[a-z-]+-[0-9]+", n.attrs["id"])]
        assert set(places) == {place for place, _ in changed} and len(places) == len(set(places)), show


def test_the_line_on_where_a_figure_comes_from_is_there_when_one_does(site):
    client, _, uid, _ = site
    line = "Food data: USDA FoodData Central."
    diary = Diary(uid)
    diary.eat(ago(1), 300, "Dal")
    diary.eat(DAY, 200, "Roti").source = "usda"
    diary.eat(DAY, 210, "Rice").source = "usda"
    diary.weigh(DAY, 80)
    diary.save()
    ok(log_run(uid))
    today, before = (opened(client, link(uid, "day", **on)) for on in ({}, {"on": (ago(1), ago(1))}))
    assert main_of(today).text().count(line) == 1 and line not in before
    assert web.ATTRIBUTION in tree(today).text() and web.ATTRIBUTION not in tree(before).text()
    assert "usda" not in str(page_reads.answer(uid, ask(uid, "day"))) and "source" not in str(page_reads.answer(uid, ask(uid, "day")))


def test_words_for_a_strip_are_printed_as_markup_alone():
    """charts.strips_svg's words: what is no Markup is escaped, and with none given nothing changes."""
    read = page_reads.Read(pieces.piece("sleep"), None, ("Sleep: 7 hours.",),
                           (("", ((ago(2), 7, "7 hours"), (DAY, 8, "8 hours"))),), None, None, "ready", "Sleep")
    plainly = str(charts.strips_svg((read,), ago(2), DAY))
    assert str(charts.strips_svg((read,), ago(2), DAY, words={})) == plainly
    assert str(charts.strips_svg((read,), ago(2), DAY, words={"sleep": (None, None)})) == plainly
    named = str(charts.strips_svg((read,), ago(2), DAY, words={"sleep": ("<b>Mine</b>", "<i>Under</i>")}))
    assert "<b>Mine" not in named and "<i>" not in named and "&lt;b&gt;Mine" in named and "&lt;i&gt;Under" in named
    made = str(charts.strips_svg((read,), ago(2), DAY, words={"sleep": (charts.Markup("<p>Mine</p>"), charts.Markup("<p>Under</p>"))}))
    assert made.index("<p>Mine</p>") < made.index("strip-line") < made.index("strip-dates") < made.index("<p>Under</p>")
    assert "Sleep: 7 hours." not in made


def test_a_name_the_person_typed_is_never_markup(site):
    client, _, uid, _ = site
    diary = Diary(uid)
    name = "Row <b>&\"x"
    diary.mine(name)
    for n in (0, 9, 30, 60):
        diary.lift(ago(n), (name, 40 + n, 5), ("Bench Press", 60 + n, 5))
        diary.eat(ago(n), 300 + n, "<script>alert(1)</script>")
    diary.save()
    for show in ([name, "bench"], ["progress"], ["day"], ["body"], [name]):
        html = opened(client, link(uid, *show))
        assert "<script" not in html and "Row <b>" not in html, show
        assert name in tree(html).text(), show


def test_every_point_of_a_line_is_in_the_one_table_at_the_end(site):
    client, _, uid, _ = site
    full(Diary(uid))
    wanted = ask(uid, "body")
    main = main_of(opened(client, web.view_path(wanted)))
    [behind] = main.having("class", "behind")
    _, _, drawings = page_reads.read(uid, wanted, page=True)
    points = [p[2] for d in drawings if d.picture == "strips" for r in d.data for _, held in r.series or () for p in held
              if p[1] is not None]
    assert points and [plain(p) for p in points] == [td.text() for td in behind.all("td") if td.attrs.get("class") == "num"]
    after = [n for n in main.held if isinstance(n, Node)]
    assert after.index(behind) == len(after) - 2  # the foot alone is under it
    assert "open" not in behind.attrs


def test_a_way_on_says_where_it_goes_and_every_link_opens(site):
    """Every address on the page is one of Spotter's own, opens, and is no link to the page itself."""
    client, _, uid, _ = site
    full(Diary(uid))
    seen = set()
    for show in (["body"], ["day"], ["bench"], ["goals"], ["goal bench"], ["progress"], ["trends"], ["waist"], ["bench by sleep"],
                 ["thigh area"], ["food by weekday"]):
        path = link(uid, *show)
        for a in main_of(opened(client, path)).all("a"):
            href = a.attrs["href"]
            assert href.startswith("/") and not href.startswith("//"), href
            assert a.text() or a.attrs.get("aria-label") or a.inside("svg"), href
            if href.startswith("/view") and "back=" not in href and not (a.inside("svg") or "area" in href):
                assert href != path, (path, "leads to itself")
            seen.add(href.partition("#")[0])
    for href in sorted(seen):
        assert client.get(href).status_code in ((303,) if href == "/today" else (200,)), href


def test_the_periods_keep_the_page_and_the_one_in_use_is_no_link(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for over, used in ((None, "12 weeks"), ("1w", "1 week"), ("4w", "4 weeks"), ("1y", "1 year"), ("all", "All")):
        [periods] = main_of(opened(client, link(uid, "body", over=over))).having("class", "periods")
        assert [b.text() for b in periods.all("b")] == [used]
        for a in periods.all("a"):
            assert a.attrs["href"].startswith("/view?show=body")
            assert [b.text() for b in main_of(opened(client, a.attrs["href"])).having("class", "periods")[0].all("b")] == [a.text()]
    [periods] = main_of(opened(client, link(uid, "body", over="26w"))).having("class", "periods")
    assert [b.text() for b in periods.all("b")] == ["26 weeks"] and len(list(periods.all("a"))) == 5


def test_a_past_day_leads_to_the_days_beside_it_and_to_today(site):
    client, _, uid, _ = site
    full(Diary(uid))
    main = main_of(opened(client, link(uid, "day", on=(ago(3), ago(3)))))
    [others] = main.having("aria-label", "Other days")
    ways = {a.text(): a.attrs["href"] for a in others.all("a")}
    assert ways == {"Day before": link(uid, "day", on=(ago(4), ago(4))), "Day after": link(uid, "day", on=(ago(2), ago(2))),
                    "The same for today": link(uid, "day")}
    assert not main.having("class", "periods")
    [others] = main_of(opened(client, link(uid, "day"))).having("aria-label", "Other days")
    assert [a.text() for a in others.all("a")] == ["Day before"]


# ---------------------------------------------------------------- the same link, later

def test_the_same_link_gives_the_new_figures(site):
    client, _, uid, clock = site
    path = link(uid, "waist")
    ok(log_waist(uid, value=84, date=ago(20).isoformat()))
    assert "84 cm" in main_of(opened(client, path)).text()
    first = ok(log_waist(uid, value=82))  # a log
    assert "down 2 cm" in main_of(opened(client, path)).text()
    ok(services.edit_entry(uid, "measurement", first["id"], {"value": 81}, "claude"))  # an edit
    assert "down 3 cm" in main_of(opened(client, path)).text()
    ok(log_waist(uid, value=86, date=ago(40).isoformat()))  # a late entry
    text = main_of(opened(client, path)).text()
    assert "down 5 cm" in text and "82 cm" not in text


def test_todays_link_is_a_new_day_tomorrow(site, monkeypatch):
    client, _, uid, _ = site
    ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch"}))
    path = link(uid, "day")
    assert "500 kcal" in main_of(opened(client, path)).text()
    later = db.utcnow() + timedelta(days=1)
    monkeypatch.setattr(db, "utcnow", lambda: later)
    main = main_of(opened(client, path))
    assert "500 kcal" not in main.text() and str((DAY + timedelta(days=1)).day) in main.text()


def test_a_person_with_no_zone_comes_back_to_the_same_link(site):
    client, _, uid, _ = site
    ok(log_weight(uid))
    with db.session_scope() as s:
        s.get(User, uid).time_zone = None
    path = link(uid, "weight", over="1y")
    [form] = [f for f in tree(opened(client, path)).all("form") if f.attrs.get("id") == "auto-time-zone"]
    fields = {i.attrs["name"]: i.attrs.get("value", "") for i in form.all("input")}
    assert fields["next"] == path
    r = client.post(form.attrs["action"], data={**fields, "time_zone": "Asia/Kolkata"})
    assert r.status_code == 303 and r.headers["location"].removeprefix(SITE).split("&saved=")[0].split("?saved=")[0] == path
    with db.new_session() as s:
        assert s.get(User, uid).time_zone == "Asia/Kolkata"


# ================================================================ T9: what may be on it

def test_nothing_is_inline(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for show in (["body"], ["day"], ["bench by sleep"], ["goals"], ["Sandbag Walk"], [{"area": "cardio", "fields": ["date"]}]):
        page = tree(opened(client, link(uid, *show)))
        assert not list(page.all("script", "style")) and not page.having("style")
        assert not [name for n in page.all() for name in n.attrs if name.startswith("on")]


def test_another_person_at_a_shared_link_sees_their_own_record(site, seam):
    client, _, uid, _ = site
    ok(log_weight(uid, kg=81.7))
    path = link(uid, "weight", "body")
    assert "81.7 kg" in main_of(opened(client, path)).text()
    client.cookies.clear()
    seam.identity = web_auth.Identity("user_02OTHER", "b@example.com", "B Other", "session_02")
    sign_in(client)
    with db.new_session() as s:
        other = s.scalar(select(User.id).where(User.id != uid))
    ok(services.update_settings(other, {"time_zone": "UTC"}, "web"))
    ok(log_weight(other, kg=64.2))
    text = tree(opened(client, path)).text()
    assert "64.2 kg" in text and "81.7" not in text


def test_private_notes_are_on_the_page_and_in_no_answer(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    assert "shoulder" in main_of(opened(client, link(uid, "notes"))).text().lower()
    for show in (["notes"], [{"area": "context"}], [{"area": "Context", "filters": {"kind": "constraint"}}]):
        assert "shoulder" not in str(page_reads.answer(uid, ask(uid, *show))).lower(), show
        # A question on the notes is drawn as the line that says where they are: their one door is the notes piece.
        assert client.get(link(uid, *show)).status_code == 200


def test_a_link_that_cannot_be_read_repeats_no_word_of_it(site):
    client, *_ = site
    for sent in ("show=zzgrblx", "show=zzgrblx&over=qqwert", "q=food,zzgrblx", "show=lift:zzgrblx", "show=%3Czzgrblx%3E"):
        r = client.get(f"/view?{sent}")
        assert r.status_code == 404 and "This link cannot be read" in r.text, sent
        assert "zzgrblx" not in r.text and "qqwert" not in r.text, sent
    for sent in ("show=body,zzgrblx&over=qqwert", "q=zzgrblx", "q=food,by:zzgrblx", "q=food,total:zzgrblx:sum",
                 "show=body&q=food,only:zzgrblx:qqwert"):  # a part of it can be, or it is a question refused: that is said
        r = client.get(f"/view?{sent}")
        text = main_of(r.text).text()
        assert r.status_code == 200 and "qqwert" not in text and "zzgrblx" not in text and pieces.NOT_SHOWN in text, sent


# ================================================================ T11: only once every store has switched

def test_the_other_pages_keep_their_tab_bar_and_their_way_home(site):
    client, *_ = site
    for path in (f"/day/{DAY}", "/progress", "/goals", "/settings", "/foods"):
        page = tree(opened(client, path))
        assert len(page.having("class", "tabs")) == 1 and [a.attrs["href"] for a in page.having("class", "brand")] == ["/"], path
    assert "Disallow: /view\n" in client.get("/robots.txt").text


# ================================================================ the sizes

NAMES = ("weight", "waist", "hips", "sleep", "steps", "food", "protein", "bench", "squat", "running", "climbs")


def test_an_empty_account_is_one_sentence_on_every_page(site):
    client, _, uid, _ = site
    for show in (["body"], ["day"], ["goals"], ["progress"], ["trends"], *([name] for name in NAMES), ["muscles"], ["thigh area"],
                 ["bench by sleep"], ["notes"], list(NAMES[:10])):
        main = check_one_page(opened(client, link(uid, *show)), uid)
        assert not main.having("class", "behind") and not list(main.all("svg")), show
        assert main.having("class", "lead")[0].text(), show


def test_one_name_ten_and_eleven(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for n in (1, 10):
        main = check_one_page(opened(client, link(uid, *NAMES[:n])), uid)
        assert len(main.having("class", "strip-line")) >= n - 1  # hips has one reading, so no line
    names = [w.name for w in ask(uid, *NAMES[:10]).wants]
    assert len(names) == 10
    path = links.VIEW_PATH + "?show=" + ",".join((*(pieces.link_name(w) for w in ask(uid, *NAMES[:10]).wants), "climbs"))
    assert "V4" not in main_of(opened(client, path)).text()  # an eleventh is not read, and the page says something was not
    assert pieces.NOT_SHOWN in main_of(opened(client, path)).text()


def test_fourteen_days_are_days_and_fifteen_run_along_time(site):
    client, _, uid, _ = site
    full(Diary(uid))
    for days, dated in ((14, True), (15, False)):
        main = check_one_page(opened(client, link(uid, "day", on=(ago(days - 1), DAY))), uid)
        assert bool([h for h in main.all("h2") if A_DAY.fullmatch(h.text())]) is dated, days
        assert bool(main.having("class", "strip-line")) is not dated, days


def test_the_longest_of_everything_in_one_day(site):
    """60 sets and 30 foods, names of 64 characters, a food of 200, a note of 2,000: all of it is there."""
    client, _, uid, _ = site
    diary = Diary(uid)
    long = [f"{n} " + "Longname" * 7 + "abcdef"[: 64 - 58] for n in range(3)]
    long = [name[:64] for name in long]
    for name in long:
        assert len(name) == 64
        diary.mine(name)
    note = ("A note with words in it. " * 80)[:1999] + "!"
    diary.lift(DAY, *((long[n % 3], 40 + n, 5) for n in range(60)), notes=note)
    for n in range(30):
        diary.eat(DAY, 100 + n, f"{n} " + "F" * 197 if n < 10 else f"{n} rotis", ("breakfast", "lunch", "dinner", "snack")[n % 4])
    diary.save()
    main = check_one_page(opened(client, link(uid, "day")), uid)
    text = main.text()
    assert all(f"{100 + n} kcal" in text for n in range(30)) and plain(note) in text
    assert [h.text() for h in main.all("h2", "h3") if h.text() in long] == long
    for at in range(3):  # each lift's 20 sets in one line, which says the unit once
        assert f"{40 + at} kg × 5, " + ", ".join(f"{40 + n} × 5" for n in range(at + 3, 60, 3)) in text
    assert len(main.having("class", "change")) == 31  # each food, and the workout once


def test_a_name_of_1_long_word_breaks_on_a_phone(site):
    """A person's own lift with no space in its name, on its day and by itself: every text too wide for the page
    wraps in it. break-word is not enough: words that stand straight in a flex box keep their full width under it."""
    client, _, uid, _ = site
    diary, name = Diary(uid), "W" * 64
    diary.mine(name)
    diary.lift(DAY, (name, 140.5, 5), notes="W" * 300)
    diary.eat(DAY, 100, "W" * 200, "lunch")
    diary.save()
    css = Sheet((Path(web.HERE) / "static" / "site" / "signed-in.css").read_text(encoding="utf-8"))
    for path in (link(uid, "day"), link(uid, name)):
        [scope] = page_rules.parse(opened(client, path)).find_all("main")
        for width in page_rules.PHONE_WIDTHS:
            phone, long = page_rules._at(css, width), 0
            for node in scope.iter():
                own = "".join(c for c in node.children if isinstance(c, str)).split()
                if own and max(map(len, own)) * page_rules._font_px(css, node, phone, width) * page_rules.CHAR_EM > width - 40:
                    long += 1
                    assert any(page_rules._set_on(css, n, "overflow-wrap", "anywhere", phone) for n in (node, *node.ancestors())
                               if n.tag), (width, path, node.tag, node.classes)
            assert long, path  # the long name was met


def test_the_longest_link_with_every_mark_on_it(site):
    client, _, uid, _ = site
    entry = ok(log_waist(uid, value=80))["id"]
    longest = longest_link()
    for mark in (f"saved=measurement:{entry}:1", f"deleted=measurement:{entry}:1", "restored=measurement"):
        html = opened(client, f"{longest}&{mark}")
        main = main_of(html)
        assert "Measurement" in main.text() and pieces.FAILED not in main.text(), mark
        for form in main.all("form"):
            fields = {i.attrs["name"]: i.attrs.get("value") for i in form.all("input")}
            assert fields["back"] == longest, mark


def test_the_body_page_over_all_there_is_opens_soon_enough(site):
    client, _, uid, _ = site
    full(Diary(uid))
    path = link(uid, "body", over="all")
    opened(client, path)
    began = time.perf_counter()
    opened(client, path)
    assert time.perf_counter() - began < 5  # far over what it takes: a page that reads the record once for each line fails
