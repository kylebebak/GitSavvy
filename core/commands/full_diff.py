from __future__ import annotations

import os

import sublime
from sublime_plugin import TextCommand, WindowCommand

from ..git_command import GitCommand
from ..parse_diff import SplittedDiff
from ..utils import flash
from ..view import Position, capture_cur_position, y_offset
from .diff import closest_jump_position
from .inline_diff import translate_pos_from_diff_view_to_file

__all__ = (
    "gs_full_diff",
    "gs_file_diff",
)


class gs_full_diff(WindowCommand, GitCommand):
    """
    Show everything that changed, not only one file, with the cursor on the same line.

    For a view of a commit that's `gs_show_commit`, otherwise `gs_diff`.
    """

    def run(self) -> None:
        view = self.window.active_view()
        if not view:
            return

        settings = view.settings()
        if settings.get("git_savvy.show_commit_view"):
            if settings.get("git_savvy.file_path"):
                _, position = file_and_position_in_diff(view) or (None, None)
                self.show_commit(settings.get("git_savvy.show_commit_view.commit"), position)
            return
        if settings.get("git_savvy.show_file_at_commit_view"):
            commit_hash = settings.get("git_savvy.show_file_at_commit_view.commit")
            self.show_commit(commit_hash, capture_cur_position(view))
        elif settings.get("git_savvy.inline_diff_view"):
            comparison = settings.get("git_savvy.inline_diff_view.comparison")
            target_commit = settings.get("git_savvy.inline_diff_view.target_commit")
            if target_commit and not comparison:
                self.show_commit(target_commit, position_in_file(view))
            else:
                self.show_diff(*(comparison or (None, None)))
        elif settings.get("git_savvy.diff_view"):
            target_commit = settings.get("git_savvy.diff_view.target_commit")
            if settings.get("git_savvy.diff_view.shows_commit"):
                self.show_commit(target_commit, None)
            else:
                self.show_diff(settings.get("git_savvy.diff_view.base_commit"), target_commit)
        else:
            self.show_diff(None, None)

    def show_diff(self, base_commit: str | None, target_commit: str | None) -> None:
        self.window.run_command(
            "gs_diff",
            {
                "base_commit": base_commit,
                "target_commit": target_commit,
                "disable_stage": bool(base_commit or target_commit),
            },
        )

    def show_commit(self, commit_hash: str, position: Position | None) -> None:
        file_path = self.file_path
        self.window.run_command(
            "gs_show_commit",
            {
                "commit_hash": commit_hash,
                "file_path": self.get_rel_path(self.file_path_at(file_path, commit_hash)) if file_path else None,
                "position": position,
            },
        )


class gs_file_diff(TextCommand, GitCommand):
    """
    Show only the changes to the file under the cursor, with the cursor on the same line.

    The counterpart of `gs_full_diff`.  A `TextCommand` as it must also work in the
    commit info panel, which is never the active view.
    """

    def run(self, edit: sublime.Edit) -> None:
        view = self.view
        settings = view.settings()
        file_path: str | None = settings.get("git_savvy.file_path")
        if settings.get("git_savvy.show_file_at_commit_view"):
            commit_hash = settings.get("git_savvy.show_file_at_commit_view.commit")
            self.show_commit(commit_hash, file_path, capture_cur_position(view))
        elif settings.get("git_savvy.inline_diff_view"):
            comparison = settings.get("git_savvy.inline_diff_view.comparison")
            target_commit = settings.get("git_savvy.inline_diff_view.target_commit")
            if target_commit and not comparison:
                self.show_commit(target_commit, file_path, position_in_file(view))
            else:
                self.show_diff(file_path, *(comparison or (None, None)))
        elif file_path:
            flash(view, "Already showing only this file.")
        elif found := file_and_position_in_diff(view):
            file_path, position = found
            if settings.get("git_savvy.show_commit_view"):
                self.show_commit(settings.get("git_savvy.show_commit_view.commit"), file_path, position)
            else:
                self.show_diff(
                    file_path,
                    settings.get("git_savvy.diff_view.base_commit"),
                    settings.get("git_savvy.diff_view.target_commit"),
                )
        else:
            flash(view, "No file found at the cursor.")

    def show_diff(self, file_path: str | None, base_commit: str | None, target_commit: str | None) -> None:
        if window := self.view.window():
            window.run_command(
                "gs_diff",
                {
                    "file_path": file_path,
                    "base_commit": base_commit,
                    "target_commit": target_commit,
                    "disable_stage": bool(base_commit or target_commit),
                },
            )

    def show_commit(self, commit_hash: str, file_path: str | None, position: Position | None) -> None:
        if file_path and (window := self.view.window()):
            window.run_command(
                "gs_show_commit",
                {
                    "commit_hash": commit_hash,
                    "file_path": self.get_rel_path(self.file_path_at(file_path, commit_hash)),
                    "position": position,
                    "only_file": file_path,
                },
            )


def file_and_position_in_diff(view: sublime.View) -> tuple[str, Position] | None:
    """Return the absolute path of the file under the cursor of a diff, and the position in it."""
    if not view.sel():
        return None
    cursor = view.sel()[0].b
    jump_position = closest_jump_position(view, SplittedDiff.from_view(view), cursor)
    if not jump_position:
        return None
    file_path = os.path.normpath(os.path.join(view.settings().get("git_savvy.repo_path"), jump_position.filename))
    return file_path, Position(jump_position.line - 1, jump_position.col - 1, y_offset(view, cursor))


def position_in_file(view: sublime.View) -> Position | None:
    position = capture_cur_position(view)
    if not position:
        return None
    row, col, offset = position
    line_no, col_no = translate_pos_from_diff_view_to_file(view, row + 1, col + 1)
    return Position(line_no - 1, col_no - 1, offset)
