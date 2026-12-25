"""An answer of its own is short, and what stands beside it is kept apart (contract figures-phase-3, 3e to 3g): on a page the
one is over the picture and the other folded under it, and an assistant gets both, the answer first. Every reader is held to
it, on the 12 made-up people. Made-up records in the switched stores. No network, no clock but the test's."""
import re
from html import unescape

import pytest

from app import pieces, view_web
from app.services import page_reads, reads_around, reads_worked
from tests.test_day_people import PEOPLE, nothing, steady
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tests.test_spells import happened

SENTENCES, LETTERS = 3, 200  # an answer without its title, which a page has as its heading
OF = ("weight", "food", "sleep", "sets", "lift:back-squat")
# What asks for each reader. One that is added has no row here, and this file says so.
ASKED = {
    "usual-range": [f"{name}~usual-range" for name in OF[:3]], "rate": ["food~rate:-0.5", "food~rate:0.25", "food~rate:-3"],
    "weekend-and-week": ["food~weekend-and-week"], "per-kilo": ["protein~per-kilo", "protein~per-kilo:lunch", "lift:back-squat~per-kilo"],
    "per-beat": ["activity:run~per-beat"], "race": ["activity:run~race:10", "activity:run~race:42.2", "activity:run~race:3"],
    "around": [f"{name}~around:{{{of}}}" for name in OF for of in ("flu", "cut", "nights", "ahead")],
    "each": [f"{name}~each:{{{of}}}" for name in OF for of in ("flu", "cut", "match", "ahead")],
    "beside": [f"{name}~beside:{of}" for name in OF for of in ("{cut}.{old}", "{cut}.{old}.{bulk}", "{match}.{leeds}")],
    "level": [f"{name}~level" for name in ("weight", "waist", "lift:back-squat", "food")],
    "off": [f"{name}~{by}" for name in OF for by in ("off", "off:14d")], "quiet": [f"{name}~quiet" for name in OF]}


def lived(diary):
    """What happened to every one of them, and a run, a night and a tape now and then."""
    uid = diary.uid
    for n in range(0, 140):
        diary.measure(ago(n), "sleep_hours", 7 + n % 3 / 2)
        diary.measure(ago(n), "waist", 80 + n % 2) if n % 7 == 0 else None
        diary.cardio(ago(n), "Outdoor Run", 30, 5.5) if n % 9 == 0 else None
    diary.save()

    def event(name, word, first, last):
        return f"event-{happened(uid, name, word, ago(first), None if last is None else ago(last))}"
    [event("race", "Match", n, n) for n in range(8, 408, 10)]
    [event("ill", "flu", n, n - 4) for n in (190, 120)]
    return {"flu": event("ill", "flu", 34, 30), "cut": event("block", "cut", 45, 20), "old": event("block", "cut", 100, 70),
            "bulk": event("block", "lean bulk", 160, 130), "nights": event("routine", "night shifts", 24, None),
            "match": event("race", "Match", 7, 7), "leeds": event("race", "Leeds", 90, 90), "ahead": event("race", "York", -30, -30)}


def answers(uid, name):
    ask = pieces.read_link(f"show={name}", DAY)
    assert ask is not None and pieces.query(ask) == f"show={name}", name
    return ask, page_reads._open(uid, lambda s, user, today: page_reads._gather(page_reads._Moment(s, user, ask, today), False))


def test_every_reader_of_these_modules_is_asked():
    assert set(ASKED) == set(reads_around.READERS) | set(reads_worked.READERS)


@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_every_answer_is_at_most_3_short_sentences_and_loses_nothing(diary, who):
    who(diary)
    steady(diary) if who is not nothing else diary.save()
    of = lived(diary) if who is not nothing else dict.fromkeys(
        ("flu", "cut", "old", "bulk", "nights", "match", "leeds", "ahead"), f"event-{happened(diary.uid, 'ill', 'flu', ago(34), ago(30))}")
    seen = 0
    for name in (row.format(**of) for rows in ASKED.values() for row in rows):
        if pieces.read_link(f"show={name}", DAY) is None or len({*re.findall(r"event-\d+", name)}) < name.count("event-"):
            continue  # the same spell twice is no link
        ask, [(_, _, [read, *halves])] = answers(diary.uid, name)
        said = view_web._unnamed(read.said, " ".join(read.says))
        assert said and len(re.findall(r"\.(?= |$)", said)) <= SENTENCES and len(said) <= LETTERS, (name, len(said), said)
        whole = page_reads.lines(read, DAY, points=False)
        assert whole[:len(read.says)] == read.says and whole[len(read.says):] == read.rest, name  # and no row has more to say
        assert len({*whole}) == len(whole) and not [half for half in halves if half.says or half.rest], name
        assert sum(x.startswith("Also in those days") for x in whole) <= 1, name
        seen += 1
    assert seen > 40 or who is nothing


def test_a_page_has_the_answer_over_the_picture_and_the_rest_folded_under_it(site):
    client, diary = site[0], Diary(site[2])
    for n in range(1, 100):
        diary.weigh(ago(n), 80 if n > 34 else 82)
    diary.save()
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    happened(diary.uid, "block", "cut", ago(40), ago(20))
    show = f"weight~around:event-{flu}"
    ask, [(_, _, [read])] = answers(diary.uid, show)
    page = unescape(client.get(f"/view?show={show}").text).replace("\u00a0", " ")
    lead, picture, fold = page.index('<p class="lead">'), page.index("<svg", page.index('<p class="lead">')), page.index(
        "<summary>More about this answer</summary>")
    assert lead < picture < fold and page.count("More about") == 1
    over = page[lead:picture]
    assert "13 to 17 Nov: 2 kg higher after than before." in over and read.says[-1] in over
    assert read.rest and all(x in page[fold:] and x not in over for x in read.rest)


def test_two_answers_on_a_page_say_whose_each_fold_is(site):
    client, diary = site[0], Diary(site[2])
    for n in range(1, 60):
        diary.weigh(ago(n), 80 + n % 3), diary.eat(ago(n), 2000 + n)
    diary.save()
    flu = happened(diary.uid, "ill", "flu", ago(34), ago(30))
    page = unescape(client.get(f"/view?show=weight~around:event-{flu},food~around:event-{flu}").text)
    for name in ("weight", "food"):
        assert all(x.replace(" ", "") in page.replace("\u00a0", "").replace(" ", "") for x in answers(
            diary.uid, f"{name}~around:event-{flu}")[1][0][2][0].rest)
