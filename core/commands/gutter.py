"""
Mark the lines of a file that changed since HEAD in the gutter, while editing.
"""

from __future__ import annotations

import os
import tempfile

import sublime
from sublime_plugin import EventListener, TextCommand

from GitSavvy.core import store

from ...common import util
from ..exceptions import GitSavvyError
from ..git_command import GitCommand
from ..runtime import enqueue_on_ui, enqueue_on_worker
from ..utils import flash
from ..view import visible_views
from .navigate import GsNavigate

__all__ = (
    "gs_refresh_gutter",
    "gs_navigate_change",
    "GsGutterListener",
)


from typing import Literal

from GitSavvy.common.util.parse_diff import Hunk

from ..types import Row

type ChangeType = Literal["added", "removed", "changed"]

DEBOUNCE_DELAY = 300  # [ms]
SCOPES: dict[ChangeType, str] = {
    "added": "region.greenish",
    "removed": "region.redish",
    "changed": "region.orangish.git-savvy.gutter.changed",
}
REGION_KEY = "git-savvy-gutter-{}"
HUNKS_KEY = "git-savvy-gutter-hunks"


class GsGutterListener(EventListener):
    def on_init(self, views: list[sublime.View]) -> None:
        refresh_visible_views()

    def on_load(self, view: sublime.View) -> None:
        view.run_command("gs_refresh_gutter")

    def on_activated(self, view: sublime.View) -> None:
        # HEAD may have changed, which affects all visible files
        refresh_visible_views(view.window())

    def on_post_save(self, view: sublime.View) -> None:
        view.run_command("gs_refresh_gutter")

    def on_modified(self, view: sublime.View) -> None:
        if not view.file_name():
            return

        change_count = view.change_count()

        def refresh_if_idle():
            if view.change_count() == change_count:
                view.run_command("gs_refresh_gutter")

        sublime.set_timeout(refresh_if_idle, DEBOUNCE_DELAY)


def refresh_visible_views(window: sublime.Window | None = None) -> None:
    for view in visible_views(window):
        view.run_command("gs_refresh_gutter")


# E.g. after a commit
store.subscribe("*", {"status"}, lambda repo_path, state: enqueue_on_ui(refresh_visible_views))


class gs_refresh_gutter(TextCommand, GitCommand):
    def run(self, edit: sublime.Edit) -> None:
        view = self.view
        # Hidden views get refreshed when they're activated
        if view.file_name() and not view.is_loading() and view in visible_views():
            enqueue_on_worker(self.refresh)

    def refresh(self) -> None:
        view = self.view
        file_name = view.file_name()
        if not file_name:
            return

        change_count = view.change_count()
        content = view.substr(sublime.Region(0, view.size()))
        try:
            hunks = self.diff_against_head(os.path.realpath(file_name), content)
        except GitSavvyError:
            # Not in a repository, or not in HEAD
            hunks = []
        enqueue_on_ui(draw, view, change_count, hunks)

    def diff_against_head(self, file_path: str, content: str) -> list[Hunk]:
        folder, name = os.path.split(file_path)
        head_content = self.git_throwing_silently("cat-file", "--filters", f"HEAD:./{name}", working_dir=folder)
        # Sublime hides the BOM and the type of the line endings
        head_content = head_content.removeprefix("\ufeff").replace("\r\n", "\n")
        if head_content == content:
            return []

        with tempfile.TemporaryDirectory() as temp_dir:
            head_file = os.path.join(temp_dir, "HEAD")
            with open(head_file, "w", encoding="utf-8", newline="") as f:
                f.write(head_content)
            diff = self.git(
                "diff",
                "--no-index",
                "--no-color",
                "--no-ext-diff",
                "--patience",
                "-U0",
                "--",
                head_file,
                "-",
                stdin=content,
                working_dir=temp_dir,
                throw_on_error=False,  # exits with 1 if there are differences
                show_panel_on_error=False,
            )
        return util.parse_diff(diff)


def draw(view: sublime.View, change_count: int, hunks: list[Hunk]) -> None:
    if view.change_count() != change_count:
        return  # `on_modified` has scheduled another refresh

    regions: dict[ChangeType, list[sublime.Region]] = {type_: [] for type_ in SCOPES}
    hunk_starts = []
    last_row = view.rowcol(view.size())[0]
    for hunk in hunks:
        type_, rows = changed_rows(hunk, last_row)
        line_starts = [view.text_point(row, 0) for row in rows]
        # Sublime only shows non-empty regions in the minimap
        regions[type_] += [sublime.Region(pt, min(pt + 1, view.size())) for pt in line_starts]
        hunk_starts.append(sublime.Region(line_starts[0]))

    for view_ in view.buffer().views():
        for type_, scope in SCOPES.items():
            view_.add_regions(
                REGION_KEY.format(type_),
                regions[type_],
                scope=scope,
                icon=f"Packages/GitSavvy/icons/gutter_{type_}.png",
                flags=(
                    sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.DRAW_NO_FILL | sublime.RegionFlags.DRAW_NO_OUTLINE
                ),
            )
        view_.add_regions(HUNKS_KEY, hunk_starts, flags=sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.HIDDEN)


def changed_rows(hunk: Hunk, last_row: Row) -> tuple[ChangeType, range]:
    """Return the type of the change and the rows to mark."""
    if hunk.saved_length == 0:
        # Mark the line below the removed ones.  `saved_start` is the line above.
        row = min(hunk.saved_start, last_row)
        return "removed", range(row, row + 1)
    start = hunk.saved_start - 1
    return "added" if hunk.head_length == 0 else "changed", range(start, start + hunk.saved_length)


class gs_navigate_change(GsNavigate):
    """
    Go to the next (or previous) change marked in the gutter.
    """

    offset = 0
    log_position = True
    first_region_may_expand_to_bof = False

    def get_available_regions(self) -> list[sublime.Region]:
        regions = self.view.get_regions(HUNKS_KEY)
        if not regions:
            flash(self.view, "No changes to jump to")
        return regions
