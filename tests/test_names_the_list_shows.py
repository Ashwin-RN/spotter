"""What the call log may write of a call (docs/contracts/trace.md, decision 5): every name the list an app reads shows, the fields of
each kind among them, and never a value. Over /mcp, in process."""
import json

from app import calllog
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_trace import last
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def test_the_fields_of_a_kind_are_written_by_name_and_never_by_value(send):  # noqa: F811
    for sent, tried in (
            ({"kind": "exercise", "details": {"name": "Zorb Fly", "main": ["chest"], "also": ["shoulders"], "from": "said"}},
             "details{also,from,main,name} kind"),
            ({"kind": "taken", "date": ago(1), "details": {"name": "Zorb pill", "count": 2, "form": "tablet"}},
             "date details{count,form,name} kind"),
            ({"kind": "lifts", "date": ago(1), "parts": [{"movement": "squat", "weight_kg": 61, "reps": 5, "rest_s": 97, "side": "left"}]},
             "date kind parts[1]{movement,reps,rest_s,side,weight_kg}")):
        send("log", **sent)
        assert last().tried == tried and "other" not in last().tried, sent
        assert not [word for word in ("Zorb", "chest", "tablet", "97", "left") if word in json.dumps(last().tried)]


def test_a_name_no_list_shows_is_still_counted_and_never_written(send):  # noqa: F811
    send("log", kind="exercise", details={"name": "Zorb Fly", "main": ["chest"], "zorbed": 1})
    assert last().tried == "details{main,name} kind other[1]"


def test_a_page_s_row_holds_no_more_names_than_before():
    """A page sends its fields at the top, so a field that is only inside log's details is no field of its form."""
    inside = {"main", "also", "follow", "count", "form"}
    assert inside <= calllog.known_names() and not inside & calllog.known_names(page=True)
