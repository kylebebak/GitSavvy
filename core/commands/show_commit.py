from __future__ import annotations

import os
from contextlib import contextmanager
from webbrowser import open as open_in_browser

import sublime
from sublime_plugin import EventListener, TextCommand, WindowCommand

from GitSavvy.common import interwebs
from GitSavvy.github import github
from GitSavvy.github.git_mixins import GithubRemotesMixin

from ...common import util
from ..fns import filter_, unique
from ..git_command import GitCommand
from ..parse_diff import SplittedDiff, space_out_diff
from ..runtime import enqueue_on_worker, ensure_on_ui
from ..text_helper import TextRange
from ..utils import Cache, flash, flash_regions, focus_view
from ..view import Position, replace_view_content
from . import diff, diff_highlighter, inline_diff, show_commit_info, show_file_at_commit

__all__ = (
    "gs_show_commit",
    "gs_show_commit_refresh",
    "gs_show_commit_open_on_github",
    "gs_show_commit_toggle_setting",
    "gs_show_commit_open_previous_commit",
    "gs_show_commit_open_next_commit",
    "gs_show_commit_open_file_at_hunk",
    "gs_show_commit_open_inline_diff",
    "gs_show_commit_show_hunk_on_working_dir",
    "gs_show_commit_open_graph_context",
    "GsShowCommitCopyCommitMessageHelper",
)


from collections.abc import Sequence

from GitSavvy.core.types import ColNo, LineNo

SHOW_COMMIT_TITLE = "SHOW-COMMIT: {}"


def compute_identifier_for_view(view: sublime.View) -> tuple | None:
    settings = view.settings()
    return (
        (
            settings.get("git_savvy.repo_path"),
            settings.get("git_savvy.show_commit_view.commit"),
            settings.get("git_savvy.file_path"),
        )
        if settings.get("git_savvy.show_commit_view")
        else None
    )


class gs_show_commit(WindowCommand, GitCommand):
    def run(
        self,
        commit_hash: str,
        file_path: str | None = None,
        position: Position | None = None,
        only_file: str | None = None,
    ) -> None:
        """
        Put the cursor at `position` of `file_path`, a path relative to the repo, if given.

        Show only the changes to `only_file`, an absolute path, if given.
        """
        repo_path = self.repo_path
        if commit_hash in {"", "HEAD"}:
            commit_hash = self.git("rev-parse", "--short", "HEAD").strip()
        else:
            commit_hash = self.get_short_hash(commit_hash)

        this_id = (repo_path, commit_hash, only_file)
        for view in self.window.views():
            if compute_identifier_for_view(view) == this_id:
                focus_view(view)
                break
        else:
            title = SHOW_COMMIT_TITLE.format(commit_hash)
            view = util.view.create_scratch_view(
                self.window,
                "show_commit",
                {
                    "title": title,
                    "syntax": "Packages/GitSavvy/syntax/show_commit.sublime-syntax",
                    "git_savvy.repo_path": repo_path,
                    "git_savvy.file_path": only_file,
                    "git_savvy.show_commit_view.commit": commit_hash,
                    "git_savvy.show_commit_view.ignore_whitespace": False,
                    "result_file_regex": diff.FILE_RE,
                    "result_line_regex": diff.LINE_RE,
                    "result_base_dir": repo_path,
                },
            )

            view.run_command("gs_show_commit_refresh")

        if file_path:
            position = Position(*(position or (0, 0, None)))
            diff.apply_file_position(view, SplittedDiff.from_view(view), position, file_path)


url_cache: dict[str, str] = Cache()


class gs_show_commit_refresh(TextCommand, GithubRemotesMixin, GitCommand):
    def run(self, edit):
        view = self.view
        settings = view.settings()
        commit_hash = settings.get("git_savvy.show_commit_view.commit")
        ignore_whitespace = settings.get("git_savvy.show_commit_view.ignore_whitespace")
        file_path: str | None = settings.get("git_savvy.file_path")
        name, previous_name = self.names_of_file(file_path, commit_hash) if file_path else (None, None)
        content = space_out_diff(
            self.read_commit(
                commit_hash,
                name,
                ignore_whitespace=ignore_whitespace,
                previous_file_path=previous_name,
            )
        )
        replace_view_content(view, content)
        # They take space, so draw them before scrolling
        view.run_command("gs_comments_refresh")
        commit_details = self.commit_subject_and_date_from_patch(content)
        self.update_title(commit_details)
        show_commit_info.restore_view_state(view, commit_hash)
        diff_highlighter.highlight_diff(view)
        url = url_cache.get(commit_hash)
        self.update_annotation_link(url)
        enqueue_on_worker(self.annotate_with_github_link, commit_hash)

    def names_of_file(self, file_path: str, commit_hash: str) -> tuple[str, str | None]:
        """Return the names the file had at the commit, and before it."""
        name = self.file_path_at(file_path, commit_hash)
        previous_commit = self.previous_commit_of_file(commit_hash, file_path)
        return name, self.file_path_at(file_path, previous_commit) if previous_commit else None

    def update_title(self, commit_details) -> None:
        file_path = self.view.settings().get("git_savvy.file_path")
        file_name = os.path.basename(file_path) if file_path else None
        message = ", ".join(filter_((file_name, commit_details.short_hash, commit_details.date)))
        title = SHOW_COMMIT_TITLE.format(message)
        self.view.set_name(title)

    def annotate_with_github_link(self, commit: str) -> None:
        try:
            remote_url = self.get_integrated_remote_url()
        except ValueError:
            return
        github_repo = github.parse_remote(remote_url)
        auth = (github_repo.token, "x-oauth-basic") if github_repo.token else None
        url = f"{github_repo.url}/commit/{commit}"
        try:
            response = interwebs.request_url("HEAD", url, auth=auth)
        except Exception:
            return

        def sink(url):
            if self.view.settings().get("git_savvy.show_commit_view.commit") == commit:
                self.update_annotation_link(url)

        if 200 <= response.status < 300:
            url_cache[commit] = url
            ensure_on_ui(sink, url)
        else:
            url_cache.pop(commit, None)
            ensure_on_ui(sink, None)

    def update_annotation_link(self, url: str | None) -> None:
        key = "link_to_github"
        regions = [sublime.Region(0)]
        annotations = [
            '<span class="shortcut-key">[n/p]</span>'
            "&nbsp;"
            '<a href="subl:gs_show_commit_open_next_commit">next</a>/'
            '<a href="subl:gs_show_commit_open_previous_commit">previous</a> commit',
        ]
        if url:
            regions += [sublime.Region(self.view.text_point(1, 0))]
            annotations += [f'<span class="shortcut-key">[h]</span>&nbsp;<a href="{url}">Open on GitHub</a>']
        self.view.add_regions(
            key, regions, annotations=annotations, annotation_color="#aaa0", flags=sublime.RegionFlags.NO_UNDO
        )


class gs_show_commit_open_on_github(TextCommand, GithubRemotesMixin, GitCommand):
    def run(self, edit):
        commits = self.commits()
        try:
            remote_url = self.get_integrated_remote_url()
        except ValueError as exc:
            flash(self.view, str(exc))
            return

        github_repo = github.parse_remote(remote_url)
        auth = (github_repo.token, "x-oauth-basic") if github_repo.token else None

        for commit in commits:
            url = f"{github_repo.url}/commit/{commit}"
            try:
                response = interwebs.request_url("HEAD", url, auth=auth)
            except Exception as exc:
                flash(self.view, str(exc))
                return

            if 200 <= response.status < 300:
                open_in_browser(url)
            else:
                flash(self.view, f"commit {commit} not found on {github_repo.url}")

    def commits(self):
        view = self.view
        settings = view.settings()
        commit = settings.get("git_savvy.show_commit_view.commit")
        if commit:
            yield commit
        else:
            diff = SplittedDiff.from_view(view)
            yield from unique(filter_(diff.commit_hash_before_pt(s.begin()) for s in view.sel()))


class gs_show_commit_toggle_setting(TextCommand):
    """
    Toggle view settings: `ignore_whitespace`.
    """

    def run(self, edit, setting):
        setting_str = f"git_savvy.show_commit_view.{setting}"
        settings = self.view.settings()
        settings.set(setting_str, not settings.get(setting_str))
        flash(self.view, f"{setting} is now {settings.get(setting_str)}")
        self.view.run_command("gs_show_commit_refresh")


class gs_show_commit_open_previous_commit(TextCommand, GitCommand):
    def run(self, edit) -> None:
        view = self.view
        window = view.window()
        if window:
            active_view = window.active_view()
            if active_view:
                if active_view.settings().get("git_savvy.log_graph_view"):
                    active_view.run_command("gs_log_graph_navigate", {"forward": False})
                    return

        settings = view.settings()
        file_path: str | None = settings.get("git_savvy.file_path")
        commit_hash: str = settings.get("git_savvy.show_commit_view.commit")

        previous_commit = show_file_at_commit.get_previous_commit(self, view, commit_hash, file_path)
        if not previous_commit:
            flash(view, "No older commit found.")
            return

        show_commit_info.remember_view_state(view)
        settings.set("git_savvy.show_commit_view.commit", previous_commit)

        view.run_command("gs_show_commit_refresh")
        flash(view, f"On commit {previous_commit}")


class gs_show_commit_open_next_commit(TextCommand, GitCommand):
    def run(self, edit) -> None:
        view = self.view
        window = view.window()
        if window:
            active_view = window.active_view()
            if active_view:
                if active_view.settings().get("git_savvy.log_graph_view"):
                    active_view.run_command("gs_log_graph_navigate", {"forward": True})
                    return

        settings = view.settings()
        file_path: str | None = settings.get("git_savvy.file_path")
        commit_hash: str = settings.get("git_savvy.show_commit_view.commit")
        try:
            next_commit = show_file_at_commit.get_next_commit(self, view, commit_hash, file_path)
        except ValueError:
            flash(view, "Can't find a newer commit; it looks orphaned.")
            return

        if not next_commit:
            # The working tree only comes next if the commit is on the current branch
            if window and self.commit_is_ancestor_of_head(commit_hash):
                self.open_working_tree_diff(window, file_path)
            else:
                flash(view, "No newer commit found.")
            return

        show_commit_info.remember_view_state(view)
        settings.set("git_savvy.show_commit_view.commit", next_commit)

        view.run_command("gs_show_commit_refresh")
        flash(view, f"On commit {next_commit}")

    def open_working_tree_diff(self, window: sublime.Window, file_path: str | None) -> None:
        repo_path = self.repo_path
        this_id = (repo_path, file_path, None, None)
        closed_diff: diff.ClosedDiff | None = self.view.settings().get("git_savvy.show_commit_view.closed_diff")
        is_open = any(diff.compute_identifier_for_view(view) == this_id for view in window.views())
        in_cached_mode: bool | None
        if is_open:
            in_cached_mode = None  # Keep showing the side the user left it on
        elif closed_diff:
            in_cached_mode = closed_diff["in_cached_mode"]
        else:
            in_cached_mode = self.has_only_staged_changes(file_path)
        window.run_command(
            "gs_diff", {"repo_path": repo_path, "file_path": file_path, "in_cached_mode": in_cached_mode}
        )
        if diff_view := window.active_view():
            if closed_diff and not is_open:
                diff_view.settings().set("git_savvy.diff_view.history", closed_diff["history"])
            if self.view.element() is None:  # Not a panel
                self.view.close()
            is_clean = not self.git("status", "--porcelain", "--", file_path).strip()
            flash(diff_view, "No uncommitted changes." if is_clean else "On the working tree")


class gs_show_commit_open_file_at_hunk(diff.gs_diff_open_file_at_hunk):
    """
    For each cursor in the view, identify the hunk in which the cursor lies,
    and open the file at that hunk in a separate view.
    """

    def load_file_at_line(self, commit_hash: str | None, filename: str, line: LineNo, col: ColNo) -> None:
        """
        Show file at target commit if `git_savvy.diff_view.target_commit` is non-empty.
        Otherwise, open the file directly.
        """
        if not commit_hash:
            flash(self.view, "Could not parse commit for its commit hash")
            return
        window = self.view.window()
        if not window:
            return

        full_path = os.path.join(self.repo_path, filename)
        window.run_command(
            "gs_show_file_at_commit",
            {"commit_hash": commit_hash, "filepath": full_path, "position": Position(line - 1, col - 1, None)},
        )


class gs_show_commit_open_inline_diff(TextCommand):
    # In contrast to `gs_inline_diff` this also works in the panel, which is never the active view
    def run(self, edit: sublime.Edit) -> None:
        if window := self.view.window():
            inline_diff.gs_inline_diff(window).open_from_commit_info(self.view)


class gs_show_commit_show_hunk_on_working_dir(diff.gs_diff_open_file_at_hunk):
    def load_file_at_line(self, commit_hash: str | None, filename: str, line: LineNo, col: ColNo) -> None:
        if not commit_hash:
            flash(self.view, "Could not parse commit for its commit hash")
            return
        window = self.view.window()
        if not window:
            return

        full_path = os.path.join(self.repo_path, filename)
        line = self.find_matching_lineno(commit_hash, None, line, full_path)

        with force_remember_commit_info_panel_focus_state(window):
            view = window.open_file(f"{full_path}:{line}:{col}", sublime.ENCODED_POSITION)
            # https://github.com/sublimehq/sublime_text/issues/4418
            # Sublime Text 4 focuses the view automatically *if* it
            # was already open, otherwise it makes the view only
            # visible. Force the focus for a consistent behavior.
            focus_view(view)


@contextmanager
def force_remember_commit_info_panel_focus_state(window):
    # Although we automatically detect when the panel loses its focus in `log_graph.py`,
    # it fails when `window.open_file` brought the file to front *without* focusing
    # it.  In that case, t.i. when it just *opens* the file, `focus_view()` will first
    # activate the graph view and *then* the file we just opened.  This looks like
    # a bug, probably related to https://github.com/sublimehq/sublime_text/issues/4418

    # When `gs_show_commit_show_hunk_on_working_dir` runs and the graph view is the
    # `active_view`, the panel has the focus as the command is only bound to the panel
    # view.
    av = window.active_view()
    had_focus = av.settings().get("git_savvy.log_graph_view", False) if av else False

    yield

    if had_focus:
        panel_view = window.find_output_panel("show_commit_info")
        if panel_view:
            panel_view.settings().set("git_savvy.show_commit_view.had_focus", True)


class gs_show_commit_open_graph_context(TextCommand, GitCommand):
    def run(self, edit) -> None:
        window = self.view.window()
        if not window:
            return

        settings = self.view.settings()
        if settings.get("git_savvy.show_commit_view.belongs_to_a_graph"):
            av = window.active_view()
            if av:
                window.focus_view(av)
            return

        commit_hash = settings.get("git_savvy.show_commit_view.commit")
        window.run_command("gs_graph", {"all": True, "follow": self.get_short_hash(commit_hash)})


class GsShowCommitCopyCommitMessageHelper(EventListener):
    def on_text_command(self, view: sublime.View, command_name: str, args: dict) -> None | str:
        if command_name != "copy":
            return None

        frozen_sel = [r for r in view.sel()]
        if len(frozen_sel) != 1:
            return None

        sel = frozen_sel[0]
        if not view.match_selector(sel.begin(), "git-savvy.commit meta.commit_message"):
            return None

        if sel.empty():
            if not view.settings().get("copy_with_empty_selection"):
                return None
            sel = view.line(sel.a)

        selected_text = TextRange(view.substr(sel), *sel)
        by_line = [line[4:] if line.text.startswith("    ") else line for line in selected_text.lines(keepends=False)]
        string_for_clipboard = "\n".join(line.text for line in by_line)
        clip_content = sublime.get_clipboard(2048)

        if string_for_clipboard == clip_content:
            set_clipboard_and_flash(view, selected_text.text, [selected_text.region()])
            return "noop"

        regions = [line.region() for line in by_line]
        set_clipboard_and_flash(view, string_for_clipboard, regions)
        return "noop"


def set_clipboard_and_flash(view: sublime.View, text: str, regions: Sequence[sublime.Region]) -> None:
    sublime.set_clipboard(text)
    flash_regions(view, regions)
