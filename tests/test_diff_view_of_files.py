import os
import subprocess

from GitSavvy.core.commands.diff import GsDiffFocusEventListener
from GitSavvy.tests.test_git.common import GitRepoTestCase


class TestDiffViewOfFiles(GitRepoTestCase):
    def setUp(self):
        self.file_path = os.path.join(self._temp_dir, "f.txt")
        self.write("a\n")
        self.git("add", ".")
        self.git("commit", "-m", "Add f.txt", "--allow-empty")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def write(self, content):
        with open(self.file_path, "w", newline="\n") as f:
            f.write(content)

    def test_diff_of_initial_revision(self):
        commit = self.git("log", "--format=%h", "--diff-filter=A", "--", "f.txt").strip()
        self.window.run_command("gs_show_file_at_commit", {"commit_hash": commit, "filepath": self.file_path})
        file_view = self.window.active_view()
        self.addCleanup(file_view.close)
        self.window.run_command("gs_diff", {"file_path": self.file_path})
        diff_view = self.window.active_view()
        self.addCleanup(diff_view.close)
        yield lambda: diff_view.find("^\\+a$", 0)

    def test_refresh_diff_next_to_reloaded_file(self):
        self.window.set_layout({"cols": [0.0, 0.5, 1.0], "rows": [0.0, 1.0], "cells": [[0, 0, 1, 1], [1, 0, 2, 1]]})
        self.window.focus_group(0)
        file_view = self.window.open_file(self.file_path)
        self.addCleanup(file_view.close)
        yield lambda: not file_view.is_loading()

        self.window.focus_group(1)
        self.window.run_command("gs_diff", {"repo_path": self._temp_dir})
        diff_view = self.window.active_view()
        self.addCleanup(diff_view.close)
        self.assertEqual(self.window.get_view_index(diff_view)[0], 1)
        yield "AWAIT_WORKER"

        self.write("a\nb\n")
        # Sublime only calls this for files changed by other programs
        GsDiffFocusEventListener().on_reload(file_view)
        yield lambda: diff_view.find("^\\+b$", 0)
