"""
Find the rows of a diff that show the lines of a comment.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import NamedTuple

from GitSavvy.agent_review import comments as store
from GitSavvy.agent_review.comments import Repo, Thread

from ..types import Row


class ShownThread(NamedTuple):
    thread: Thread
    first: Row
    last: Row
    outdated: bool


class DiffLines(NamedTuple):
    """The old and the new version of a file, and the rows showing them."""

    old: list[str]
    old_rows: list[Row]
    new: list[str]
    new_rows: list[Row]

    @classmethod
    def from_typed_lines(cls, typed_lines: Iterable[tuple[str, str]]) -> DiffLines:
        lines = cls([], [], [], [])
        for row, (type_, line) in enumerate(typed_lines):
            if type_ in " -":
                lines.old.append(line)
                lines.old_rows.append(row)
            if type_ in " +":
                lines.new.append(line)
                lines.new_rows.append(row)
        return lines


def path_in_repo(repo: Repo, file_path: str) -> str:
    return os.path.relpath(os.path.realpath(file_path), os.path.realpath(repo.root))


def place_thread(thread: Thread, lines: DiffLines, show_outdated: bool) -> ShownThread | None:
    on_old_side = thread["side"] == "old"
    text, rows = (lines.old, lines.old_rows) if on_old_side else (lines.new, lines.new_rows)
    if location := store.find_text(thread, text):
        return ShownThread(thread, rows[location.start - 1], rows[location.end - 1], False)
    if not show_outdated:
        return None
    if not lines.new:
        return ShownThread(thread, 0, 0, True)
    location = store.locate(thread, lines.new)
    return ShownThread(thread, lines.new_rows[location.start - 1], lines.new_rows[location.end - 1], True)
