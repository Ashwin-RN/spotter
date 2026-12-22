"""Every web link Spotter hands out, built in one place.

The origin is the site address from the settings (the origin of MCP_RESOURCE_URL). It never comes
from a request, so a forged Host header cannot change a link. Three pages are open: home, sign_in and
hi_there. consent is the choices page, a sign-up step: a refused assistant call hands it out (consent-and-policy.md).
privacy, health_data and terms are the three policy pages, open to everyone (consent-and-policy.md, K4).
Every other page is behind sign-in, and no link carries an id that grants access, a token
or a secret: a link only says where to go.

    page("progress_lift", lift="Back Squat")  ->  https://<site>/progress/back-squat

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


def slug(name: str) -> str:
    """A lift name as it appears in a link: "Back Squat" gives back-squat, "Farmer's Carry" farmers-carry."""
    text = name.casefold().replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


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
        lift = slug(str(params["lift"]))
        if not lift:
            raise ValueError("A lift link needs a lift name.")
        path = path.format(lift=lift)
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
