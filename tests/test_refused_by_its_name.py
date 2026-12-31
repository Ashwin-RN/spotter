"""A field that a kind of write_log does not take is refused in that kind's own name. Over /mcp, in process."""
import pytest

from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


@pytest.mark.parametrize("kind, details", [("exercise", {"name": "Zorb Fly", "main": ["chest"], "from": "said"}),
                                           ("thing", {"name": "zinc", "unit": "mg", "follow": "true"})])
def test_a_kind_of_no_day_refuses_a_date_in_its_own_name(send, kind, details):  # noqa: F811
    alone = send("log", kind=kind, date=ago(1), details=details)
    among = send("log", items=[{"kind": kind, "date": ago(1), "details": details}, {"kind": "bodyweight", "details": {"kg": 80}}])
    assert alone["error"] == among["error"] == "invalid_field"
    assert alone["message"] == f"'date' is not a field of {kind}." and among["message"] == f"items[0]: {alone['message']}"
    assert alone["fix"].startswith(f"{kind} takes: name, ") and among["fix"].startswith(f"{kind} takes: name, ")
    assert "None" not in str(alone) + str(among)
