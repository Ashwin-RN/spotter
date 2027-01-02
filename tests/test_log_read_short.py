"""The log read goes out without its nulls: an assistant reads every character of it, and a field with nothing in it says
nothing. The service keeps them, as the pages read it, and every other function's answer keeps them too. Asked for through the
connector, whose helper checks that the text and the structured copy are the same. Synthetic data only; no network."""
import json
from datetime import date

import pytest
from sqlalchemy import select

from app import db, mcp_server
from app.answer_shape import weighed
from app.models import CallLog
from app.services import log as log_service
from evals.sixteen_weeks import sixteen_weeks
from tests.test_first_chat_gaps import ok, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import raw
from tests.test_undo_that import LOGS, chat  # noqa: F401 - a fixture

from .test_web import seam, web_client  # noqa: F401 - fixtures


def nulls(answer, at="") -> list[str]:
    """Where an answer holds null."""
    if isinstance(answer, (dict, list)):
        inside = answer.items() if isinstance(answer, dict) else enumerate(answer)
        return [found for name, value in inside for found in nulls(value, f"{at}.{name}")]
    return [at] if answer is None else []


def differences(sent, whole, at="") -> list[str]:
    """Where what was sent is not the whole answer less its nulls: a field gone that held something, one that is new, or one
    that says something else."""
    if isinstance(sent, dict) and isinstance(whole, dict):
        gone = [f"{at}.{name} gone" for name, value in whole.items() if value is not None and name not in sent]
        return gone + [x for name, value in sent.items() for x in (
            differences(value, whole[name], f"{at}.{name}") if name in whole else [f"{at}.{name} new"])]
    if isinstance(sent, list) and isinstance(whole, list) and len(sent) == len(whole):
        return [x for n, pair in enumerate(zip(sent, whole)) for x in differences(*pair, f"{at}.{n}")]
    return [] if sent == whole else [f"{at}: {sent!r} is not {whole!r}"]


@pytest.mark.parametrize("days", (1, 7, 14))
def test_the_log_read_holds_no_null_and_every_figure_it_had(chat, days):
    assert "error" not in sixteen_weeks(chat.uid)
    whole = weighed(log_service.get_log_page(chat.uid, climbs=True, days=days))
    sent = ok(chat("get_log", days=days))
    assert nulls(whole) and nulls(sent) == []
    assert differences(sent["days"], whole["days"]) == []
    assert sent["totals"] == whole["totals"] and sent["summary"] == whole["summary"]
    assert differences(sent["standing"], whole["standing"]) == []


def test_each_kind_of_entry_and_an_empty_day_read_back(chat):
    """Every kind with as little said of it as can be: what the library checks the answer against lets each null be left out."""
    ok(chat("log", items=list(LOGS.values())))
    [day, empty] = (sent := ok(chat("get_log", days=2)))["days"]
    assert nulls(sent) == [] and differences(sent["days"], weighed(
        log_service.get_log_page(chat.uid, climbs=True, days=2))["days"]) == []
    [food] = [entry for meal in day["food"]["meals"].values() for entry in meal]
    assert food["kcal"] == 300 and "protein_g" not in food
    assert day["weigh_in"]["kg"] == 80 and day["climbs"] and day["kind_of_day"]
    assert "weigh_in" not in empty and empty["sessions"] == empty["measurements"] == empty["cardio"] == []


def test_the_size_kept_is_of_what_was_sent(site):
    client, token, _, _ = site
    text = raw(client, token, "get_log")
    with db.session_scope() as s:
        assert s.scalar(select(CallLog.result_bytes).where(CallLog.function == "get_log")) == len(text.encode())


def test_the_last_page_says_so_with_no_before(chat, monkeypatch):
    sent = ok(chat("get_log"))
    assert sent["complete"] is False and sent["before"]
    monkeypatch.setattr(log_service, "oldest_day", lambda user, s: date.max)
    sent = ok(chat("get_log"))
    assert sent["complete"] is True and "before" not in sent


def test_the_card_and_the_labels_read_the_whole_answer(chat, monkeypatch):
    read = []
    call = mcp_server.Wrapper._call

    async def with_both(self, *given):
        self.cards = self.diagnostics = True
        return await call(self, *given)
    monkeypatch.setattr(mcp_server.Wrapper, "_call", with_both)
    monkeypatch.setattr(mcp_server, "_label", lambda function, sent, result: read.append(result))
    monkeypatch.setitem(mcp_server.CARDS, "get_log", (
        lambda account, name, answer, began: read.append(answer), *mcp_server.CARDS["get_log"][1:]))
    ok(chat("get_log"))
    assert len(read) == 2 and all(nulls(answer) for answer in read)


def test_every_other_function_still_sends_its_nulls(site):
    client, token, uid, _ = site
    assert mcp_server.NULLS_LEFT_OUT == ("get_log",)
    assert nulls(json.loads(raw(client, token, "whoami")))
    [row] = json.loads(raw(client, token, "write_log", items=[LOGS["cardio"]]))["results"]
    edited = json.loads(raw(client, token, "edit_entry", kind="cardio", entry_id=row["id"], revision=row["revision"], minutes=40))
    assert nulls(edited["after"])


def test_a_field_an_answer_has_to_hold_and_cannot_be_null_is_still_needed():
    """Only what can be null can be left out."""
    from pydantic import BaseModel, ValidationError

    from app.mcp_schemas import nulls_left_out

    class Inner(BaseModel):
        kg: float
        note: str | None

    class Outer(BaseModel):
        rows: list[Inner]
        last: Inner | None

    short = nulls_left_out(Outer)
    short.model_validate({"rows": [{"kg": 1}]})
    for wrong in ({}, {"rows": [{"note": "x"}]}, {"rows": [{"kg": None}]}):
        with pytest.raises(ValidationError):
            short.model_validate(wrong)
    assert nulls_left_out(short) is short
