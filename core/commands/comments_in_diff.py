"""
Find the rows of a `DIFF:` view that show the lines of a comment.

The view only shows hunks, but threads are located in the whole file.  So read
the whole file, locate the thread in it, and look up which rows show its lines.
"""

from __future__ import annotations

import os
import re
from collections.abc import Container
from typing import Literal, NamedTuple

import sublime

from GitSavvy.agent_review import comments as store
from GitSavvy.agent_review.comments import Repo, Thread

from ..exceptions import GitSavvyError
from ..git_command import GitCommand
from ..parse_diff import FileHeader, SplittedDiff
from ..types import LineNo, Row
from .comments_placement import DiffLines, ShownThread, path_in_repo, place_thread
from .diff import is_diff_view, recount_lines

type Side = Literal["old", "new"]

OLD_NAME_RE = re.compile(r"^--- a/(.+?)\t?$", re.M)


class FileInDiff(NamedTuple):
    old_name: str | None  # `None` for a new file
    rows_by_old_line: dict[LineNo, Row]
    rows_by_new_line: dict[LineNo, Row]


class LineInDiff(NamedTuple):
    """The line numbers a row shows, on each side.  `None` if the line isn't on that side."""

    path: str
    old: LineNo | None
    new: LineNo | None
    text: str


class DiffRows(NamedTuple):
    files_by_path: dict[str, FileInDiff]
    lines_by_row: dict[Row, LineInDiff]


class ThreadsInDiff(NamedTuple):
    shown: list[ShownThread]
    hidden_count: int


def takes_comments(view: sublime.View) -> bool:
    """Return whether the view shows the working tree or the index, compared to anything."""
    settings = view.settings()
    base_commit: str | None = settings.get("git_savvy.diff_view.base_commit")
    return (
        is_diff_view(view)
        and not settings.get("git_savvy.diff_view.target_commit")
        and not (base_commit and "..." in base_commit)
    )


def rows_of_diff(view: sublime.View, paths: Container[str] | None = None) -> DiffRows:
    """Find out which lines the rows show, for all files or only for `paths`."""
    diff = SplittedDiff.from_view(view)
    files_by_path: dict[str, FileInDiff] = {}
    lines_by_row: dict[Row, LineInDiff] = {}
    path: str | None = None
    # Large diffs have thousands of sections, so go through them only once
    for section in sorted((*diff.headers, *diff.hunks), key=lambda section: section.a):
        if isinstance(section, FileHeader):
            path = section.filename()
            if path and (paths is None or path in paths):
                old_name = match[1] if (match := OLD_NAME_RE.search(section.text)) else None
                files_by_path[path] = FileInDiff(old_name, {}, {})
            else:
                path = None
            continue
        if not path or section.mode_len() != 1:  # The latter is a merge conflict
            continue

        file = files_by_path[path]
        header_row, _ = view.rowcol(section.a)
        for row, (line, line_id) in enumerate(recount_lines(section), header_row + 1):
            if line.is_no_newline_marker():
                continue
            old = None if line.is_to_line() else line_id.a
            new = None if line.is_from_line() else line_id.b
            if old is not None:
                file.rows_by_old_line[old] = row
            if new is not None:
                file.rows_by_new_line[new] = row
            lines_by_row[row] = LineInDiff(path, old, new, line.content.rstrip("\r\n"))
    return DiffRows(files_by_path, lines_by_row)


def read_side(cmd: GitCommand, view: sublime.View, repo: Repo, path: str, file: FileInDiff, side: Side) -> list[str]:
    """Return the whole file, as it is on that side of the diff."""
    settings = view.settings()
    in_cached_mode = settings.get("git_savvy.diff_view.in_cached_mode")
    if side == "new":
        if in_cached_mode:
            return show(cmd, f":{path}")
        return store.read_lines(os.path.join(repo.root, path))

    if file.old_name is None:
        return []
    base_commit = settings.get("git_savvy.diff_view.base_commit")
    return show(cmd, f"{base_commit or ('HEAD' if in_cached_mode else '')}:{file.old_name}")


def show(cmd: GitCommand, object_name: str) -> list[str]:
    try:
        return store.split_lines(cmd.git_throwing_silently("show", object_name))
    except GitSavvyError:
        return []


def place_threads(cmd: GitCommand, view: sublime.View, repo: Repo, threads: list[Thread]) -> ThreadsInDiff:
    settings = view.settings()
    if file_path := settings.get("git_savvy.file_path"):
        path = path_in_repo(repo, file_path)
        threads = [t for t in threads if t["path"] == path]
    # Other versions of the file don't need to have the commented lines
    show_outdated = not settings.get("git_savvy.diff_view.in_cached_mode")

    shown: list[ShownThread] = []
    for path, file in rows_of_diff(view, {t["path"] for t in threads}).files_by_path.items():
        threads_of_file = [t for t in threads if t["path"] == path]
        new = read_side(cmd, view, repo, path, file, "new")
        has_old_side = any(t["side"] == "old" for t in threads_of_file)
        old = read_side(cmd, view, repo, path, file, "old") if has_old_side else []
        lines = DiffLines(old, list(range(len(old))), new, list(range(len(new))))
        for thread in threads_of_file:
            if placed := place_in_diff(thread, lines, file, show_outdated):
                shown.append(placed)
    return ThreadsInDiff(shown, len(threads) - len(shown))


def place_in_diff(thread: Thread, lines: DiffLines, file: FileInDiff, show_outdated: bool) -> ShownThread | None:
    """Place the thread in the whole file, then find the rows that show its lines."""
    placed = place_thread(thread, lines, show_outdated)
    if not placed:
        return None
    # Outdated threads are always placed on the new side
    on_old_side = thread["side"] == "old" and not placed.outdated
    rows_by_line = file.rows_by_old_line if on_old_side else file.rows_by_new_line
    # `place_thread` returns the index of the lines here
    rows = [row for index in range(placed.first, placed.last + 1) if (row := rows_by_line.get(index + 1)) is not None]
    if not rows:
        return None
    return placed._replace(first=min(rows), last=max(rows))
