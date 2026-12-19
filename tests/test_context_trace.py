import json

import pytest

from app.context_trace import PilotTrace, report


def test_operational_trace_has_no_payload_and_marks_inferred_routing():
    result = PilotTrace("progress.plateau", ("progress", "context", "progress"), "ok",
                        "a" * 64, "inferred").event()
    assert set(result) == {"job", "routing", "sections", "outcome", "playbook_version"}
    assert result["routing"] == "inferred"
    assert result["sections"] == ["context", "progress"]
    with pytest.raises(ValueError, match="unknown trace section"):
        PilotTrace("progress.plateau", ("My shoulder hurts",), "ok")
    assert "shoulder" not in json.dumps(result)


def test_real_tool_report_has_no_result_text(caplog):
    with caplog.at_level("INFO", logger="spotter.context_trace"):
        report("review_context", {"job": "plateau", "evidence": {
            "context": [{"text": "private note 1125"}], "follow_up": "private question",
        }}, 25)
    assert "progress.plateau" in caplog.text and "needs_input" in caplog.text
    assert "private" not in caplog.text
