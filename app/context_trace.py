import json
import logging
import re
from dataclasses import dataclass
from typing import Literal


_JOBS = {"progress.plateau", "progress.climbing", "food.repeat", "context.write", "context.timeline", "query.batch"}
_SECTIONS = {"progress", "plan", "context", "coverage", "climb_grades", "food_basis", "write_receipt", "timeline", "batch"}
_OUTCOMES = {"ok", "needs_input", "refused", "replayed"}
_HASH = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True, slots=True)
class PilotTrace:
    job: str
    sections: tuple[str, ...]
    outcome: str
    playbook_version: str | None = None
    routing: Literal["declared", "inferred"] = "declared"

    def __post_init__(self):
        if self.job not in _JOBS or self.outcome not in _OUTCOMES or self.routing not in ("declared", "inferred"):
            raise ValueError("unknown trace code")
        if type(self.sections) is not tuple or len(self.sections) > len(_SECTIONS) or any(
                section not in _SECTIONS for section in self.sections):
            raise ValueError("unknown trace section")
        if self.playbook_version is not None and not _HASH.fullmatch(self.playbook_version):
            raise ValueError("invalid playbook version")

    def event(self) -> dict:
        return {"job": self.job, "routing": self.routing, "sections": sorted(set(self.sections)),
                "outcome": self.outcome, "playbook_version": self.playbook_version}


def report(function, result, ms, *, replayed=False):
    if function == "review_context":
        job, sections = {
            "plateau": ("progress.plateau", ("progress", "plan", "context", "coverage")),
            "climbing": ("progress.climbing", ("climb_grades",)),
            "repeat_food": ("food.repeat", ("food_basis",)),
            "timeline": ("context.timeline", ("timeline",)),
        }.get(result.get("job"), (None, ()))
    elif function == "query_context":
        job, sections = "query.batch", ("batch",)
    elif function == "record_precision":
        job, sections = "context.write", ("write_receipt",)
    else:
        return
    if job is None:
        return
    evidence = result.get("evidence", {})
    version = evidence.get("playbook_version")
    outcome = ("refused" if "error" in result else "replayed" if replayed else
               "needs_input" if evidence.get("follow_up") or evidence.get("question") else "ok")
    event = PilotTrace(job, sections, outcome, version).event()
    event["latency_bucket"] = next((n for n in (25, 100, 250, 1000) if ms <= n), "over_1000")
    logging.getLogger("spotter.context_trace").info("rebuild %s", json.dumps(event, sort_keys=True))
