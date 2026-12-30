import os
import subprocess

import sublime
from unittesting import AWAIT_WORKER

from GitSavvy.core.commands import inline_diff
from GitSavvy.core.git_command import GitCommand
from GitSavvy.tests.mockito import unstub, verify, when
from GitSavvy.tests.test_git.common import GitRepoTestCase

HEAD = b"a\nb\nc\n"


class TestFilesWhichAreNotUtf8(GitRepoTestCase):
    """Never guess the encoding, and never write replacement characters into the repo."""

    def git(self, *args: str, **kwargs) -> bytes:
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, **kwargs)

    def setUp(self):
        self.path = os.path.join(self._temp_dir, "f.txt")
        self.write(HEAD)
        self.git("add", ".")
        self.git("commit", "--allow-empty", "-m", "Add f.txt")
        self.addCleanup(unstub)

    def write(self, content: bytes) -> None:
        with open(self.path, "wb") as f:
            f.write(content)

    def open_diff(self) -> sublime.View:
        self.window.run_command("gs_diff", {"repo_path": self._temp_dir, "file_path": self.path})
        view = self.window.active_view()
        self.addCleanup(view.close)
        return view

    def stage_hunk(self, view: sublime.View, text: str) -> None:
        view.sel().clear()
        view.sel().add(view.find(text, 0, sublime.LITERAL).a)
        view.run_command("gs_diff_stage_or_reset_hunk")

    def test_diff_does_not_stage_replacement_characters(self):
        self.write(HEAD + "é\n".encode("windows-1252"))
        view = self.open_diff()
        yield lambda: view.find("+\ufffd", 0, sublime.LITERAL)
        self.stage_hunk(view, "+\ufffd")
        yield AWAIT_WORKER
        self.assertEqual(self.git("show", ":f.txt"), HEAD)

    def test_diff_stages_real_replacement_characters(self):
        content = HEAD + "\ufffd\n".encode()
        self.write(content)
        view = self.open_diff()
        yield lambda: view.find("+\ufffd", 0, sublime.LITERAL)
        self.stage_hunk(view, "+\ufffd")
        yield AWAIT_WORKER
        self.assertEqual(self.git("show", ":f.txt"), content)

    def test_inline_diff_closes_with_an_error(self):
        # The changed line itself is fine
        content = "é\nb\n".encode("windows-1252")
        self.write(content)
        self.git("commit", "-am", "Add a line which is not UTF-8")
        self.write(content + b"c\n")
        when(sublime).error_message(...).thenReturn(None)
        self.window.run_command(
            "gs_inline_diff_open",
            {"repo_path": self._temp_dir, "file_path": self.path, "syntax": "Packages/Text/Plain text.tmLanguage"},
        )
        yield AWAIT_WORKER
        self.assertFalse([v for v in self.window.views() if v.settings().get("git_savvy.inline_diff_view")])
        verify(sublime).error_message(inline_diff.DECODE_ERROR_MESSAGE)

    def test_log_shows_commits_with_a_wrong_encoding(self):
        # `git commit` converts messages to UTF-8, but other tools don't
        commit = self.git("cat-file", "commit", "HEAD").replace(b"Add f.txt", "caf\u00e9".encode("windows-1252"))
        commit_hash = self.git("hash-object", "-t", "commit", "-w", "--stdin", input=commit).decode().strip()
        cmd = GitCommand()
        when(cmd).get_repo_path().thenReturn(self._temp_dir)
        summaries = [entry.summary for entry in cmd.log(branch=commit_hash, limit=1)]
        self.assertEqual(summaries, ["caf\ufffd"])
