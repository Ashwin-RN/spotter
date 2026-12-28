"""The question card's page (app/cards, built from tools/question_card): one page with all it needs in it, built from the source that
stands beside it, with its packages' licences. How it draws is in tests/browser/test_answer_page.py; the figures it is handed are in
tests/test_question_card.py."""
import hashlib
import json
import re
from pathlib import Path

from app import cards

SOURCE = Path(__file__).parent.parent / "tools" / "question_card"
FILES = ["package.json", *(f"src/{name}" for name in sorted(p.name for p in (SOURCE / "src").iterdir()))]
TEXT = {name: (SOURCE / name).read_text(encoding="utf-8") for name in FILES}
BUILT = {name: (cards.HERE / name).read_text(encoding="utf-8") for name in ("answer.js", "answer.css")}


def test_the_built_files_are_of_the_source_beside_them():
    """Red after an edit with no build: run tools/question_card/build.mjs."""
    made = hashlib.sha256("".join(f"{name}\n{TEXT[name]}" for name in FILES).encode()).hexdigest()
    assert {name: made in text.partition("\n")[0] for name, text in BUILT.items()} == {"answer.js": True, "answer.css": True}


def test_the_source_loads_nothing_and_reaches_nothing():
    own = "\n".join(text for name, text in TEXT.items() if name.startswith("src/"))
    assert not re.search(r"https?:|url\((?!#)|@import|\bfetch\b|XMLHttpRequest|WebSocket|sendBeacon|localStorage|document\.cookie|\beval\(", own)
    taken = set(re.findall(r"(?:from|import) '([^.'][^']*)'", own))
    assert {name.split("/")[0] for name in taken} == set(json.loads(TEXT["package.json"])["dependencies"])


def test_nothing_built_asks_for_an_address():
    """The packages name addresses in their own error words, and none is ever asked for."""
    assert not re.search(r"url\(|@import", BUILT["answer.css"])
    assert not re.search(r"\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|\bimport\(", BUILT["answer.js"])


def test_a_word_handed_over_is_never_read_as_markup():
    """The only markup put in is the project's own drawing of a body."""
    own = "\n".join(text for name, text in TEXT.items() if name.endswith((".ts", ".tsx")))
    assert re.findall(r"\w*(?:inner|outer)HTML\w*[^}]*\}", own, re.I) == ["dangerouslySetInnerHTML={{ __html: figures }"]


def test_every_package_inside_is_named_with_its_licence_at_its_exact_version():
    wanted, held = json.loads(TEXT["package.json"]), (cards.HERE / "LICENCES.txt").read_text(encoding="utf-8")
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for group in ("dependencies", "devDependencies") for v in wanted[group].values())
    parts = held.split("-" * 80)
    assert len(parts) == 6 and all("MIT License" in part and "Copyright" in part for part in parts)
    assert f"react {wanted['dependencies']['react']}\n" in held and f"react-dom {wanted['dependencies']['react-dom']}\n" in held


def test_each_card_has_an_address_of_its_own():
    assert re.fullmatch(r"ui://spotter/answer-[0-9a-f]{10}\.html", cards.ANSWER_ADDRESS)
    assert cards.address(cards.ANSWER_PAGE + " ", cards.ANSWER_OLDER) != cards.ANSWER_ADDRESS
    assert f"const KEY = '{cards.KEY}';" in TEXT["src/main.tsx"]


def test_the_page_is_one_script_and_one_sheet():
    script = cards.ANSWER_PAGE.partition("<script>\n")[2]
    assert script.count("</script") == 1 and cards.ANSWER_PAGE.count("</style") == 1 and "<!--" not in script
