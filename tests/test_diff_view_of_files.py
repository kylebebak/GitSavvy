import os
import subprocess

import sublime
from unittesting import AWAIT_WORKER

from GitSavvy.core.commands import diff_highlighter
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

    def test_does_not_reuse_the_working_dir_diff_for_an_old_version(self):
        commit = self.git("log", "--format=%h", "--diff-filter=A", "--", "f.txt").strip()
        self.window.run_command("gs_diff", {"repo_path": self._temp_dir, "file_path": self.file_path})
        working_dir_diff = self.window.active_view()
        self.addCleanup(working_dir_diff.close)

        diff_views = []
        for _ in range(2):
            self.window.run_command("gs_show_file_at_commit", {"commit_hash": commit, "filepath": self.file_path})
            self.addCleanup(self.window.active_view().close)
            self.window.run_command("gs_diff", {"current_file": True})
            diff_views.append(self.window.active_view())
            self.addCleanup(diff_views[-1].close)

        self.assertNotEqual(diff_views[0], working_dir_diff)
        self.assertEqual(diff_views[0].settings().get("git_savvy.diff_view.target_commit"), commit)
        # But do reuse the diff of the same commit
        self.assertEqual(diff_views[0], diff_views[1])

    def test_only_redraws_on_focus_if_something_changed(self):
        self.write("a\nb\n")
        self.window.run_command("gs_diff", {"repo_path": self._temp_dir})
        view = self.window.active_view()
        self.addCleanup(view.close)

        def is_drawn():
            return view.settings().get(diff_highlighter.REGION_KEYS) and view.id() not in diff_highlighter.latest_run

        yield is_drawn
        inputs = diff_highlighter.latest_inputs[view.id()]
        keys = view.settings().get(diff_highlighter.REGION_KEYS)
        regions = [view.get_regions(key) for key in keys]

        def focus():
            GsDiffFocusEventListener().on_activated(view)

        focus()
        yield AWAIT_WORKER
        yield 100
        self.assertIs(diff_highlighter.latest_inputs[view.id()], inputs)
        self.assertEqual([view.get_regions(key) for key in keys], regions)

        self.write("a\nc\n")
        focus()
        yield lambda: view.find("^\\+c$", 0)
        yield is_drawn
        self.assertNotEqual(diff_highlighter.latest_inputs[view.id()], inputs)

        # E.g. another color scheme
        inputs = diff_highlighter.latest_inputs[view.id()]
        diff_highlighter.latest_inputs[view.id()] = inputs._replace(background="#123456")
        focus()
        yield lambda: diff_highlighter.latest_inputs[view.id()] == inputs

    def test_inline_diff_leaves_unchanged_text_alone(self):
        self.write("a\nb\n")
        args = {
            "repo_path": self._temp_dir,
            "file_path": self.file_path,
            "syntax": "Packages/Text/Plain text.tmLanguage",
        }
        self.window.run_command("gs_inline_diff_open", args)
        view = self.window.active_view()
        self.addCleanup(view.close)
        yield lambda: view.find("^b$", 0)
        yield AWAIT_WORKER
        change_count = view.change_count()
        view.run_command("gs_inline_diff_refresh", {"sync": True})
        self.assertEqual(view.change_count(), change_count)
        self.assertEqual([view.substr(r) for r in view.get_regions("git-savvy-added-lines")], ["b\n"])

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

    def test_diff_across_a_rename(self):
        def commit(message):
            self.git("add", "-A")
            self.git("commit", "-m", message)
            return self.git("rev-parse", "--short", "HEAD").strip()

        lines = "".join(f"line {n}\n" for n in range(20))
        old_path = os.path.join(self._temp_dir, "old.txt")
        new_path = os.path.join(self._temp_dir, "new.txt")

        def write(path, content):
            with open(path, "w", newline="\n") as f:
                f.write(content)

        write(old_path, lines)
        commit("Add old.txt")
        write(old_path, lines + "before\n")
        before = commit("Change old.txt")
        os.rename(old_path, new_path)
        write(new_path, lines + "before\nrenamed\n")
        renamed = commit("Rename to new.txt")

        for opener in ("gs_show_file_at_commit", "gs_inline_diff"):
            for commit_hash, added in ((before, "before"), (renamed, "renamed")):
                with self.subTest(opener=opener, added=added):
                    self.window.run_command(
                        "gs_show_file_at_commit", {"commit_hash": commit_hash, "filepath": new_path}
                    )
                    self.addCleanup(self.window.active_view().close)
                    if opener == "gs_inline_diff":
                        self.window.run_command("gs_inline_diff")
                        self.addCleanup(self.window.active_view().close)
                    self.window.run_command("gs_diff", {"current_file": True})
                    diff_view = self.window.active_view()
                    self.addCleanup(diff_view.close)
                    yield lambda: diff_view.find(f"^\\+{added}$", 0)
                    text = diff_view.substr(sublime.Region(0, diff_view.size()))
                    self.assertEqual([line for line in text.splitlines() if line.startswith("+")][1:], [f"+{added}"])

                    diff_view.sel().clear()
                    diff_view.sel().add(diff_view.find(f"^\\+{added}$", 0).a)
                    diff_view.run_command("gs_diff_open_file_at_hunk")
                    file_view = self.window.active_view()
                    self.assertTrue(file_view.settings().get("git_savvy.show_file_at_commit_view"))
                    self.addCleanup(file_view.close)
                    yield lambda: file_view.find(f"^{added}$", 0)
