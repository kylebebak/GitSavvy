"""
Show all open comment threads of a branch, with the code around them.

The code is shown in the format of a diff, so jumping to files works the same
way as in the diff view.
"""

from __future__ import annotations

import os

import sublime
from sublime_plugin import WindowCommand

from GitSavvy.agent_review import comments as store
from GitSavvy.agent_review.comments import Repo, Thread

from ...common import util
from ..git_command import GitCommand
from ..git_mixins.history import EMPTY_TREE
from ..parse_diff import SplittedDiff
from ..view import replace_view_content

__all__ = ("gs_comments_view",)


from collections.abc import Iterable
from typing import NamedTuple

from ..types import Row
from .comments_placement import DiffLines, ShownThread, place_thread
from .diff_highlighter import has_lost_colors, highlight_diff

type TypedLine = tuple[str, str]  # The type is one of " ", "+" or "-"

CONTEXT_LINES = 5
WHOLE_FILE = "-U1000000"


class CommentsDocument(NamedTuple):
    text: str
    shown: list[ShownThread]


class gs_comments_view(WindowCommand, GitCommand):
    def run(self) -> None:
        repo_path = self.repo_path
        for view in self.window.views():
            if is_comments_view(view) and view.settings().get("git_savvy.repo_path") == repo_path:
                self.window.focus_view(view)
                break
        else:
            view = util.view.create_scratch_view(
                self.window,
                "comments",
                {
                    "title": f"AGENT REVIEW: {os.path.basename(repo_path)}",
                    "syntax": "Packages/GitSavvy/syntax/diff_view.sublime-syntax",
                    "git_savvy.repo_path": repo_path,
                    # Otherwise long comments don't wrap either
                    "word_wrap": True,
                },
            )
        is_new = view.size() == 0
        view.run_command("gs_comments_refresh")
        if is_new:
            view.run_command("gs_comment_navigate")


def is_comments_view(view: sublime.View) -> bool:
    return bool(view.settings().get("git_savvy.comments_view"))


class CommentsDocumentMixin(GitCommand):
    def draw_comments_document(
        self, view: sublime.View, repo: Repo, threads: list[Thread], resolved_count: int
    ) -> list[ShownThread]:
        files = self.read_files(repo, sorted({t["path"] for t in threads}))
        document = make_document(repo, threads, resolved_count, files)
        if view.substr(sublime.Region(0, view.size())) != document.text or has_lost_colors(view):
            replace_view_content(view, document.text)
            whole_files = {path: (join_lines(lines, " -"), join_lines(lines, " +")) for path, lines in files.items()}
            highlight_diff(view, whole_files=whole_files)
        return document.shown

    def read_files(self, repo: Repo, paths: list[str]) -> dict[str, list[TypedLine]]:
        """Return the complete files as diffs against HEAD.  Files that are gone are omitted."""
        if not paths:
            return {}

        diff = self.git(
            "-c",
            "core.quotepath=off",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-renames",
            WHOLE_FILE,
            repo.commit or EMPTY_TREE,
            "--",
            *paths,
            working_dir=repo.root,
            decode=False,
        ).decode("utf-8", "replace")
        files = parse_whole_files(diff)
        tracked = set(self.git("ls-files", "-z", "--", *paths, working_dir=repo.root).split("\0"))
        for path in paths:
            if path not in files:
                type_ = " " if path in tracked else "+"
                if lines := store.read_lines(os.path.join(repo.root, path)):
                    files[path] = [(type_, line) for line in lines]
        return files


def parse_whole_files(diff_text: str) -> dict[str, list[TypedLine]]:
    diff = SplittedDiff.from_string(diff_text)
    files = {}
    for hunk in diff.hunks:
        if name := diff.head_for_hunk(hunk).filename():
            lines = store.split_lines(hunk.content().text)
            files[name] = [(line[:1] or " ", line[1:]) for line in lines if line[:1] != "\\"]
    return files


def join_lines(typed_lines: list[TypedLine], types: str) -> str:
    return "\n".join(line for type_, line in typed_lines if type_ in types)


def make_document(
    repo: Repo, threads: list[Thread], resolved_count: int, files: dict[str, list[TypedLine]]
) -> CommentsDocument:
    waiting = sum(not store.waits_for_agent(t) for t in threads)
    summary = f"{len(threads)} open, {waiting} waiting for you" if threads else "No open comments"
    if resolved_count:
        summary += f", {resolved_count} resolved ([X] to reopen)"
    output = [
        "",
        f"  AGENT REVIEW: {os.path.basename(repo.root)}, {repo.branch}",
        f"  {summary}",
        "",
        "--",
    ]
    shown: list[ShownThread] = []
    # Like `space_out_diff`, an empty line between files and before each hunk
    for index, path in enumerate(sorted({t["path"] for t in threads})):
        threads_ = [t for t in threads if t["path"] == path]
        if index:
            output.append("")
        if path in files:
            output += [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}"]
            append_hunks(output, shown, files[path], threads_)
        else:
            output += [f"diff --git a/{path} b/{path}", f"--- a/{path}", "+++ /dev/null"]
            for thread in threads_:
                output += ["", f"@@ -{thread['start']},{len(thread['text'])} +0,0 @@"]
                output += [f"-{line}" for line in thread["text"]]
                shown.append(ShownThread(thread, len(output) - len(thread["text"]), len(output) - 1, True))
    return CommentsDocument("\n".join(output) + "\n", shown)


def append_hunks(
    output: list[str], shown: list[ShownThread], typed_lines: list[TypedLine], threads: list[Thread]
) -> None:
    lines = DiffLines.from_typed_lines(typed_lines)
    placed = [p for t in threads if (p := place_thread(t, lines, show_outdated=True))]
    for first, last in merge_ranges(
        (max(0, p.first - CONTEXT_LINES), min(len(typed_lines) - 1, p.last + CONTEXT_LINES)) for p in placed
    ):
        output += ["", make_hunk_header(typed_lines, first, last)]
        offset = len(output) - first
        output += [type_ + line for type_, line in typed_lines[first : last + 1]]
        shown += [
            p._replace(first=p.first + offset, last=p.last + offset)
            for p in placed
            if first <= p.first and p.last <= last
        ]


def merge_ranges(ranges: Iterable[tuple[Row, Row]]) -> list[tuple[Row, Row]]:
    """Merge overlapping and adjacent ranges."""
    merged: list[tuple[Row, Row]] = []
    for first, last in sorted(ranges):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(last, merged[-1][1]))
        else:
            merged.append((first, last))
    return merged


def make_hunk_header(typed_lines: list[TypedLine], first: Row, last: Row) -> str:
    def position(types: str) -> str:
        before = sum(type_ in types for type_, _ in typed_lines[:first])
        length = sum(type_ in types for type_, _ in typed_lines[first : last + 1])
        return f"{before + 1 if length else before},{length}"

    return f"@@ -{position(' -')} +{position(' +')} @@"
