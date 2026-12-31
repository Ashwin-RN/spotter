"""What the call log may write of a call (docs/contracts/trace.md, decision 5): every name the list an app reads shows, the fields of
each kind among them, and never a value. Over /mcp, in process."""
import itertools
import json

from app import agent_text, calllog, log_shape, shapes
from app.models import CallLog
from tests.test_asked_once import every_name
from tests.test_day_facts import ago, ok, send  # noqa: F401 - fixture
from tests.test_mcp import tool_list
from tests.test_rebirth_activity_surfaces import listed
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_trace import last, rows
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


# ================================================================ what was said in a field, and the call's row

WORD, NUMBER = "zorbwort", 7319045826013  # they stand nowhere else in a row: no clock, count or random id holds either
OF_THE_CALL = {"id", "started_at", "ms", "result_bytes", "request_id"}  # these differ between any 2 calls
SQUAT = {"movement": "squat", "weight_kg": 61, "reps": 5}
WHOLE = {  # a call of each kind that is written, less the field under test. A kind with such a field and no line here fails
    "lifts": {"parts": [SQUAT, SQUAT], "details": {"occurred_at": "17:30"}},
    "cardio": {"parts": [{"movement": "tennis", "minutes": 30}]},
    "climb": {"details": {"scale": "french", "grade": "6a", "completed": True}},
    "taken": {"details": {"count": 1}},
    "thing": {"details": {"unit": "mg"}},
    "exercise": {"details": {"main": ["chest"], "from": "said"}},
}
OF_NO_DAY = {"thing", "exercise"}


def taken_values(name, field) -> list:
    """2 values the field takes, read from how the code keeps it."""
    kept = next((row for row in shapes.DETAILS if row.name == name), None)
    field = field if isinstance(field, dict) else {}
    if kept is not None and kept.states:
        return [state.word for state in kept.states[:2]]
    if kept is not None and kept.kept == shapes.FLAG:
        return [True, False]
    if (kept is not None and kept.kept == shapes.AMOUNT) or field.get("type") == "number":
        return [2, 3]
    if field.get("type") == "array":
        return [[word] for word in field["items"]["enum"][:2]]
    if "enum" in field:
        return field["enum"][:2]
    return ["18:30", "18:45"] if name in agent_text.WHEN_WORDS else [WORD, f"{WORD} two"]


def test_no_part_of_a_row_holds_what_was_said_in_a_field_only_the_list_shows(send):  # noqa: F811
    """Each such field of each kind is sent a word that stands nowhere else, whatever its type, and a number of that sort where
    it takes a number: no column holds them. Then 2 values it takes, both written: the 2 rows are the same, so neither says
    which was sent. That is how a flag, a choice of a few and a time are told, which take no word of the test's own."""
    own = {name for tool in listed(send.client, send.token).values() for name in every_name(tool["inputSchema"])}
    shown = {name for tool in tool_list(send.client, send.token) for name in every_name(tool["inputSchema"])} - own
    number, reached = itertools.count(1), set()

    def row_of(kind, place, name, value, written=False) -> dict:
        n = next(number)
        sent = {"kind": kind, **json.loads(json.dumps(WHOLE[kind]))}
        details = sent.setdefault("details", {})
        if kind in ("taken", "thing", "exercise"):
            details["name"] = f"zorb {n}"
        if kind == "exercise":  # the muscles are of a lift that is there
            ok(send("log", kind="lifts", date=ago(n), parts=[{**SQUAT, "movement": f"zorb {n}"}], details={"own": [f"zorb {n}"]}))
        (sent["parts"][-1] if place == "parts" else details)[name] = value
        before = len(rows())
        out = send("log", **sent, **({} if kind in OF_NO_DAY else {"date": ago(n)}))
        assert not written or "error" not in out, (kind, name, value, out)
        assert len(rows()) == before + 1
        row = {column.key: getattr(last(), column.key) for column in CallLog.__table__.columns}
        assert name in calllog.known_names() and name in row["tried"], (kind, name, row["tried"])
        held = [key for key, of_row in row.items() if "zorb" in str(of_row).lower() or str(NUMBER) in str(of_row)]
        assert not held, (kind, name, held)
        return {key: of_row for key, of_row in row.items() if key not in OF_THE_CALL}

    for kind in (*log_shape.FOLDED_KINDS, "context"):
        page = send("guide", topic=kind)
        for place, fields in (("parts", page.get("parts", {}).get("fields", {})), ("details", page["details"].get("properties", {}))):
            for name in sorted(shown & set(fields)):
                reached.add(name)
                values = taken_values(name, fields[name])
                for value in (WORD, [WORD], *([NUMBER] if values == [2, 3] else [])):
                    row_of(kind, place, name, value)
                one, other = (row_of(kind, place, name, value, written=True) for value in values)
                assert one == other, (kind, name)
    assert shown and reached == shown
