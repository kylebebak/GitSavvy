from __future__ import annotations

import sublime
from sublime_plugin import WindowCommand

from ..git_command import GitCommand
from ..view import Position, capture_cur_position
from .inline_diff import translate_pos_from_diff_view_to_file

__all__ = ("gs_full_diff",)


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
            return  # it's already the full diff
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


def position_in_file(view: sublime.View) -> Position | None:
    position = capture_cur_position(view)
    if not position:
        return None
    row, col, offset = position
    line_no, col_no = translate_pos_from_diff_view_to_file(view, row + 1, col + 1)
    return Position(line_no - 1, col_no - 1, offset)
