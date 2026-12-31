"""The import page in the signed-in look: its panels, the 2 sides of a held day, and what its script draws and hides."""
import re
from pathlib import Path

from app import web
from app.services import import_file
from tests.test_pages_text import parse
from tests.test_rebirth_import_page import PAGE, batch_of, imported, ok, person, post, seam, sent, shown, site, switched, web_client, weigh  # noqa: F401 - fixtures

STATIC = Path(web.HERE) / "static"
SHEET = (STATIC / "site" / "signed-in.css").read_text(encoding="utf-8")
SCRIPT = (STATIC / "import.js").read_text(encoding="utf-8")


def main_of(page: str):
    [main] = parse(page).find_all("main")
    return main


def test_the_page_has_1_title_a_way_back_and_a_heading_in_each_panel(site):
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-14", 80))
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 81), weigh("2026-12-15", 81))))
    for address in (PAGE, f"{PAGE}?batch={batch}", f"{PAGE}?batch={batch}&review=1"):
        main = main_of(client.get(address).text)
        assert [h.text() for h in main.find_all("h1")] == ["Import"]
        back = main.elements()[0]
        assert [(a.attrs["href"], a.text()) for a in back.find_all("a")] == [("/settings", "Settings")]
        panels = [p for p in main.iter() if "panel" in p.classes]
        assert panels and all(p.find_all("h2") for p in panels), address


def test_a_held_day_marks_the_side_that_stands_and_says_it(site):
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-14", 80))
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 81))))
    for choice, marked, said in (("spotter", [True, False], "Spotter's kept"), ("file", [False, True], "the file's in their place"),
                                 ("both", [True, True], "both kept")):
        if choice != "spotter":
            ok(import_file.choose(uid, batch, shown(uid, batch)["version"], "all", None, None, choice))
        main = main_of(client.get(f"{PAGE}?batch={batch}&review=1").text)
        [day] = main.find_all("div", "side-by-side")
        assert ["is-kept" in side.classes for side in day.elements()] == marked, choice
        assert f"Now: {said}." in main.text()


def test_what_the_script_hides_is_hidden():
    """The script hides the units of pasted rows, and a wide file's columns behind their button: a grid may not bring one back."""
    assert "pasteUnits.hidden = true" in SCRIPT
    assert re.search(r"\[hidden\] \{ display: none !important; \}", SHEET)


def test_every_place_the_page_and_its_script_name_for_the_look_has_a_rule():
    page = (Path(web.HERE) / "templates" / "import_file.html").read_text(encoding="utf-8")
    ruled = set(re.findall(r"\.([a-z][\w-]*)", re.sub(r"/\*.*?\*/", "", SHEET, flags=re.S)))
    for name in ("drop-zone", "drop-title", "warn-line", "side-by-side", "held-days", "examples", "is-kept"):
        assert name in page and name in ruled, name
    for name in ("map-file", "map-units", "map-names", "map-meals", "map-notes", "map-stack", "map-pairs", "own-controls", "is-over"):
        assert name in SCRIPT and name in ruled, name


def test_on_a_phone_a_choice_takes_the_whole_width_and_a_row_stands_by_itself():
    phone = SHEET[SHEET.index("import_file.html, the import"):]
    phone = phone[phone.index("@media (max-width: 719px)"):]
    assert ".map-pairs td:last-child { min-width: 0; }" in phone and "grid-template-columns: minmax(0, 1fr) auto" in phone
    assert ".map-stack select { width: 100%" in SHEET
