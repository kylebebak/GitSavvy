from __future__ import annotations

import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Final

import sublime

from .fns import accumulate

if TYPE_CHECKING:
    from typing import Self


def split_lines(text: str) -> list[str]:
    """Split like git and Sublime.  `str.splitlines` also splits at e.g. form feeds, which shifts all line numbers."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


class TextRange:
    def __init__(self, text: str, a: int = 0, b: int | None = None) -> None:
        if b is None:
            b = a + len(text)
        self.text: Final[str] = text
        self.a: Final[int] = a
        self.b: Final[int] = b

    def __repr__(self):
        return '{}(text="{}", a={}, b={})'.format(
            self.__class__.__name__, self.text[:20] + ("..." if len(self.text) > 20 else ""), self.a, self.b
        )

    def _as_tuple(self) -> tuple[str, int, int]:
        return (self.text, self.a, self.b)

    def __hash__(self) -> int:
        return hash(self._as_tuple())

    def __eq__(self, other: object) -> bool:
        if isinstance(other, TextRange):
            return self._as_tuple() == other._as_tuple()
        return False

    def __add__(self, other: int) -> TextRange:
        return self.__class__(self.text, self.a + other, self.b + other)

    def __sub__(self, other: int) -> TextRange:
        return self.__class__(self.text, self.a - other, self.b - other)

    def __getitem__(self, i: int | slice) -> Self:
        return self.__class__(self.text[i], *self.region()[i])

    def __len__(self):
        return len(self.text)

    def region(self) -> Region:
        return Region(self.a, self.b)

    def lines(self, factory: type[TextRange] | None = None, keepends: bool = True) -> list[TextRange]:
        factory_ = factory or TextRange
        lines = split_lines(self.text)
        return [
            factory_(line if keepends else line.rstrip("\n"), a)
            for line, a in zip(lines, accumulate(map(len, lines), initial=self.a))
        ]


def line_from_pt(view: sublime.View, pt: sublime.Point | sublime.Region) -> TextRange:
    line_span = view.line(pt)
    line_text = view.substr(line_span)
    return TextRange(line_text, line_span.a, line_span.b)


class Region(sublime.Region):
    def __hash__(self) -> int:
        return hash((self.a, self.b))

    def __iter__(self) -> Iterator[int]:
        return iter((self.a, self.b))

    def __add__(self, other: int) -> Region:
        return self.transpose(other)

    def __sub__(self, other: int) -> Region:
        return self.transpose(-other)

    def __getitem__(self, i: int | slice) -> Self:
        if isinstance(i, int):
            i = slice(i, i + 1)
        new_range = range(self.a, self.b)[i]
        return self.__class__(new_range.start, new_range.stop)

    def transpose(self, n: int) -> Region:
        return Region(self.a + n, self.b + n)

    def as_slice(self) -> slice:
        return slice(self.a, self.b)
