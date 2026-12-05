"""An account that stopped sending to its assistant: the eval seed of consent-and-policy.md, K8.

The seed consent_assistant_taken_back starts from (evals/cases.json, {"service": "take_back_assistant"}). It lives
here, outside app/, as four_weeks does: Spotter itself never adds it, and app/ never imports from evals/.

take_back_assistant(user_id)
    Records a take-back of box 3 (sending to the assistant) through the consent service, as Settings' "Stop sending
    to my assistant" does. Boxes 1 and 2 stay given. With box 3 not given, nothing would change, so the seed fails
    rather than seed a case that tests nothing. Returns {changed: ["assistant"]} or {error, message, fix}.
"""

from app import rules
from app.services import consent

BOX = "assistant"  # box 3


def take_back_assistant(user_id: int) -> dict:
    """Returns {changed: ["assistant"]} or {error, message, fix}. See the module notes."""
    done = consent.take_back(user_id, BOX)
    if "error" in done:
        return done
    if done["changed"] != [BOX]:
        return rules.error("not_given", "Box 3 was not given, so there was nothing to take back.",
                           "Seed a person through LocalServer.new_person, which records the three yeses.")
    return done
