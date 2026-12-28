"""What a person wants of Spotter and how they like it (contract first-time-set-up.md): the 3 questions, their words
and what each choice does. The only list there is. The pages, update_settings, whoami, the export, a review
(app/services/review.py) and library/wants.md all go by it, so a fourth question is one more row and no migration.

Question   name: what it is kept by, for good. asks: the question. changes: one line on what an answer changes, said under it.
           choices: in the order they are shown. skipped: the choice a skip means.
Choice     value: what is kept, for good. words: what the person reads and taps. does: one line on what Spotter then does.
           wish: the sentence an assistant is given beside an answer, a fact about the person and never an order.

What they work towards is no question here: it is said in their own words, and kept as goals and aims (app/services/towards.py).

What was asked for beats every answer: these go by what Spotter adds. Kept by app/services/wants.py."""
from typing import NamedTuple


class Choice(NamedTuple):
    value: str
    words: str
    does: str
    wish: str


class Question(NamedTuple):
    name: str
    asks: str
    changes: str
    choices: tuple[Choice, ...]
    skipped: str

    def of(self, value: str | None) -> Choice | None:
        """The choice kept by this value, None for none and for one that is no longer in the table."""
        return next((choice for choice in self.choices if choice.value == value), None)


NEXT_STEP, DETAIL, MISSED = "next_step", "detail", "missed"

QUESTIONS: tuple[Question, ...] = (
    Question(NEXT_STEP, "Should your AI suggest what to do next in training?",
             "Whether a next step comes with an answer. You can always ask for one.", (
                 Choice("no", "No, only my numbers", "Adds no next step.",
                        "They want their numbers: suggest a next step only when they ask for one."),
                 Choice("program", "Only from my program or my coach", "Goes by the program you saved, and nothing else.",
                        "They take a next step only from their program or coach."),
                 Choice("when_asked", "Yes, when I ask about a lift or about today", "The answer brings the next step with it.",
                        "When they ask about a lift or about today, they want the next step given here."),
                 Choice("always", "Yes, without waiting", "Also after each workout you log.",
                        "They want the next step given here, without asking for it.")), "no"),
    Question(DETAIL, "How detailed should answers be?",
             "How much Spotter hands your AI when you ask how you are doing.", (
                 Choice("takeaway", "Only the takeaway", "The few sentences that answer you.",
                        "They like only the takeaway: 1 or 2 sentences, more when they ask."),
                 Choice("key_numbers", "Takeaway and key numbers", "Those, and the figures behind them.",
                        "They like the takeaway with its key numbers, and no workings unless they ask."),
                 Choice("full", "Full detail", "Also how each number was worked out.",
                        "They like full detail, with how it was worked out.")), "full"),
    Question(MISSED, "If you miss a target, how should it come up?",
             "Where a missed target stands when you ask how you are doing.", (
                 Choice("when_asked", "Only when I ask", "It is left out until you ask about it.",
                        "They want a missed target only when asked, so one can be left out: whoami has targets, get_figures has goals."),
                 Choice("briefly", "Briefly, at the end", "One sentence, last.",
                        "They want a missed target in one short sentence, at the end."),
                 Choice("straight", "Tell me straight", "Said plainly: a goal in its place, a target after your goals.",
                        "They want a missed target said plainly."),
                 Choice("push", "Push me", "Said plainly, with what is left to do. Never about food or body weight.",
                        "They want a missed target said plainly, with what is left to do. Not about food or body weight.")),
             "briefly"),
)
BY_NAME = {question.name: question for question in QUESTIONS}
