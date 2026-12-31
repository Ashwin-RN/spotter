"""A look in a person's own words (app/own_look.py), shown and kept: 1 row a person (app/look_store.py). Its door is looks.set_look.

shown_or_kept(s, user_id, asked, keep) -> dict
    asked: {"own": a look, or parts of one}, and new: true with it for a whole new one. {"back": True}: the look before. {}: the
    example last shown. keep: put it on, else it is an example, and only the example is kept.
    Returns {summary, own, changed, stays}, or an error. own: the look as it was put together. stays: the parts of it that were not
    sent, and come from the look they have.
off(s, user_id, keep) -> bool
    Whether a look of their own is on, and with keep it comes off: Spotter's own look is theirs again, and theirs is the one before.
worn(s, user_id) -> dict | None
    What a card is handed for the look now, and None where they have none. It is checked at each reading, since the rules may be newer than
    it is. One that no longer passes is LOST, so the card is Spotter's own and says so, and once that was said (was_told) it is {}: Spotter's
    own, and quiet. The kept look stays as it is.
was_told(user_id)
    Keeps that a card has said it. It has a door of its own, since a read keeps nothing. Settings goes on saying it.
now(s, user_id, example=False) -> dict | None
    The same look by its choices, for a page of their record: None where they have none, and {} for one that no longer passes. example: the
    one last shown, for the page behind an example's link.
how(s, user_id) -> "on" | "lost" | "off" | None
    For Settings, which never wears one: how it is with the look they have. lost: it no longer passes. off: every look of this kind is
    switched off. None where they have none.
page_of(s, user_id, name) -> Page | None
    What a page of theirs wears, by the name in its sheet's address: of the look now or of the example, and nobody else's.
kept(s, user_id) -> list[tuple[str, str]]
    Every look of the row, as (which, the look as it was sent), for the download.

A look goes over the look they have, part by part (JSON Merge Patch, RFC 7396): what is sent takes its place, what is not sent stays,
and the word standard gives a part back to Spotter. Whatever is put on is checked first, the example and the look before too, since
the rules may be newer than they are. The look now need not even be readable to be left.

config.own_looks is the 1 switch for every look here. Off, each person has none, whatever is kept, and none is put on. One can still be
taken off, and the download still has them all."""
import json

from sqlalchemy import select, update

from app import config, db, own_look, own_look_card, own_look_page
from app.look_store import PersonLook
from app.rules import combine, error

SPOTTERS = "{}"  # a look of no choices is Spotter's own
BACK = "standard"  # in the place of a part: back to Spotter
LOST = {"lost": True}
WHICH = {"look": "now", "before": "before", "shown": "example"}


def shown_or_kept(s, user_id: int, asked: dict, keep: bool) -> dict:
    row = _row(s, user_id) or PersonLook(user_id=user_id)
    stays: list[str] = []
    if "own" in asked:
        sent, stays = _over({} if asked.get("new") else _read(row.look), asked["own"])
    elif asked.get("back"):
        if row.before is None:
            return error("nothing_to_change", "There is no look before this one.", "standard: true gives Spotter's own look.")
        sent = _read(row.before)
    elif row.shown is None:
        return error("nothing_to_change", "No example of a look was shown to keep.", "Make a choice, or send standard: true.")
    else:
        sent = _read(row.shown)
    if sent and not config.get_settings().own_looks:
        return error("nothing_to_change", "Looks in a person's own words are switched off for now. The one they have is kept.",
                     "Say so. The quick choices still work: colour, chart and size.")
    if faults := own_look.checked(sent)[1]:
        return combine(faults)
    changed = sent != _read(row.look or SPOTTERS)
    if not keep:
        row.shown = _text(sent)
    elif changed:
        _put_on(row, sent, bool(asked.get("back")))
    if changed or not keep:
        row.at = db.utcnow()
        s.add(row)
        s.flush()
    return {"summary": _summary(asked, keep, changed, stays), "own": sent, "changed": ["own"] if changed else [], "stays": stays}


def off(s, user_id: int, keep: bool) -> bool:
    row = _row(s, user_id)
    if row is None or row.look is None:
        return False
    if keep:
        _put_on(row, {}, False)
        row.at = db.utcnow()
    return True


def worn(s, user_id: int) -> dict | None:
    row = _on(s, user_id)
    if row is None or row.look is None:
        return None
    look, faults = own_look.checked(_read(row.look))
    if faults:
        return {} if row.rules is None else LOST
    return own_look_card.card(look)


def was_told(user_id: int) -> None:
    with db.session_scope() as s:
        s.execute(update(PersonLook).where(PersonLook.user_id == user_id).values(rules=None))  # the look they have passes none


def now(s, user_id: int, example: bool = False) -> dict | None:
    row = _on(s, user_id)
    text = row and (row.shown if example else row.look)
    return None if text is None else own_look.checked(_read(text))[0]


def how(s, user_id: int) -> str | None:
    row = _row(s, user_id)
    if row is None or row.look is None:
        return None
    look = now(s, user_id)
    return "off" if look is None else "on" if look else "lost"


def page_of(s, user_id: int, name: str) -> own_look_page.Page | None:
    pages = [own_look_page.page(look) for example in (False, True) if (look := now(s, user_id, example))]
    return next((page for page in pages if page and name in (page.name, *page.pictures)), None)


def kept(s, user_id: int) -> list[tuple[str, str]]:
    row = _row(s, user_id)
    return [(which, text) for name, which in WHICH.items() if row and (text := getattr(row, name)) is not None]


def _row(s, user_id: int) -> PersonLook | None:
    return s.scalar(select(PersonLook).where(PersonLook.user_id == user_id))


def _on(s, user_id: int) -> PersonLook | None:
    """The row of a person who can wear a look."""
    return _row(s, user_id) if config.get_settings().own_looks else None


def _read(text: str | None):
    """A look as it was sent. None: there is none, or it cannot be read, and the check says so of what is put on."""
    try:
        return json.loads(text or "null")
    except ValueError:
        return None


def _text(look: dict) -> str:
    return json.dumps(look, ensure_ascii=False)


def _put_on(row: PersonLook, look: dict, back: bool) -> None:
    """1 step back is there after every change but a step back: the look then left is the one that keep alone puts on again, so the
    same call sent twice never goes back and forth."""
    left = row.look or SPOTTERS
    row.before, row.shown = (None, left) if back else (left, _text(look))
    row.look, row.rules = (_text(look), own_look.RULES) if look else (None, None)


# ---------------------------------------------------------------- a look over the look they have

def _over(now, sent) -> tuple[object, list[str]]:
    try:
        out = _laid(now, sent)
    except RecursionError:  # boxes in boxes without end: the check says what is wrong with it
        return sent, []
    if not isinstance(out, dict):
        return out, []
    if isinstance(out.get("art"), dict):  # a picture that no drawing uses any more goes, or a look only ever grows
        drawings = out.get("drawings")
        used = {str(one.get("art")) for one in drawings if isinstance(one, dict)} if isinstance(drawings, list) else set()
        fresh = sent.get("art")
        out["art"] = {name: art for name, art in out["art"].items() if name in used or isinstance(fresh, dict) and name in fresh}
        out = {name: part for name, part in out.items() if name != "art" or part or "art" in sent}
    return out, _not_sent(out, sent)


def _laid(now, sent):
    if not isinstance(sent, dict):
        return sent
    out = dict(now) if isinstance(now, dict) else {}
    for name, part in sent.items():
        if part == BACK:
            out.pop(name, None)
        else:
            out[name] = _laid(out.get(name), part)
    return out


def _not_sent(look: dict, sent: dict, before: str = "") -> list[str]:
    """The parts that were not sent just now, each named as far down as it takes."""
    out: list[str] = []
    for name, part in look.items():
        if name not in sent:
            out.append(f"{before}{name}")
        elif isinstance(part, dict) and isinstance(sent[name], dict):
            out += _not_sent(part, sent[name], f"{before}{name}.")
    return out


def _summary(asked: dict, keep: bool, changed: bool, stays: list[str]) -> str:
    if not keep:
        said = "An example, and nothing is kept yet: send keep: true alone once the person says yes."
    elif not changed:
        said = "Nothing changed: it was so already."
    elif asked.get("back"):
        said = "Back to the look before. keep: true alone puts the one they left on again."
    else:
        said = "Kept, for every chat app and Spotter's own pages."
    return f"{said} Still there from the look they have: {', '.join(stays)}. new: true leaves all of it out." if stays else said
