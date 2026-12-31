"""No answer an assistant is given holds an id or a time that is Spotter's own: the row of the account, its sign-in, when a row was
written or changed. Over every function there is, its refusals, and every model of an answer. Settings and the download keep them."""
import inspect

import pytest
from pydantic import BaseModel

from app import mcp_schemas, services
from app.answer_shape import INNER, weighed
from app.services import memory
from tests.conftest import account_id_of, sign
from tests.test_day_facts import ago, ok, send  # noqa: F401 - fixture
from tests.test_mcp import every_result, zoneless  # noqa: F401 - fixture
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def inner(value, path: str = "") -> list[str]:
    """Where a name of INNER stands in an answer, at any depth."""
    if isinstance(value, dict):
        return [f"{path}.{k}" for k in value if k in INNER] + [at for k, v in value.items() for at in inner(v, f"{path}.{k}")]
    return [at for v in value for at in inner(v, path)] if isinstance(value, list) else []


def test_the_names_are_the_five():
    assert INNER == {"sign_in", "account_id", "user_id", "created_at", "updated_at"}


def test_no_answer_of_any_function_holds_one(http, zoneless):  # noqa: F811
    seen = every_result(http, sign())
    assert seen and [name for name, results in seen.items() if not results] == []
    assert [at for name, results in seen.items() for result, _ in results for at in inner(result, name)] == []


def test_no_model_of_an_answer_names_one():
    models = [m for _, m in inspect.getmembers(mcp_schemas, inspect.isclass) if issubclass(m, BaseModel)]
    assert len(models) > 100
    assert [(m.__name__, name) for m in models for name in INNER & set(m.model_fields)] == []


@pytest.mark.parametrize("kind, details", [("measurement", {"kind": "waist", "value": 84}), ("day", {"state": "rest"}),
                                           ("bodyweight", {"kg": 80})])
def test_a_refusal_that_shows_an_entry_holds_none(send, kind, details):  # noqa: F811
    made = ok(send("log", kind=kind, date=ago(1), details=details))
    stale = send("edit_entry", kind=kind, entry_id=made["id"], revision=made["revision"] + 5, notes="x")
    assert "error" in stale and "entry" in stale and inner(stale) == []
    alone = services.get_entry(send.uid, kind, made["id"])
    assert kind == "day" or inner(alone) != []  # the service still has them, for the site


def test_settings_and_the_download_still_have_the_account_s_number(http):
    every = sign()
    http_answer = every_result(http, every)["whoami"][0][0]
    own = services.whoami(account_id_of(every))
    assert {"account_id", "user_id"} <= set(own) and not {"account_id", "user_id"} & set(http_answer)


def test_an_answer_with_nothing_to_leave_out_is_handed_back_itself():
    for answer in (memory.saved_privately(), {"kg": 80.0, "entry": {"id": 1}}):
        assert weighed(answer) is answer
