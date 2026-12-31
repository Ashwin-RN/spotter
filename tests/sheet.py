"""A stylesheet, read with a small parser from the standard library, and the contrast of 2 colours. Moved out of test_css.py, which
read the old sheet, when that sheet went."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app import web

STATIC = Path(web.HERE) / "static"
NO_PREFERENCE = "@media (prefers-reduced-motion: no-preference)"


@dataclass
class Rule:
    selector: str
    context: tuple[str, ...]          # the at-rules around it, outermost first
    decls: list[tuple[str, str, bool]] = field(default_factory=list)  # (property, value, important)

    @property
    def selectors(self) -> list[str]:
        return [s.strip() for s in _split_top(self.selector, ",")]

    def get(self, prop: str) -> str | None:
        found = [v for p, v, _ in self.decls if p == prop]
        return found[-1] if found else None


def _split_top(text: str, sep: str) -> list[str]:
    """Split on sep outside brackets and quotes."""
    out, depth, quote, start = [], 0, None, 0
    for n, ch in enumerate(text):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            out.append(text[start:n])
            start = n + 1
    out.append(text[start:])
    return out


def strip_comments(text: str) -> str:
    out, n, quote = [], 0, None
    while n < len(text):
        ch = text[n]
        if quote:
            out.append(ch)
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif text.startswith("/*", n):
            end = text.find("*/", n + 2)
            assert end != -1, "an unclosed comment"
            n = end + 2
            continue
        else:
            out.append(ch)
        n += 1
    return "".join(out)


class Sheet:
    """Every style rule with its at-rule context. Raises on unbalanced braces. Counts each block and
    each declaration it read, so a check can never pass on rules the parser dropped."""

    def __init__(self, text: str):
        self.text = strip_comments(text)
        self.rules: list[Rule] = []
        self.blocks = 0
        self.declarations = 0
        end = self._block(0, (), None)
        assert end == len(self.text), "text after the last block"

    def _block(self, n: int, context: tuple[str, ...], rule: Rule | None) -> int:
        text = self.text
        buf, quote, depth = [], None, 0
        while n < len(text):
            ch = text[n]
            if quote:
                buf.append(ch)
                quote = None if ch == quote else quote
            elif ch in "\"'":
                quote = ch
                buf.append(ch)
            elif ch == "(":
                depth += 1
                buf.append(ch)
            elif ch == ")":
                depth -= 1
                buf.append(ch)
            elif ch == ";" and depth == 0:
                self._declaration("".join(buf), context, rule)
                buf = []
            elif ch == "{":
                self.blocks += 1
                prelude = " ".join("".join(buf).split())
                buf = []
                if prelude.startswith("@") and not prelude.startswith(("@view-transition", "@font-face")):
                    n = self._block(n + 1, context + (prelude,), None)
                else:
                    inner = Rule(prelude, context)
                    self.rules.append(inner)
                    n = self._block(n + 1, context, inner)
                continue
            elif ch == "}":
                assert not "".join(buf).strip(), f"a declaration with no semicolon: {''.join(buf)!r}"
                assert rule is not None or context, "a closing brace with nothing open"
                return n + 1
            else:
                buf.append(ch)
            n += 1
        assert not "".join(buf).strip() and rule is None and not context, "an unclosed block"
        return n

    def _declaration(self, text: str, context, rule: Rule | None) -> None:
        text = text.strip()
        if not text:
            return
        assert rule is not None, f"a declaration outside a rule: {text!r}"
        prop, _, value = text.partition(":")
        assert value, f"not a declaration: {text!r}"
        value = " ".join(value.split())
        important = value.endswith("!important")
        value = value.removesuffix("!important").strip()
        rule.decls.append((prop.strip().lower(), value, important))
        self.declarations += 1

    def find(self, selector: str, context: tuple[str, ...] = ()) -> list[Rule]:
        """The rules whose selector list holds this exact selector, in exactly this context."""
        return [r for r in self.rules if selector in r.selectors and r.context == context]

    def value(self, selector: str, prop: str, context: tuple[str, ...] = ()) -> str:
        values = [r.get(prop) for r in self.find(selector, context) if r.get(prop) is not None]
        assert values, f"{selector} sets no {prop} in {context or 'the top level'}"
        return values[-1]
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def luminance(hex_colour: str) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(fg: str, bg: str) -> float:
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def over(top: str, alpha: float, under: str) -> str:
    """top drawn at alpha over under, as a hex colour."""
    mixed = [round(int(top[i:i + 2], 16) * alpha + int(under[i:i + 2], 16) * (1 - alpha)) for i in (1, 3, 5)]
    return "#" + "".join(hex(c)[2:].rjust(2, "0") for c in mixed)
FONTS_DIR = STATIC / "site" / "fonts"
FONTS = {"dm-sans": ("DM Sans", "100 1000"), "bebas-neue": ("Bebas Neue", "400")}
OFL_FILES = ("OFL-bebas-neue.txt", "OFL-dm-sans.txt")


def _px(value: str) -> float:
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)px", value.strip())
    assert match, value
    return float(match.group(1))
