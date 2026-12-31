"""Every web link Spotter hands out, built in one place.

The origin is the site address from the settings (the origin of MCP_RESOURCE_URL). It never comes
from a request, so a forged Host header cannot change a link. Four pages are open: home, sign_in,
hi_there and setup. consent is the choices page, a sign-up step: a refused assistant call hands it out (consent-and-policy.md).
privacy, health_data and terms are the three policy pages, open to everyone (consent-and-policy.md, K4).
Every other page is behind sign-in, and no link carries an id that grants access, a token
or a secret: a link only says where to go.

    page("progress_lift", lift="Back Squat")  ->  https://<site>/progress/back-squat

lift_page(name) is the same page for a lift of the record, whose name may be in any script or be a sign alone.

delete_page(kind, entry_id) is the one link to a single entry: the page where the person deletes it, which a delete
through the assistant hands out (BACKLOG DELETE-LINK). It carries the entry's kind and id, which grant nothing: the page
is behind sign-in and shows only the signed-in person's own entry. It is not one of NAMES, which name pages alone.

    delete_page("bodyweight", 12)  ->  https://<site>/entries/bodyweight/12/delete

notes_page() is the Private notes page. It is there only once every store has switched, so it is not one of NAMES
either.

view(query) is the page that draws what was asked, there only once every store has switched, too. Its query is
pieces.query's: Spotter's own names, days and ids, never a word the person made up.

    view("show=body&over=1y")  ->  https://<site>/view?show=body&over=1y
"""

import re
from datetime import date
from hashlib import sha256

from app import rules
from app.config import get_settings

# The repository's address, held here once (section L, Landing page). Every link to the repository is built
# from it: the source code link, the README's table and anything after them. No template types it.
REPOSITORY = "https://github.com/Ashwin-RN/spotter"

_PATHS = {
    "home": "/",
    "hi_there": "/hi",  # the short read whoami hands a new person's assistant (contract hi-there.md)
    "sign_in": "/sign-in",
    "consent": "/consent",  # the three boxes (consent-and-policy.md): the link a refused assistant call gives
    "privacy": "/privacy",  # the three policy pages (consent-and-policy.md, appendices A to C)
    "health_data": "/health-data",
    "terms": "/terms",
    "setup": "/setup",  # adding Spotter to the person's own AI, open to everyone
    "settings": "/settings",
    "today": "/today",
    "day": "/day/{date}",
    "progress": "/progress",
    "progress_lift": "/progress/{lift}",
    "goals": "/goals",
    "foods": "/foods",
    "routines": "/routines",
}
NAMES = tuple(_PATHS)


DIGEST = 12  # hex digits of a name's digest in its address: 48 bits, for one person's few hundred lifts


def bare(name: str) -> str:
    """A name's Latin letters and digits alone, its words joined by hyphens: "Back Squat" gives back-squat. Two names
    can have one, and a name in another script has none, so by itself it is an address of nothing: slug decides. It was
    every lift's address once, so a link given out then holds it (web.lift_named)."""
    text = name.casefold().replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def slug(name: str) -> str:
    """A lift's own address, never blank and never another lift's: "Back Squat" gives back-squat, "Farmer's Carry"
    farmers-carry. The bare words stand alone only when they still say the whole name as the matcher reads it
    (rules.name_key), since no two exercises of one person share that key. When they lost something (a letter of another
    script, an accent, an emoji, a sign), the name's digest follows, after a ~, which no bare text holds."""
    text = bare(name)
    if text and rules.name_key(text.replace("-", " ")) == rules.name_key(name):
        return text
    return text + "~" + sha256(" ".join(name.casefold().split()).encode("utf-8", "surrogatepass")).hexdigest()[:DIGEST]


def lift_page(name: str) -> str:
    """The full address of a lift's page, by its name in the record, whatever the name is written in."""
    return page("progress") + "/" + slug(name)


def _day(value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(value).isoformat()  # raises ValueError on anything but a date


def page(name: str, **params) -> str:
    """The full address of a named page. An unknown name, or a missing or extra parameter, raises."""
    if name not in _PATHS:
        raise ValueError(f"No page called {name!r}. Pages: {', '.join(NAMES)}.")
    path = _PATHS[name]
    wanted = set(re.findall(r"{(\w+)}", path))
    if set(params) != wanted:
        raise TypeError(f"Page {name!r} takes {sorted(wanted) or 'no parameters'}, not {sorted(params)}.")
    if "date" in params:
        path = path.format(date=_day(params["date"]))
    if "lift" in params:
        lift = str(params["lift"])
        if not any(ch.isalnum() for ch in lift):  # a lift in the record may be named by a sign alone: lift_page
            raise ValueError("A lift link needs a lift name.")
        path = path.format(lift=slug(lift))
    origin = get_settings().site_origin
    if origin is None:
        raise RuntimeError("Links need MCP_RESOURCE_URL to be set: it gives the site's address.")
    return origin + path


DELETE_PATH = "/entries/{kind}/{entry_id}/delete"
KIND_WORD = re.compile(r"[a-z]+(?:_[a-z]+)*")


def delete_page(kind: str, entry_id: int) -> str:
    """The full address of the page that deletes one entry. kind is a table word (lowercase words joined by _), and
    entry_id a whole number above 0; anything else raises."""
    if not isinstance(kind, str) or not KIND_WORD.fullmatch(kind):
        raise ValueError(f"A delete link needs a kind word, not {kind!r}.")
    if isinstance(entry_id, bool) or not isinstance(entry_id, int) or entry_id < 1:
        raise ValueError(f"A delete link needs an id above 0, not {entry_id!r}.")
    origin = get_settings().site_origin
    if origin is None:
        raise RuntimeError("Links need MCP_RESOURCE_URL to be set: it gives the site's address.")
    return origin + DELETE_PATH.format(kind=kind, entry_id=entry_id)


NOTES_PATH = "/settings/context"
TRACKED_PATH = "/tracked"  # what a person tracks (app/tracked_web.py): not one of NAMES, as no answer hands it out yet


def notes_page() -> str:
    """The full address of the Private notes page, where the person turns notes on and off."""
    origin = get_settings().site_origin
    if origin is None:
        raise RuntimeError("Links need MCP_RESOURCE_URL to be set: it gives the site's address.")
    return origin + NOTES_PATH


VIEW_PATH = "/view"
VIEW_QUERY = re.compile(r"[A-Za-z0-9._=&,:~-]*", re.ASCII)  # what pieces.query writes: nothing that needs quoting


def view(query: str = "") -> str:
    """The full address of the page that draws what query asks, as pieces.query wrote it; with none, today's. Any other
    text raises: no space, quote, slash, percent sign or letter of another script is ever in a link Spotter gives."""
    if not isinstance(query, str) or not VIEW_QUERY.fullmatch(query):
        raise ValueError("A view link takes a query that pieces.query wrote.")
    origin = get_settings().site_origin
    if origin is None:
        raise RuntimeError("Links need MCP_RESOURCE_URL to be set: it gives the site's address.")
    return origin + VIEW_PATH + (f"?{query}" if query else "")
