"""What the person asked for by name. It is the only thing that gives a figure they never want brought up (a limit note's unsaid).

Their own words say it: the question a call sends. What an assistant puts in show is no asking, with a question or without one.

A tap on a card has no words. A card that was made for an ask by name holds a pass for the figure, on the first of the names it
sends back, so another time on that card keeps it. Any other card has none: one made before the limit, one of an answer the
figure was only beside, one from before there were passes.

given(user_id, notes, question, show) -> the figures asked for, by the names a limit has for them
with_passes(show, user_id, notes, figures) -> a card's names, with a pass for each of these figures that a limit holds back
names(show) -> show with no pass in it, for whatever reads the names
left(ask, unsaid) -> an ask (pieces.Ask) less every name and every question of its own that is of a held-back figure

Words, when they are sent, decide alone: a pass beside them is not read. A figure held back goes before anything is read, on
either side of a comparison, since a sentence about it need not name it.

notes: the person's notes that hold today. A pass is signed for 1 account, 1 figure and the limits about it, and holds only while
they stand as they did: not with one of them changed, dropped or joined by another. A site with no key gives none and takes none.
"""
import hmac
import json
from collections.abc import Collection, Iterable
from dataclasses import replace
from hashlib import sha256

from app.config import get_settings
from app.services import common, memory, subjects

PASS = " asked~"  # after a name: then the figure, ~ and its seal. On a name, as show takes so many names and no more
LABEL = b"Spotter: a figure asked for by name\n"  # this key signs the session too, and no seal is ever taken for the other


def given(user_id: int, notes: Collection, question: str | None = None, show=None) -> frozenset[str]:
    if question:
        return frozenset(subjects.asked_for(question))
    held = [one for name in _texts(show) for one in name.split(PASS)[1:]]
    return frozenset(figure for one in held if (figure := _opened(user_id, notes, one)))


def with_passes(show: list[str], user_id: int, notes: Collection, figures: Iterable[str]) -> list[str]:
    held = sorted({*figures} & memory.unsaid_of(notes))
    passes = [f"{PASS}{figure}~{seal}" for figure in held if (seal := _seal(user_id, notes, figure))]
    return ["".join([show[0], *passes]), *show[1:]] if show else show


def names(show):
    show = common.listed(show)
    return [_name(one) for one in show] if isinstance(show, list | tuple) else _name(show)


def left(ask, unsaid: Collection[str]):
    def held(want) -> bool:
        return any(side.partition(":")[0] in unsaid for side in (want.name, want.by or ""))

    def named(sent: dict) -> bool:  # its area is a kind of entry, whose other fields stay: what a meal was, and not its calories
        return subjects._tells(json.dumps({name: value for name, value in sent.items() if name != "area"}), unsaid)
    return replace(ask, wants=tuple(want for want in ask.wants if want.out or not held(want)),
                   questions=tuple(sent for sent in ask.questions if not named(sent)))


def _name(one):
    return one.split(PASS)[0] if isinstance(one, str) else one


def _texts(show) -> list[str]:
    show = common.listed(show)
    return [one for one in (show if isinstance(show, list | tuple) else [show]) if isinstance(one, str)]


def _opened(user_id: int, notes: Collection, one: str) -> str | None:
    """The figure a pass is for, when it is this account's and its limits stand as they did."""
    figure, _, seal = one.partition("~")
    ours = _seal(user_id, notes, figure)
    return figure if ours and hmac.compare_digest(ours.encode(), seal.encode("utf-8", "surrogatepass")) else None


def _seal(user_id: int, notes: Collection, figure: str) -> str | None:
    key = get_settings().session_key
    limits = sorted([note.id, note.revision] for note in notes if figure in memory.unsaid_of([note]))
    if not key or not limits:
        return None
    return hmac.new(key.encode(), LABEL + json.dumps([user_id, figure, limits]).encode(), sha256).hexdigest()
