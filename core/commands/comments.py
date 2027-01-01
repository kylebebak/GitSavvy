"""
Show review comments below the lines they're about, and let the user write
them.  Coding agents answer using `agent_review/comments.py`.
"""

from __future__ import annotations

import html
import os
import re
import sys
import time

import sublime
from sublime_plugin import EventListener, TextCommand

from GitSavvy.agent_review import comments as store
from GitSavvy.agent_review.comments import CommentsError, Repo, Thread
from GitSavvy.core.types import LineNo, ViewId, WindowId

from ..git_command import GitCommand
from ..runtime import enqueue_on_ui
from ..ui__quick_panel import show_quick_panel
from ..utils import flash
from ..view import visible_views
from .comments_in_diff import (
    LineInDiff,
    Side,
    is_show_commit_tab,
    place_threads,
    read_side,
    revision_of_side,
    rows_of_diff,
    takes_comments,
)
from .comments_placement import DiffLines, ShownThread, path_in_repo, place_thread
from .comments_view import CommentsDocumentMixin, is_comments_view
from .diff import is_diff_view
from .inline_diff import diff_view_hunks, is_inline_diff_view
from .line_blame import time_ago
from .navigate import GsNavigate

__all__ = (
    "gs_comments_refresh",
    "gs_comment",
    "gs_comment_edit",
    "gs_comment_resolve",
    "gs_comment_reopen",
    "gs_comment_navigate",
    "gs_comment_editor_save",
    "GsCommentsListener",
)


from collections.abc import Callable
from typing import NamedTuple

KEY = "gitsavvy-comments"
EDITOR_PANEL = "gitsavvy-comment"
POLL_INTERVAL = 1000  # [ms]
USER = "You"

TEMPLATE = """
<body id="gitsavvy-comments">
    <style>
        .message {{
            border: 1px solid color(var(--yellowish) alpha(0.7));
            border-radius: 4px;
            padding: 0.4rem 0.6rem;
            margin: 0.2rem 0;
            background-color: color(var(--background) blend(var(--foreground) 94%));
        }}
        .reply {{ margin-left: 1.5rem; }}
        .header {{ color: color(var(--foreground) alpha(0.6)); font-size: 0.9em; margin-bottom: 0.2rem; }}
        .outdated {{ color: var(--orangish); }}
        code {{ background-color: color(var(--foreground) alpha(0.12)); border-radius: 2px; padding: 0 0.2rem; }}
        a {{ text-decoration: none; }}
    </style>
    {messages}
</body>
"""


class ViewState(NamedTuple):
    store_path: str
    modified_at: int | None
    shown: list[ShownThread]
    phantoms: sublime.PhantomSet


class Editor(NamedTuple):
    draft_key: tuple
    view: sublime.View
    save: Callable[[str], None]


states: dict[ViewId, ViewState] = {}
editors: dict[WindowId, Editor] = {}
drafts: dict[tuple, str] = {}
is_polling = False


# WATCHING THE COMMENTS FILE


class GsCommentsListener(EventListener):
    def on_activated(self, view: sublime.View) -> None:
        if is_comments_view(view) or is_show_commit_tab(view):
            view.run_command("gs_comments_refresh")  # HEAD or the files may have changed
        # Working tree diffs refresh themselves.
        elif view.id() not in states and is_inline_diff_view(view) and view.id() in diff_view_hunks:
            view.run_command("gs_comments_refresh")

    def on_close(self, view: sublime.View) -> None:
        states.pop(view.id(), None)


def modified_at(path: str) -> int | None:
    try:
        return os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return None


def ensure_polling() -> None:
    global is_polling
    if not is_polling:
        is_polling = True
        sublime.set_timeout_async(poll, POLL_INTERVAL)


def poll() -> None:
    global is_polling
    is_current_module = getattr(sys.modules.get(__name__), "states", None) is states
    if not states or not is_current_module:
        is_polling = False
        return
    for view in visible_views():
        state = states.get(view.id())
        if state and modified_at(state.store_path) != state.modified_at:
            enqueue_on_ui(refresh_after_agent, view)
    sublime.set_timeout_async(poll, POLL_INTERVAL)


def refresh_after_agent(view: sublime.View) -> None:
    settings = view.settings()
    if is_inline_diff_view(view) and not settings.get("git_savvy.inline_diff_view.target_commit"):
        # The agent probably changed the code too.  This also draws the comments.
        view.run_command("gs_inline_diff_refresh", {"sync": False})
    elif is_diff_view(view):
        view.run_command("gs_diff_refresh", {"sync": False, "preserve_history": True})
    else:
        view.run_command("gs_comments_refresh")


def refresh_visible_views() -> None:
    for view in visible_views():
        if view.id() in states:
            view.run_command("gs_comments_refresh")


# DRAWING


class gs_comments_refresh(TextCommand, CommentsDocumentMixin):
    def run(self, edit: sublime.Edit) -> None:
        view = self.view
        if not (is_comments_view(view) or is_inline_diff_view(view) or takes_comments(view)):
            return
        try:
            repo = store.describe_repo(self.repo_path)
        except (CommentsError, ValueError) as e:  # `repo_path` raises if there is no repo
            flash(view, str(e))
            return
        path = store.store_path(repo.common_dir)
        # Read the time first, to not miss a change
        time_ = modified_at(path)
        try:
            threads = store.open_threads(repo)
            resolved_count = len(store.resolved_threads(repo)) if is_comments_view(view) else 0
        except CommentsError as e:
            flash(view, str(e))
            threads = []
            resolved_count = 0
        state = states.get(view.id())
        current = thread_at_cursor(view)
        hidden_count = 0
        if is_comments_view(view):
            shown = self.draw_comments_document(view, repo, threads, resolved_count)
        elif takes_comments(view):
            shown, hidden_count = place_threads(self, view, repo, threads) if threads else ([], 0)
        else:
            shown = self.find_rows(repo, threads) if threads else []

        if state:
            phantoms = state.phantoms
        else:
            # Reloading the plugin leaves the old ones behind
            view.erase_phantoms(KEY)
            phantoms = sublime.PhantomSet(view, KEY)
        phantoms.update(
            [make_phantom(view, s) for s in shown] + ([make_hidden_notice(view, hidden_count)] if hidden_count else [])
        )
        states[view.id()] = ViewState(path, time_, shown, phantoms)
        ensure_polling()
        if is_comments_view(view) and current:
            self.keep_cursor_on(current, shown)

    def keep_cursor_on(self, thread: Thread, shown: list[ShownThread]) -> None:
        view = self.view
        row, _ = view.rowcol(view.sel()[0].b)
        if match := next((s for s in shown if s.thread["id"] == thread["id"]), None):
            if not match.first <= row <= match.last:
                view.sel().clear()
                view.sel().add(view.text_point(match.first, 0))
                view.show(view.sel())

    def find_rows(self, repo: Repo, threads: list[Thread]) -> list[ShownThread]:
        view = self.view
        settings = view.settings()
        # Other versions of the file don't need to have the commented lines
        show_outdated = not (
            settings.get("git_savvy.inline_diff_view.target_commit")
            or settings.get("git_savvy.inline_diff_view.in_cached_mode")
        )
        path = path_in_repo(repo, settings.get("git_savvy.file_path"))
        lines = lines_of_inline_diff(view)
        return [
            shown
            for thread in threads
            if thread["path"] == path
            if (shown := place_thread(thread, lines, show_outdated))
        ]


def lines_of_inline_diff(view: sublime.View) -> DiffLines:
    types = {
        hunk.section_start + n: type_ for hunk in diff_view_hunks[view.id()] for n, type_ in enumerate(hunk.line_types)
    }
    lines = store.split_lines(view.substr(sublime.Region(0, view.size())))
    return DiffLines.from_typed_lines((types.get(row, " "), line) for row, line in enumerate(lines))


def make_phantom(view: sublime.View, shown: ShownThread) -> sublime.Phantom:
    # At the end of the line, otherwise the card splits lines that wrap
    end = view.line(view.text_point(shown.last, 0)).b
    return sublime.Phantom(
        sublime.Region(end),
        render(shown),
        sublime.PhantomLayout.BLOCK,
        on_navigate=lambda command: view.run_command(command, {"thread_id": shown.thread["id"]}),
    )


def make_hidden_notice(view: sublime.View, count: int) -> sublime.Phantom:
    """Tell about the threads outside the hunks, below the header of a diff."""
    separator = view.find(r"^--$", 0)
    row = max(0, view.rowcol(separator.a)[0] - 1) if separator.a >= 0 else 0
    text = f"{count} comment{'s' if count > 1 else ''} outside these changes"
    content = TEMPLATE.format(messages=f'<div class="header">{text} · <a href="show">show all</a> [R]</div>')
    return sublime.Phantom(
        view.line(view.text_point(row, 0)),
        content,
        sublime.PhantomLayout.BLOCK,
        on_navigate=lambda _: show_all_threads(view),
    )


def show_all_threads(view: sublime.View) -> None:
    if window := view.window():
        window.run_command("gs_comments_view")


def render(shown: ShownThread) -> str:
    messages = shown.thread["messages"]
    output = []
    for n, message in enumerate(messages):
        header = f"<b>{html.escape(message['name'])}</b> · {time_ago(time.time() - store.parse_time(message['at']))}"
        if n == 0 and shown.outdated:
            header += ' · <span class="outdated">outdated</span>'
        if message is messages[-1]:
            if message["from"] == "user":
                links = {"reply": "gs_comment", "edit": "gs_comment_edit", "resolve": "gs_comment_resolve"}
            else:
                header = f"● {header}"
                links = {"reply": "gs_comment", "resolve": "gs_comment_resolve"}
            header += " ·" + "".join(f' <a href="{command}">{name}</a>' for name, command in links.items())
        output.append(
            f'<div class="message{" reply" if n else ""}">'
            f'<div class="header">{header}</div><div>{render_body(message["body"])}</div></div>'
        )
    return TEMPLATE.format(messages="".join(output))


def render_body(body: str) -> str:
    body = html.escape(body).replace("\t", "    ")
    body = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", body)
    body = re.sub(r"^ +|  +", lambda match: "&nbsp;" * len(match[0]), body, flags=re.M)
    return body.replace("\n", "<br>")


# COMMANDS


def thread_at_cursor(view: sublime.View, thread_id: str | None = None) -> Thread | None:
    state = states.get(view.id())
    if not state:
        return None
    if thread_id:
        return next((s.thread for s in state.shown if s.thread["id"] == thread_id), None)

    sel = view.sel()
    if len(sel) != 1:
        return None
    row, _ = view.rowcol(sel[0].b)
    matches = [s for s in state.shown if s.first <= row <= s.last]
    # Prefer the thread whose card is closest
    return min(matches, key=lambda s: s.last).thread if matches else None


class CommentCommand(TextCommand, GitCommand):
    def is_enabled(self, *args, **kwargs) -> bool:
        return self.view.id() in states

    def run(self, edit: sublime.Edit, thread_id: str | None = None) -> None:
        try:
            self.act(store.describe_repo(self.repo_path), thread_at_cursor(self.view, thread_id), thread_id)
        except CommentsError as e:
            flash(self.view, str(e))

    def act(self, repo: Repo, thread: Thread | None, thread_id: str | None) -> None:
        raise NotImplementedError


class gs_comment(CommentCommand):
    """Comment on the selected lines, or reply if the cursor is on a thread."""

    def act(self, repo: Repo, thread: Thread | None, thread_id: str | None) -> None:
        view = self.view
        if thread and (thread_id or view.sel()[0].empty()):
            id = thread["id"]
            open_editor(
                view,
                (id, "reply"),
                f"Reply to the comment on {thread['path']}",
                "",
                lambda body: void(store.reply(repo, id, store.make_message("user", USER, body))),
            )
        elif is_inline_diff_view(view):
            self.start_thread(repo)
        elif takes_comments(view):
            self.start_thread_in_diff(repo)
        else:
            flash(view, "No comment here")

    def start_thread(self, repo: Repo) -> None:
        view = self.view
        settings = view.settings()
        if len(view.sel()) != 1:
            flash(view, "Only single selections are supported")
            return

        rows = selected_rows(view)
        lines = lines_of_inline_diff(view)
        for side, text, rows_ in (("new", lines.new, lines.new_rows), ("old", lines.old, lines.old_rows)):
            if commented := [n for n, row in enumerate(rows_, 1) if row in rows]:
                break
        else:
            flash(view, "No line to comment on")
            return

        path = path_in_repo(repo, settings.get("git_savvy.file_path"))
        seen_in = settings.get("git_savvy.inline_diff_view.target_commit")
        open_new_thread_editor(view, repo, path, side, text, commented[0], commented[-1], seen_in)

    def start_thread_in_diff(self, repo: Repo) -> None:
        view = self.view
        if len(view.sel()) != 1:
            flash(view, "Only single selections are supported")
            return

        rows = rows_of_diff(view)
        selected = [line for row in selected_rows(view) if (line := rows.lines_by_row.get(row))]
        paths = {line.path for line in selected}
        if len(paths) != 1:
            flash(view, "No line to comment on" if not paths else "Select the lines of only one file")
            return
        path = paths.pop()
        side, commented = commented_side(selected)
        text = read_side(self, view, repo, path, rows.files_by_path[path], side)
        if any(text[n - 1 : n] != [line_text] for n, line_text in commented.items()):
            # E.g. an agent edited the file, and the lines may be elsewhere now
            if is_diff_view(view):
                view.run_command("gs_diff_refresh", {"sync": False, "preserve_history": True})
            flash(view, "The file has changed, please try again")
            return
        revision = revision_of_side(self, view, "new")
        seen_in = self.git("rev-parse", "--short", revision).strip() if revision else None
        open_new_thread_editor(view, repo, path, side, text, min(commented), max(commented), seen_in)


def commented_side(selected: list[LineInDiff]) -> tuple[Side, dict[LineNo, str]]:
    """Return the text of the new lines by line number, or of the removed ones if only those are selected."""
    if new := {line.new: line.text for line in selected if line.new is not None}:
        return "new", new
    return "old", {line.old: line.text for line in selected if line.old is not None}


def open_new_thread_editor(
    view: sublime.View,
    repo: Repo,
    path: str,
    side: Side,
    text: list[str],
    start: int,
    end: int,
    seen_in: str | None,
) -> None:
    line_range = f"{start}-{end}" if start != end else str(start)
    open_editor(
        view,
        (repo.common_dir, repo.branch, path, side, start, end, seen_in),
        f"Comment on {path}:{line_range}{' (removed)' if side == 'old' else ''}",
        "",
        lambda body: void(
            store.add_thread(repo, path, side, text, start, end, store.make_message("user", USER, body), seen_in)
        ),
    )


def void(_: object) -> None: ...


def selected_rows(view: sublime.View) -> range:
    region = view.sel()[0]
    first, _ = view.rowcol(region.begin())
    last, col = view.rowcol(region.end())
    if last > first and col == 0:
        last -= 1  # Only the line break of the line above is selected
    return range(first, last + 1)


class gs_comment_edit(CommentCommand):
    """Edit the last message, unless the agent has answered it."""

    def act(self, repo: Repo, thread: Thread | None, thread_id: str | None) -> None:
        if not thread:
            flash(self.view, "No comment here")
            return
        last = thread["messages"][-1]
        if last["from"] != "user":
            flash(self.view, "Already answered, reply instead")
            return
        id = thread["id"]
        open_editor(
            self.view,
            (id, "edit"),
            f"Edit the comment on {thread['path']}",
            last["body"],
            lambda body: store.edit_last_message(repo, id, body),
        )


class gs_comment_resolve(CommentCommand):
    def act(self, repo: Repo, thread: Thread | None, thread_id: str | None) -> None:
        if not thread:
            flash(self.view, "No comment here")
            return
        store.resolve(repo, thread["id"])
        refresh_visible_views()
        flash(self.view, "Resolved, press X to reopen")


class gs_comment_reopen(CommentCommand):
    """Reopen a resolved thread, and let the user choose if there are several."""

    def act(self, repo: Repo, thread: Thread | None, thread_id: str | None) -> None:
        threads = store.resolved_threads(repo)

        def on_done(index: int) -> None:
            store.reopen(repo, threads[index]["id"])
            refresh_visible_views()

        if not threads:
            flash(self.view, "Nothing to reopen")
        elif len(threads) == 1:
            on_done(0)
        elif window := self.view.window():
            show_quick_panel(window, [describe_resolved(t) for t in threads], on_done)


def describe_resolved(thread: Thread) -> sublime.QuickPanelItem:
    return sublime.QuickPanelItem(
        thread["messages"][0]["body"].splitlines()[0],
        html.escape(f"{thread['path']}:{thread['start']}"),
        f"resolved {time_ago(time.time() - store.parse_time(thread['resolved_at']))}",
    )


class gs_comment_navigate(GsNavigate):
    """Go to the next (or previous) thread."""

    offset = 0
    log_position = True
    first_region_may_expand_to_bof = False

    def get_available_regions(self) -> list[sublime.Region]:
        view = self.view
        state = states.get(view.id())
        rows = sorted({(s.first, s.last) for s in state.shown}) if state else []
        if not rows:
            flash(view, "No comments here")
        return [sublime.Region(view.text_point(first, 0), view.text_point(last + 1, 0)) for first, last in rows]


# EDITOR


def open_editor(view: sublime.View, draft_key: tuple, title: str, text: str, save: Callable[[str], None]) -> None:
    window = view.window()
    if not window:
        return

    keep_draft(window)
    panel = window.create_output_panel(EDITOR_PANEL)
    panel.assign_syntax("Packages/Markdown/Markdown.sublime-syntax")
    settings = panel.settings()
    settings.set("git_savvy.comment_editor", True)
    settings.set("color_scheme", view.settings().get("color_scheme"))
    settings.set("word_wrap", True)
    settings.set("line_numbers", False)
    settings.set("gutter", False)
    settings.set("rulers", [])
    panel.run_command("append", {"characters": drafts.get(draft_key, text)})
    panel.sel().clear()
    panel.sel().add(panel.size())
    key = "cmd" if sublime.platform() == "osx" else "ctrl"
    panel.add_regions(
        KEY,
        [sublime.Region(0)],
        annotations=[f"{html.escape(title)} · {key}+enter saves, esc closes"],
        annotation_color=view.style_for_scope("region.yellowish").get("foreground", "#fa0"),
        flags=sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.HIDDEN,
    )
    editors[window.id()] = Editor(draft_key, view, save)
    window.run_command("show_panel", {"panel": f"output.{EDITOR_PANEL}"})
    window.focus_view(panel)


def keep_draft(window: sublime.Window) -> None:
    """Remember what is in the editor, in case it was closed without saving."""
    editor = editors.pop(window.id(), None)
    panel = window.find_output_panel(EDITOR_PANEL)
    if editor and panel:
        drafts[editor.draft_key] = panel.substr(sublime.Region(0, panel.size()))


class gs_comment_editor_save(TextCommand):
    def run(self, edit: sublime.Edit) -> None:
        panel = self.view
        window = panel.window()
        if not window or not (editor := editors.get(window.id())):
            return
        try:
            editor.save(panel.substr(sublime.Region(0, panel.size())))
        except CommentsError as e:
            flash(panel, str(e))
            return

        del editors[window.id()]
        drafts.pop(editor.draft_key, None)
        window.run_command("hide_panel", {"panel": f"output.{EDITOR_PANEL}"})
        window.focus_view(editor.view)
        refresh_visible_views()
