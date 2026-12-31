"""own_look.csv of a Spotter export on the import page, in Chromium: said as what it is, and never brought in. Synthetic data only."""
import json
from pathlib import Path

import pytest

from app import db
from app.look_store import PersonLook
from app.services import export, looks

from .test_import_p5 import zip_of
from .test_import_page import ok, pick, tags

GAME = json.loads((Path(__file__).parents[1] / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))["eight-bit"]


@pytest.mark.parametrize("alone", [False, True])
def test_the_look_of_an_export_is_named_as_not_imported_and_nobody_is_asked_what_it_is(page, served, make_user, alone):
    them = make_user(time_zone="UTC").id
    ok(looks.set_look(them, {"own": GAME, "keep": True}, "claude"))
    files = ok(export.export_data(them))["files"]
    if alone:  # out of its folder, with no list of files beside it, and renamed by the device
        pick(page, "own_look (1).csv", files["own_look.csv"].encode("utf-8"), "text/csv")
    else:
        pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}
    shown = page.page.inner_text("#import-map")
    assert "Not imported: the look your assistant made for you" in shown and "another file" not in shown
    with db.new_session() as s:
        assert s.query(PersonLook).filter_by(user_id=served.user_id).count() == 0
