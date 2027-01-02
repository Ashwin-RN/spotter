"""How much of a figure is known: what several entries come to, how much of that is an estimate, and how many of them have
no figure. Pure: no database, no clock. The contract docs/contracts/card-says.md, "A figure", says what each field is.

added(entries) gives a Sum, from each entry's number, or None, and whether that number is an estimate
together(*sums) gives a Sum, of sums that are of different entries: what came before, and what came now
note(held, say) gives the words of a sum that is not whole, or None. They are made here alone
figure(held, unit, say) gives a figure as a card has it. say: the words of a number, from app.formatting
about(figure) gives the same figure, said as one that is not sure
listed(figure) gives the words of a figure in a list of names, and the note that stands in brackets after them
named(name, figure, sign) gives a name with those words after it
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal

NOT_KNOWN = "not known"


@dataclass(frozen=True)
class Sum:
    """value: of the entries that have a number, None where none has: never 0 for that. estimated: how much of it is an
    estimate. without: how many entries have no number, out of of."""
    value: float | None = None
    estimated: float = 0
    without: int = 0
    of: int = 0

    @property
    def whole(self) -> bool:
        """Whether every entry has a number, and none of them is an estimate."""
        return not self.estimated and not self.without


def _sum(numbers: Iterable[float]) -> float:
    """Added as they are written, so that 0.1 and 0.2 are 0.3. Whole numbers stay whole."""
    held = list(numbers)
    return sum(held) if all(isinstance(n, int) for n in held) else float(sum(Decimal(str(n)) for n in held))


def added(entries: Iterable[tuple[float | None, bool]]) -> Sum:
    held = list(entries)
    known = [(number, guess) for number, guess in held if number is not None]
    return Sum(_sum(n for n, _ in known) if known else None, _sum(n for n, guess in known if guess),
               len(held) - len(known), len(held))


def together(*sums: Sum) -> Sum:
    known = [one.value for one in sums if one.value is not None]
    return Sum(_sum(known) if known else None, _sum(one.estimated for one in sums), sum(one.without for one in sums),
               sum(one.of for one in sums))


def _all_a_guess(value: float | None, estimated: float) -> bool:
    return value is not None and bool(estimated) and estimated >= abs(value)


def _missing(without: int, of: int) -> str | None:
    return f"{without} of {of} {NOT_KNOWN}" if without else None


def guessed(value: float | None, estimated: float, say: Callable[[float], str]) -> str | None:
    """How much of a figure is an estimate, in words, None where none of it is."""
    return None if not estimated else "Estimated" if _all_a_guess(value, estimated) else f"{say(estimated)} of it estimated"


def note(held: Sum, say: Callable[[float], str]) -> str | None:
    if held.value is None:
        return None  # its words say it
    return ", ".join(filter(None, (guessed(held.value, held.estimated, say), _missing(held.without, held.of)))) or None


def figure(held: Sum, unit: str, say: Callable[[float], str]) -> dict:
    said = note(held, say)
    return {"value": held.value, "unit": unit, "words": NOT_KNOWN if held.value is None else say(held.value),
            "estimated": held.estimated, "without": held.without, "of": held.of, **({"note": said} if said else {})}


def about(figure: dict) -> dict:
    return {**figure, "words": f"about {figure['words']}"}


def listed(figure: dict) -> dict:
    """An estimate reads "about 13.7 mg" there. One in part keeps how much: "210 mg", and "90 mg of it estimated"."""
    guess = _all_a_guess(figure["value"], figure["estimated"])
    said = _missing(figure["without"], figure["of"]) if guess else figure.get("note")
    return {"words": (about(figure) if guess else figure)["words"], **({"note": said} if said else {})}


def named(name: str, figure: dict, sign: str = "") -> str:
    """A name with its figure in a list, and in brackets what the figure would be read wrong without."""
    beside = ", ".join(filter(None, (sign, figure.get("note", ""))))
    return " ".join(filter(None, (name, figure.get("words"), beside and f"({beside})")))
