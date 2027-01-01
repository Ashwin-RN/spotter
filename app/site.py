"""The public pages (PAGES), and the frame that sign-in, the choices, the policies and the messages to a person signed out share with them
(templates/site, static/site). The signed-in pages have a frame and a sheet of their own: signed_in.html and static/site/signed-in.css.

What a page says and does lives in its template, the views in web.py, and how each app adds Spotter in site_apps.py. Here: the
files' addresses with their versions, the public pages' names, and the values the pages share."""
import re
from hashlib import sha256
from pathlib import Path

from markupsafe import Markup, escape

from app.site_apps import APPS, LAST_CHECKED, LINES, PICTURES

FOLDER = Path(__file__).resolve().parent / "static" / "site"
# Each sheet and script by name: its address, with a version read once, when the app starts, off the file's own bytes. A
# browser keeps a file for an hour, so a changed one needs a new address.
FILES = {path.name: f"/static/site/{path.name}?v={sha256(path.read_bytes()).hexdigest()[:12]}"
         for path in sorted(FOLDER.iterdir()) if path.suffix in (".css", ".js")}

# The pages a visitor goes through, in order, as every foot lists them: (address, name).
PAGES = (("/", "Home"), ("/setup", "Set up"), ("/hi", "First day"), ("/faq", "Questions"), ("/why", "Why Spotter"),
         ("/what-it-can-do", "What it can do"), ("/food-photos", "Food photos"))

# The bar's menu, the same on every page a visitor meets: (where it goes, its name). The first 4 are parts of Home's story
# (site/story.html), which its script cuts to; from another page the browser opens Home there.
MENU = (("/#your-day", "Your day"), ("/#switch-ai", "Switch AI"), ("/#progress", "Progress"), ("/#price", "Price"),
        ("/why", "Why Spotter"), ("/what-it-can-do", "What it can do"), ("/hi", "First day"), ("/faq", "Questions"))

# What stands for the address on a server that has none yet. Its pages say so too (the macro notice in site/parts.html).
NO_ADDRESS = "https://your-server/mcp"


def yours(text) -> str:
    """The app's own words as the public pages say them: "your AI", one name for one thing."""
    for old, new in (("Your assistant", "Your AI"), ("your assistant", "your AI"), ("the assistant you connect", "the AI you connect")):
        text = text.replace(old, new)
    return text


# A web address said in a sentence, with no https before it: claude.ai/customize/connectors.
SAID_ADDRESS = re.compile(r"\b(?:[a-z]+\.)+(?:ai|com)(?:/[a-z]+)*")


def linked(text: str) -> Markup:
    """A sentence as a page draws it, each web address said in it a link to that address."""
    return Markup(SAID_ADDRESS.sub(lambda said: f'<a href="https://{said[0]}" target="_blank" rel="noreferrer">{said[0]}</a>',
                                   str(escape(text))))


def apps(mcp_url: str | None) -> dict:
    """What Set up and Home's story say of adding Spotter, for this server: its address, the apps and the lines for a terminal."""
    address = mcp_url or NO_ADDRESS
    return {"address": address, "apps": APPS, "pictures": PICTURES,
            "lines": [(key, tool, line.replace("{address}", address)) for key, tool, line in LINES],
            "checked": f"{LAST_CHECKED.day} {LAST_CHECKED:%B %Y}"}
