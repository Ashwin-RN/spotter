"""The sheet that both cards read (app/cards/places.css): its names, which hold the standard look, and that no rule of it holds a value
of a look by itself. How it draws is in tests/browser/test_card_look.py."""
import re

from app import cards, look

SHEET = re.sub(r"/\*.*?\*/", "", (cards.HERE / "places.css").read_text(encoding="utf-8"), flags=re.S)
NAMED, RULES = SHEET.partition("{")[2].partition("}")[::2]
NAMES = dict(re.findall(r"--([\w-]+):\s*([^;]+);", NAMED))


def test_both_pages_have_the_names_before_their_own_sheet():
    for page, own in ((cards.PAGE, "log.css"), (cards.ANSWER_PAGE, "answer.css")):
        sheet = page.partition("<style>\n")[2].partition("</style>")[0]
        assert sheet == "".join((cards.HERE / file).read_text(encoding="utf-8") for file in ("places.css", own))


def test_no_rule_holds_a_colour_a_letter_or_a_time_of_its_own():
    held = re.sub(r"\btransparent\b|[\w-]+(?=:)", "", RULES)  # a property is no value: white-space
    assert not re.search(r"#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|oklch|lab)a?\(|\b(?:white|black|red|gold|blue|gray)\b", held, re.I)
    assert not re.search(r"font-family|serif|system-ui|\"[A-Z]", held)
    assert not re.search(r"(?<![\w-])\d*\.?\d+m?s\b", held)


def test_every_name_a_rule_reads_is_given_a_value():
    own = set(re.findall(r"--([\w-]+):", RULES))
    script = "".join((cards.HERE / file).read_text(encoding="utf-8") for file in ("look.js", "log.js", "answer.js"))
    assert {name for name in re.findall(r"var\(--([\w-]+)", RULES) if name not in NAMES and name not in own and f"--{name}" not in script} == set()


def test_every_rule_stands_under_the_cards_own_root():
    rules = re.sub(r"@keyframes[^{]+\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", RULES)
    for one in re.findall(r"(?:^|[{}])\s*([^{}@]+)\{", rules):
        assert all(".places" in part for part in re.split(r",(?![^()]*\))", one)), one


def test_what_was_just_logged_stands_apart_from_what_came_before_and_an_empty_part_is_seen():
    assert look.contrast(NAMES["mine"], NAMES["before"]) >= look.APART == 3.05 and NAMES["ground"] == look.GROUND
    assert look.contrast(NAMES["track-edge"], NAMES["ground"]) >= 3  # an empty part by its outline, since its fill is near the ground
    for hue in range(0, 360, 5):
        made = look.names("#" + bytes(round(255 * max(0, min(1, abs((hue / 60 + k) % 6 - 3) - 1))) for k in (0, 4, 2)).hex())
        assert look.contrast(made["--mine"], made["--before"]) >= 3, hue
    assert look.contrast(NAMES["soft"], NAMES["ground"]) >= 4.5


def test_no_class_of_it_is_one_of_the_cards_own_sheets():
    """The 2 drawings stand in 1 page, so a name that both had would dress the wrong one."""
    classes = lambda css: set(re.findall(r"\.([a-z][\w-]*)", re.sub(r"/\*.*?\*/|url\([^)]*\)", "", css, flags=re.S)))
    own = "".join((cards.HERE / file).read_text(encoding="utf-8") for file in ("log.css", "answer.css"))
    assert classes(RULES) & classes(own) == set()
