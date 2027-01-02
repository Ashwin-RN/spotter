"""What is logged lists the fields of the areas that hold something, and of no other. Made-up data, no network."""
from app import services
from tests.test_undo_that import LOGS, chat, logged, seam, site, switched, web_client  # noqa: F401 - fixtures


def test_what_is_logged_lists_the_fields_of_an_area_that_holds_something_and_of_no_other(chat):  # noqa: F811
    logged(chat, LOGS["food"])
    areas = services.what_is_logged(chat.uid)["areas"]
    assert {a["area"] for a in areas if a["entries"]} >= {"food"}
    assert [a["area"] for a in areas if bool(a["entries"]) != bool(a["fields"])] == []
    assert all(a["meaning"] for a in areas)
    told = services.get_data(chat.uid, {"area": "cardio", "fields": ["minutes"]})  # what has none can still be asked for
    assert "error" not in told and told["rows"] == []
