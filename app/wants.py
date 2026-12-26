"""What a person wants of Spotter and how they like it (contract first-time-set-up.md): the 4 questions, their words and
what each choice does. The only list there is. The pages, update_settings, whoami, the export, a review's order
(app/services/review.py) and library/wants.md all go by it, so a fifth question is one more row and no migration.

Question   name: what it is kept by, for good. asks: the question. changes: one line on what an answer changes, said under it.
           choices: in the order they are shown. skipped: the choice a skip means, None where a skip means that nothing is
           put in another order.
Choice     value: what is kept, for good. words: what the person reads and taps. does: one line on what Spotter then does.
           wish: the sentence an assistant is given beside an answer, a fact about the person and never an order.

ORDER      for each focus, and None for no answer: the parts a review starts with, then the rest, by their names in
           app/services/review.py. A review holds the parts its row names and no other.
FIRST_GOAL for each focus, and None: the first goal to offer.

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
    skipped: str | None = None

    def of(self, value: str | None) -> Choice | None:
        """The choice kept by this value, None for none and for one that is no longer in the table."""
        return next((choice for choice in self.choices if choice.value == value), None)


FOCUS, NEXT_STEP, DETAIL, MISSED = "focus", "next_step", "detail", "missed"
_FOCUS_WISH = "What matters most to them now: {}. In how they are doing, {} first."

QUESTIONS: tuple[Question, ...] = (
    Question(FOCUS, "What matters most to you right now?",
             "What comes first when you ask how you are doing, and the first goal your AI offers.", (
                 Choice("lift_heavier", "Lift heavier", "Starts with your main lifts.", _FOCUS_WISH.format("lift heavier", "their main lifts come")),
                 Choice("put_on_muscle", "Put on muscle", "Starts with your sets for each muscle, then food.",
                        _FOCUS_WISH.format("put on muscle", "their sets by muscle come")),
                 Choice("lose_weight", "Lose weight", "Starts with your body weight, then food.",
                        _FOCUS_WISH.format("lose weight", "their body weight comes")),
                 Choice("get_fitter", "Get fitter, or train for a race or a sport", "Starts with your cardio, then lifting.",
                        _FOCUS_WISH.format("get fitter, or a race or a sport", "cardio comes")),
                 Choice("stay_consistent", "Stay consistent", "Starts with your weeks in a row.",
                        _FOCUS_WISH.format("stay consistent", "their weeks in a row come")))),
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
                        "They want a missed target only when they ask, so one can be left out: whoami has targets, get_goals has goals."),
                 Choice("briefly", "Briefly, at the end", "One sentence, last.",
                        "They want a missed target in one short sentence, at the end."),
                 Choice("straight", "Tell me straight", "It comes first, said plainly.",
                        "They want a missed target said first, and plainly."),
                 Choice("push", "Push me", "It comes first, with what is left to do. Never about food or body weight.",
                        "They want a missed target said first, with what is left to do. Not about food or body weight.")),
             "briefly"),
)
BY_NAME = {question.name: question for question in QUESTIONS}


class Order(NamedTuple):
    starts: tuple[str, ...]
    then: tuple[str, ...]


ORDER: dict[str | None, Order] = {
    None: Order(("body", "food"), ("sessions", "cardio", "weeks", "maintenance", "lifts")),
    "lift_heavier": Order(("lifts",), ("sessions", "weeks", "body", "food", "maintenance", "cardio")),
    "put_on_muscle": Order(("muscles", "food"), ("lifts", "body", "sessions", "weeks", "maintenance", "cardio")),
    "lose_weight": Order(("body", "food"), ("maintenance", "sessions", "cardio", "weeks", "lifts")),
    "get_fitter": Order(("cardio", "sessions"), ("lifts", "weeks", "body", "food", "maintenance")),
    "stay_consistent": Order(("weeks",), ("sessions", "cardio", "lifts", "body", "food", "maintenance")),
}
FIRST_GOAL: dict[str | None, str] = {
    None: "a goal with a date, such as a body weight or a lift",
    "lift_heavier": "a lift, to a weight they name, by a date",
    "put_on_muscle": "a tape measurement, or a body weight going up, by a date",
    "lose_weight": "a body weight by a date, then a lift that must not get worse",
    "get_fitter": "a time over a distance, a distance in one go, or cardio minutes a week",
    "stay_consistent": "workouts a week",
}
