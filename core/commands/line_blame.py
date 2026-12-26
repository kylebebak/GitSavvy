"""
Show the last commit that touched the current line, next to it and in the
status bar.
"""

from __future__ import annotations

import html
import os
import time

import sublime
from sublime_plugin import EventListener, TextCommand

from ..exceptions import GitSavvyError
from ..git_command import GitCommand
from ..runtime import enqueue_on_savvy, enqueue_on_ui, enqueue_on_worker
from ..view import Position, y_offset

__all__ = (
    "gs_refresh_line_blame",
    "GsLineBlameListener",
)


from typing import NamedTuple

from ..types import LineNo, Row

DEBOUNCE_DELAY = 300  # [ms]
KEY = "gitsavvy-line-blame"
TEMPLATE = """
<body id="gitsavvy-line-blame">
    <style>
        html, body {{ background-color: var(--background); color: {color}; margin: 0; padding: 0; }}
        body {{ font-size: 0.85rem; }}
        a {{ color: {color}; }}
    </style>
    <a href="open">{commit}</a> | {author} ({age}) · {summary}
</body>
"""


class LineBlame(NamedTuple):
    commit_hash: str
    line: LineNo  # in the file as of that commit
    author: str
    time: int
    summary: str


class GsLineBlameListener(EventListener):
    def on_load(self, view: sublime.View) -> None:
        refresh_when_idle(view)

    def on_activated(self, view: sublime.View) -> None:
        # HEAD may have changed
        refresh_when_idle(view)

    def on_modified(self, view: sublime.View) -> None:
        if view.file_name():
            erase(view)
            refresh_when_idle(view)

    def on_selection_modified(self, view: sublime.View) -> None:
        if not view.file_name():
            return
        shown = view.get_regions(KEY)
        if shown and view.rowcol(shown[0].a)[0] == cursor_row(view):
            return
        erase(view)
        refresh_when_idle(view)


def refresh_when_idle(view: sublime.View) -> None:
    if not view.file_name():
        return

    state = (view.change_count(), cursor_row(view))

    def refresh_if_idle():
        if state == (view.change_count(), cursor_row(view)):
            view.run_command("gs_refresh_line_blame")

    sublime.set_timeout(refresh_if_idle, DEBOUNCE_DELAY)


def cursor_row(view: sublime.View) -> Row | None:
    sel = view.sel()
    return view.rowcol(sel[0].b)[0] if len(sel) == 1 and sel[0].empty() else None


def erase(view: sublime.View) -> None:
    view.erase_regions(KEY)
    view.erase_status(KEY)


class gs_refresh_line_blame(TextCommand, GitCommand):
    def run(self, edit: sublime.Edit) -> None:
        # Blame can be slow, don't block the worker
        enqueue_on_savvy(self.refresh, (self.view.change_count(), cursor_row(self.view)))

    def refresh(self, state: tuple[int, Row | None]) -> None:
        view = self.view
        _, row = state
        file_name = view.file_name()

        def is_outdated() -> bool:
            return state != (view.change_count(), cursor_row(view))

        # Skip lines we already moved away from while a slow blame was running
        if not file_name or is_outdated():
            return

        blame = None
        if row is not None:
            try:
                blame = self.blame_line(os.path.realpath(file_name), row + 1)
            except GitSavvyError:
                pass  # Not in a repository, not in HEAD, or the empty last line

        def draw() -> None:
            if is_outdated():
                return
            if blame and row is not None:
                self.draw(blame, row)
            else:
                erase(view)

        enqueue_on_ui(draw)

    def blame_line(self, file_path: str, line: LineNo) -> LineBlame | None:
        view = self.view
        content = view.substr(sublime.Region(0, view.size()))
        if view.line_endings() == "Windows":
            content = content.replace("\n", "\r\n")
        folder, name = os.path.split(file_path)
        # This follows renames
        output = self.git_throwing_silently(
            "blame",
            "--porcelain",
            f"-L{line},{line}",
            "--contents",
            "-",
            "--",
            name,
            stdin=content,
            working_dir=folder,
        )
        return parse_blame(output)

    def draw(self, blame: LineBlame, row: Row) -> None:
        view = self.view
        age = time_ago(time.time() - blame.time)
        color = view.style_for_scope("comment")["foreground"]
        text = TEMPLATE.format(
            color=color,
            commit=blame.commit_hash[:7],
            author=html.escape(blame.author),
            age=age,
            summary=html.escape(blame.summary),
        )
        view.add_regions(
            KEY,
            [sublime.Region(view.text_point(row, 0))],
            annotations=[text],
            annotation_color=color,
            flags=sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.HIDDEN,
            on_navigate=lambda href: enqueue_on_worker(self.open_commit, blame),
        )
        view.set_status(KEY, f"{blame.commit_hash[:7]} | {blame.author} ({age})")

    def open_commit(self, blame: LineBlame) -> None:
        """Show what the commit changed in this file, at the blamed line."""
        view = self.view
        window = view.window()
        file_name = view.file_name()
        if not window or not file_name:
            return

        file_path = os.path.realpath(file_name)
        commit = self.get_short_hash(blame.commit_hash)
        window.run_command(
            "gs_inline_diff_open",
            {
                "repo_path": self.repo_path,
                "file_path": file_path,
                "syntax": view.settings().get("syntax"),
                "match_position": Position(blame.line - 1, 0, y_offset(view, view.sel()[0].b)),
                "base_commit": self.previous_commit_of_file(
                    commit, file_path, bool(self.savvy_settings.get("log_follow_rename"))
                ),
                "target_commit": commit,
            },
        )


def parse_blame(output: str) -> LineBlame | None:
    """Parse the porcelain output for one line.  Return `None` if it isn't committed yet."""
    header, *lines = output.splitlines()
    commit_hash, line, *_ = header.split(" ")
    if not commit_hash.strip("0"):
        return None
    info = dict(line.partition(" ")[::2] for line in lines if not line.startswith("\t"))
    return LineBlame(commit_hash, int(line), info["author"], int(info["author-time"]), info["summary"])


def time_ago(seconds: float) -> str:
    for unit, length in (
        ("year", 365 * 86400),
        ("month", 30 * 86400),
        ("day", 86400),
        ("hour", 3600),
        ("minute", 60),
    ):
        if count := int(seconds // length):
            return f"{count} {unit}{'s' if count > 1 else ''} ago"
    return "just now"
