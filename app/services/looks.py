"""A person's own look (app/look.py, contract own-look.md), read and kept. It is rows of their answers (app/want_store.py), a row a
choice they made, by its field with KEPT_AS before it.

of(s, user_id) -> Look     in one read. No row, or one with no answer, is the standard choice.
beside(s, user_id) -> (Wants, Look)
                           their answers to the set-up and their look, in one read for both: a page that needs both reads once.
off(user_id, card)         whether the person wants no card of a sort, log or question. It never raises: a card is then drawn.
none_of(user_id)           the sorts of card that the person wants none of, in one read.
as_read(row)               a kept choice as the export says it: (what it is of, the choice).
set_look(user_id, data, by) -> dict
    data: the choices to change (Look.asked), keep, and standard: true for every choice back to today's look.
    Returns {summary, look, changed, seen, links[, dry_run]}, or {error, message, fix}. look: every choice as it then stands. seen: those
    this call spoke of that an example can show. dry_run: true without keep, when nothing is written and the answer is of an example.
    What needs no example is kept at once, with no keep: standard, and cards by itself.
told(out) -> Look          the look that set_look's answer speaks of, for the example.
drawn_anew(out) -> bool    whether that answer is of anything that can be seen in an example."""
import logging

from sqlalchemy import select

from app import calllog, db, links, look, rules, users
from app.look import COUNTED, FIELDS, KEPT_AS, STANDARD, Look
from app.services import lifts, memory, targets, wants
from app.services.common import check_by, check_data, check_write_limit, error, lock_user, no_account
from app.want_store import PersonWant

log_ = logging.getLogger("spotter.cards")

NAMES = {KEPT_AS + field: field for field in FIELDS}
SAID = {"colour": "colour", "hide": "left out", "lead": "first", "chart": "the day so far", "size": "after a log", "cards": "when a card comes"}
STANDARD_IS = "standard"
CARDS_ARE = {"always": "A card comes after a log and with a question.", "questions": "A card comes only with a question.", "never": "No card comes."}


def of(s, user_id: int) -> Look:
    rows = s.execute(select(PersonWant.name, PersonWant.answer).where(PersonWant.user_id == user_id, PersonWant.name.in_(NAMES)))
    return look.of({NAMES[name]: answer for name, answer in rows})


def beside(s, user_id: int) -> tuple[wants.Wants, Look]:
    asked, answers = wants.with_every_row(s, user_id)
    return asked, look.of({NAMES[name]: answer for name, answer in answers.items() if name in NAMES})


def off(user_id: int, card: str) -> bool:
    try:
        with db.new_session() as s:
            return not of(s, user_id).draws(card)
    except Exception as err:  # noqa: BLE001 - no answer fails for its card
        log_.error("A look could not be read: %s.", calllog.crash_text(err))
        return False


def none_of(user_id: int) -> frozenset[str]:
    with db.new_session() as s:
        held = of(s, user_id)
    return frozenset(card for card in look.DRAWS["always"] if not held.draws(card))


def as_read(row: PersonWant) -> tuple[str, str]:
    field = NAMES[row.name]
    return f"Look of the cards: {SAID[field]}", row.answer or STANDARD_IS


def set_look(user_id: int, data: dict | None, by: str) -> dict:
    data, err = check_data(data)
    if err := err or check_by(by):
        return err
    asked = {**data}  # the caller keeps its own
    at_once = asked.get("standard") is True or asked.keys() == {"cards"}
    flags = {"keep": asked.pop("keep", at_once), "standard": asked.pop("standard", False)}
    if wrong := [name for name, value in flags.items() if not isinstance(value, bool)]:
        return error("invalid_field", f"{wrong[0]} is true or false.", "Send true, or leave it out.")
    if flags["standard"] and asked:
        return error("invalid_field", "standard puts every choice back, so it goes alone.", "Send standard: true by itself, then the new choices.")
    if not asked and not flags["standard"]:
        return error("nothing_to_change", "No choice was given.", f"Give one of: {', '.join(look.TAKES)}, or standard: true.")
    keep = flags["keep"]
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if limited := check_write_limit(s, user.id):
            return limited
        now = of(s, user.id)
        values, errors = (now.back(), []) if flags["standard"] else now.asked(asked)
        if errors:
            return rules.combine(errors)
        if keep:
            wants.keep(s, user.id, {KEPT_AS + field: value for field, value in values.items()})
        then = now.with_(values)
        of_this = [field for field in FIELDS if flags["standard"] or field in values or field in asked or field == "hide" and "show" in asked]
        leads = next((word for word in then.order if COUNTED[word] not in memory.unsaid(s, user.id, users.today_for(user))), None)
        said = [_state(then, bool(values), keep, of_this), _words(then, leads), *_notes(targets.settings(user), then, leads, of_this)]
        return {"summary": " ".join(said), "look": _shown(then), "changed": [*values], "seen": [field for field in of_this if field != "cards"],
                **({} if keep else {"dry_run": True}), "links": {"settings": links.page("settings")}}


def _shown(held: Look) -> dict:
    return held._asdict() | {"colour": held.colour or "standard", "hide": [*held.hide]}


def told(out: dict) -> Look:
    held = out["look"]
    return Look(**held | {"colour": None if held["colour"] == "standard" else held["colour"], "hide": tuple(held["hide"])})


def drawn_anew(out: dict) -> bool:
    return bool(out["seen"])


def _state(held: Look, changed: bool, keep: bool, of_this: list[str]) -> str:
    if not keep:
        return f"{'Nothing' if of_this == ['cards'] else 'An example, and nothing'} is kept yet: send the same with keep true once the person says yes."
    if not changed:
        return "Nothing changed: it was so already."
    return "Back to the standard look." if held.standard else "Kept, for every chat app and Spotter's own pages."


def _words(held: Look, leads: str | None) -> str:
    """Every choice as it stands, in sentences. leads: what does, with what a limit note holds back passed over."""
    left_out = f" Left out: {lifts._joined([*held.hide])}." if held.hide else ""
    return (f"Colour: {held.colour or 'the standard ones'}. A meal's card: {f'{leads} first, ' if leads else ''}as a {held.chart}.{left_out} "
            f"After a log: {'the whole card' if held.size == 'full' else 'a short card, with no graph'}. {CARDS_ARE[held.cards]}")


def _notes(goals: dict, held: Look, leads: str | None, of_this: list[str]) -> list[str]:
    """What the person would not expect of the choices this call spoke of."""
    out = []
    if "colour" in of_this and held.colour and look.lifted(held.colour):
        out.append("That colour is too dark to see on black, so the closest that can be seen is drawn: say so.")
    if "hide" in of_this and held.hide:
        out.append("Leaving out is of the drawing: you may still say these figures. If they never want to hear them, save a limit note too.")
    if {"hide", "lead"} & {*of_this} and leads != held.leads:
        out.append(f"A limit note of theirs holds {held.leads} back, so it is on no card: say so.")
    if {"hide", "lead"} & {*of_this} and leads not in (None, STANDARD.lead) and goals[targets.OF[COUNTED[leads]].column] is None:
        out.append(f"With no {leads} goal, {leads} is on the card only when they give its grams themselves: say so, and offer the goal.")
    if "cards" in of_this and held.cards != "always":
        out.append("An app may show an empty card until a new chat is opened.")
    return out
