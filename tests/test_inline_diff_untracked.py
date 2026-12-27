import os
import subprocess

import sublime

from GitSavvy.core.commands.inline_diff import diff_view_hunks
from GitSavvy.tests.test_git.common import GitRepoTestCase

CONTENT = "a\nb\nc\n"


class TestUntrackedFile(GitRepoTestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def setUp(self):
        self.git("reset", "--hard")
        self.file_path = os.path.join(self._temp_dir, "new.txt")
        with open(self.file_path, "w", newline="\n") as f:
            f.write(CONTENT)

    def open(self, cached=False, syntax="Packages/Text/Plain text.tmLanguage"):
        self.window.run_command(
            "gs_inline_diff_open",
            {
                "repo_path": self._temp_dir,
                "file_path": self.file_path,
                "syntax": syntax,
                "cached": cached,
            },
        )
        self.view = self.window.active_view()
        self.addCleanup(self.view.close)

    def status(self):
        return self.git("status", "--short", "--", "new.txt").strip()

    def lines(self, type):
        return [self.view.substr(r) for r in self.view.get_regions(f"git-savvy-{type}-lines")]

    def go_to(self, row):
        self.view.sel().clear()
        self.view.sel().add(self.view.text_point(row, 0))

    def test_shows_all_lines_as_added_without_touching_the_index(self):
        for cached in (False, True):
            self.open(cached)
            self.assertEqual(self.lines("added"), [CONTENT])
            self.assertFalse(self.view.settings().get("git_savvy.inline_diff_view.in_cached_mode"))
            self.assertEqual(self.status(), "?? new.txt")

    def test_does_not_convert_tabs(self):
        settings = sublime.load_settings("Preferences.sublime-settings")
        before = settings.get("translate_tabs_to_spaces")
        settings.set("translate_tabs_to_spaces", True)
        self.addCleanup(settings.set, "translate_tabs_to_spaces", before)
        with open(self.file_path, "w", newline="\n") as f:
            f.write("\ta\n")
        self.open()
        self.assertEqual(self.lines("added"), ["\ta\n"])

    def test_draws_lines_before_touching_syntax_regions(self):
        # Sublime stacks regions in the order it first sees their keys.  After a restart, the
        # setting still has the keys of the syntax regions, but the view has no regions.
        self.file_path = os.path.join(self._temp_dir, "new.py")
        with open(self.file_path, "w", newline="\n") as f:
            f.write("import os\n")
        self.open(syntax="Packages/Python/Python.sublime-syntax")
        syntax_keys = self.view.settings().get("git_savvy.inline_diff_view.syntax_regions")
        self.assertTrue(syntax_keys)

        calls = []
        for name in ("add_regions", "erase_regions"):
            method = getattr(sublime.View, name)
            self.addCleanup(setattr, sublime.View, name, method)

            def recorder(view, key, *args, method=method, **kwargs):
                calls.append(key)
                return method(view, key, *args, **kwargs)

            setattr(sublime.View, name, recorder)

        self.view.run_command("gs_inline_diff_refresh", {"sync": True})
        self.assertLess(calls.index("git-savvy-added-lines"), min(calls.index(key) for key in syntax_keys))
        self.assertLess(calls.index("git-savvy-removed-lines"), min(calls.index(key) for key in syntax_keys))

    def test_stage_line_and_undo(self):
        self.open()
        self.go_to(1)
        self.view.run_command("gs_inline_diff_stage_or_reset_line")
        yield lambda: self.lines("staged") == ["b\n"]
        self.assertEqual(self.git("show", ":new.txt"), "b\n")
        self.assertEqual(self.lines("added"), ["a\n", "c\n"])

        self.view.run_command("gs_inline_diff_undo")
        yield lambda: self.lines("added") == [CONTENT]
        self.assertEqual(self.status(), "?? new.txt")

    def test_stage_and_unstage_everything_and_undo(self):
        self.open()
        self.go_to(1)
        self.view.run_command("gs_inline_diff_stage_or_reset_hunk")
        yield lambda: self.lines("staged") == [CONTENT]
        self.assertEqual(self.git("show", ":new.txt"), CONTENT)

        self.view.run_command("gs_inline_diff_stage_or_reset_hunk")
        yield lambda: self.lines("added") == [CONTENT]
        self.assertEqual(self.status(), "?? new.txt")

        self.view.run_command("gs_inline_diff_undo")
        yield lambda: self.lines("staged") == [CONTENT]
        self.assertEqual(self.status(), "A  new.txt")

    def test_staged_new_file_in_cached_mode(self):
        self.git("add", "new.txt")
        self.open(cached=True)
        self.assertEqual(self.lines("added"), [CONTENT])

    def test_does_not_discard(self):
        self.open()
        for kind in ("line", "hunk"):
            self.view.run_command(f"gs_inline_diff_stage_or_reset_{kind}", {"reset": True})
            yield "AWAIT_WORKER"
        with open(self.file_path) as f:
            self.assertEqual(f.read(), CONTENT)
        self.assertEqual(len(diff_view_hunks[self.view.id()]), 1)
