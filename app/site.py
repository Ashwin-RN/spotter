"""The public pages: Home, Set up, First day and Questions, and the frame that sign-in, the choices, the policies and every
message share with them (templates/site, static/site). The signed-in pages keep base.html and style.css.

What a page says and does lives in its template, the views in web.py, and how each app adds Spotter in site_apps.py. Here: the
files' addresses with their versions, the public pages' names, and the values the pages share."""
import re
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from app.site_apps import APPS, LAST_CHANGED, LINES, PICTURES

FOLDER = Path(__file__).resolve().parent / "static" / "site"
# Each sheet and script by name: its address, with a version read once, when the app starts, off the file's own bytes. A
# browser keeps a file for an hour, so a changed one needs a new address.
FILES = {path.name: f"/static/site/{path.name}?v={sha256(path.read_bytes()).hexdigest()[:12]}"
         for path in sorted(FOLDER.iterdir()) if path.suffix in (".css", ".js")}

# The pages a visitor goes through, in order, as every foot lists them: (address, name).
PAGES = (("/", "Home"), ("/setup", "Set up"), ("/hi", "First day"), ("/faq", "Questions"))

# The bar's menu, the same on every page a visitor meets: (where it goes, its name). The first 4 are parts of Home's story
# (site/story.html), which its script cuts to; from another page the browser opens Home there.
MENU = (("/#your-day", "Your day"), ("/#switch-ai", "Switch AI"), ("/#progress", "Progress"), ("/#price", "Price"),
        ("/hi", "First day"), ("/faq", "Questions"))

# What stands for the address on a server that has none yet. Its pages say so too (the macro notice in site/parts.html).
NO_ADDRESS = "https://your-server/mcp"

# First day's first 3 things to say, by their titles in web.FIRST_DAY, each under the page's own shorter name. The rest fold.
HEAD_START = (("Where you are", "Where you stand."), ("Where you're going", "A goal with a date."),
              ("What you've done", "Your old data."))

# Questions' doubts and their answers, in the page's order: (its place, its heading, the pairs). ANSWERS is how many, said on 2 pages.
QUESTIONS = (
    ("before", "Before you add it", (
        ("Do I install an app?", "No. Spotter plugs into the AI app you already use."),
        ("What does it cost?", "Nothing, for early adopters. Some AI apps only take connectors on a paid plan."),
        ("Does it work on my phone?", "With Claude, yes. Add it on a computer first."),
    )),
    ("who", "Who sees your log", (
        ("Who can read it?", "You, your AI and the company behind it. The person who runs Spotter can reach the "
         "database, which Railway hosts."),
        ("Can my AI delete things?", "You get a link and press delete, unless Settings says otherwise. A note about you goes at once when you say so, "
         "and can be brought back."),
        ("Can I leave?", "Yes. Download your log and delete your account. Your AI keeps its chats."),
    )),
    ("trust", "What to trust", (
        ("Which numbers are estimates?", "Food your AI had to guess, which is marked. Also cardio calories, "
         "maintenance and one-rep max."),
        ("Is it medical advice?", "No. It's a log."),
        ("Who runs it?", "One person. The code is open to read."),
    )),
)
ANSWERS = sum(len(pairs) for _, _, pairs in QUESTIONS)

# When something looks wrong: (what a person meets, what to do). CAPPED joins them only while new accounts are capped.
HELP = (
    ("Your AI does not know Spotter.", "Check that Spotter is connected and switched on in your AI's settings. Then start a new "
     "chat: one that was open before does not see it."),
    ("It cannot connect, or asks you to sign in again.", "Disconnect Spotter in your AI's settings, then connect it again with "
     "the same Google account. Your log is kept on Spotter, so nothing is lost."),
    ("It gives you a link before it logs anything.", "Spotter needs your choices first. Open the link, sign in and tick the "
     "boxes. Then ask again in the chat."),
    ("Your log looks empty.", "You are likely signed in with another Google account. Settings shows the email of the one you "
     "are using."),
    ("The day is wrong.", "Tell your AI which city you are in. Spotter counts today by it."),
    ("Something was logged wrong, or deleted.", "Say so in the chat. Fix or undo, under What you can say, has the words."),
    ("It says to wait.", "A lot was asked for in a short time. Wait as long as it says, then ask again."),
)
CAPPED = ("You cannot make an account today.", "New accounts are capped each day. Try again after midnight UTC.")


def yours(text) -> str:
    """The app's own words as the public pages say them: "your AI", one name for one thing."""
    for old, new in (("Your assistant", "Your AI"), ("your assistant", "your AI"), ("the assistant you connect", "the AI you connect")):
        text = text.replace(old, new)
    return text


def quoted(text) -> str:
    """What stands between `backticks`, between quote marks."""
    return re.sub(r"`([^`]+)`", r'"\1"', text)


def filled(value, address: str):
    """A row of site_apps with this server's own address wherever it says {address}."""
    if isinstance(value, str):
        return value.replace("{address}", address).replace("{address_in_a_link}", quote(address, safe=""))
    if isinstance(value, dict):
        return {key: filled(one, address) for key, one in value.items()}
    return tuple(filled(one, address) for one in value)


def apps(mcp_url: str | None) -> dict:
    """What Home and Set up say of each app, for this server."""
    address = mcp_url or NO_ADDRESS
    return {"address": address, "apps": filled(APPS, address), "lines": filled(LINES, address), "pictures": PICTURES,
            "changed": f"{LAST_CHANGED.day} {LAST_CHANGED:%B %Y}"}


def first_day(items: list[dict], groups: list[tuple], shown: dict[str, str], capped: bool) -> dict:
    """First day's words, laid out: the 3 things to say first and the ones that fold, one line to say for each of shown (its
    name: the line) with the rest folded under their groups, and the help."""
    by_title, first = {item["title"]: item for item in items}, [title for _, title in HEAD_START]
    return {"start": [(name, by_title[title]) for name, title in HEAD_START if title in by_title],
            "later": [item for item in items if item["title"] not in first], "shown": shown,
            "more_to_say": [(label, [row for row in rows if row[0] not in shown.values()]) for label, rows in groups],
            "help_lines": HELP + ((CAPPED,) if capped else ())}
