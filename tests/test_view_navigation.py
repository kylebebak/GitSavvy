import os
import subprocess

import sublime
from unittesting import AWAIT_WORKER

from GitSavvy.tests.parameterized import parameterized as p
from GitSavvy.tests.test_git.common import GitRepoTestCase

LINES = [f"line {n}" for n in range(1, 41)]


class TestViewNavigation(GitRepoTestCase):
    def setUp(self):
        self.views: list[sublime.View] = []
        self.write("a.txt", LINES)
        self.write("b.txt", LINES)
        self.commit("First")

    def tearDown(self):
        # Closing a view activates and thus refreshes another one.  Wait for that.
        for view in self.views:
            view.close()
            yield AWAIT_WORKER

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def path(self, name):
        return os.path.join(self._temp_dir, name)

    def write(self, name, lines):
        with open(self.path(name), "w", newline="\n") as f:
            f.write("".join(f"{line}\n" for line in lines))

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "--allow-empty", "-m", message)
        return self.git("rev-parse", "--short", "HEAD").strip()

    def changed(self, line, text):
        return [text if line_ == line else line_ for line_ in LINES]

    def run_command(self, command, **args):
        """Run a command and return the view it opened."""
        self.window.run_command(command, args)
        view = self.window.active_view()
        self.views.append(view)
        return view

    def open_file(self, name):
        view = self.window.open_file(self.path(name))
        self.views.append(view)
        return view

    def go_to(self, view, text):
        region = view.find(text, 0, sublime.FindFlags.LITERAL)
        self.assertGreaterEqual(region.a, 0, f"{text!r} is not in the view")
        view.sel().clear()
        view.sel().add(region.a)

    def line(self, view):
        return view.substr(view.line(view.sel()[0].b))

    def kind(self, view):
        return view.name().split(":")[0]

    @p.expand([("diff --git a/b.txt",), ("+++ b/b.txt",), ("+changed b",)])
    def test_from_the_full_diff_to_the_inline_diff_and_back(self, cursor):
        self.write("a.txt", self.changed("line 20", "changed a"))
        self.write("b.txt", self.changed("line 30", "changed b"))
        diff_view = self.run_command("gs_diff", repo_path=self._temp_dir)
        yield lambda: diff_view.find("changed b", 0)
        self.go_to(diff_view, cursor)
        inline_view = self.run_command("gs_inline_diff")
        self.assertEqual(inline_view.name(), "INLINE: b.txt")

        self.go_to(inline_view, "changed b")
        self.assertEqual(self.run_command("gs_full_diff"), diff_view)
        yield lambda: self.line(diff_view) == "+changed b"
        yield AWAIT_WORKER

    def test_full_diff_from_the_diff_of_a_file(self):
        self.write("a.txt", self.changed("line 20", "changed a"))
        self.write("b.txt", self.changed("line 30", "changed b"))
        file_diff = self.run_command("gs_diff", repo_path=self._temp_dir, file_path=self.path("b.txt"))
        self.go_to(file_diff, "+changed b")
        diff_view = self.run_command("gs_full_diff")
        self.assertNotEqual(diff_view, file_diff)
        yield lambda: self.line(diff_view) == "+changed b"
        self.assertTrue(diff_view.find("changed a", 0))
        yield AWAIT_WORKER

    def test_keeps_the_staged_side_and_the_line(self):
        staged = self.changed("line 30", "staged")
        self.write("b.txt", staged)
        self.git("add", ".")
        # Line numbers differ between the index and the working dir
        self.write("b.txt", ["new 1", "new 2", "new 3", *staged])

        diff_view = self.run_command("gs_diff", repo_path=self._temp_dir, in_cached_mode=True)
        yield lambda: diff_view.find("+staged", 0, sublime.FindFlags.LITERAL)
        self.go_to(diff_view, "+staged")
        inline_view = self.run_command("gs_inline_diff")
        self.assertEqual(inline_view.name(), "INLINE: b.txt, STAGE")
        self.assertEqual(self.line(inline_view), "staged")

        self.assertEqual(self.run_command("gs_full_diff"), diff_view)
        yield lambda: self.line(diff_view) == "+staged"
        self.assertTrue(diff_view.name().endswith(", STAGE"))

        for command in ("gs_diff_open_file_at_hunk", "gs_diff_show_hunk_on_working_dir"):
            self.window.focus_view(diff_view)
            yield AWAIT_WORKER
            self.go_to(diff_view, "+staged")
            diff_view.run_command(command)
            file_view = self.window.active_view()
            self.views.append(file_view)
            yield lambda: not file_view.is_loading()
            yield lambda: self.line(file_view) == "staged"

        # And from the editable file, if explicitly asked for the staged changes
        self.assertEqual(self.run_command("gs_inline_diff", cached=True), inline_view)
        self.assertEqual(self.line(inline_view), "staged")
        self.window.focus_view(file_view)
        self.run_command("gs_diff", in_cached_mode=True)
        yield lambda: self.line(diff_view) == "+staged"
        yield AWAIT_WORKER

    @p.expand([("gs_inline_diff", {}), ("gs_diff", {}), ("gs_diff", {"current_file": True})])
    def test_from_the_editable_file(self, command, args):
        staged = self.changed("line 30", "staged")
        self.write("b.txt", staged)
        self.git("add", ".")
        file_view = self.open_file("b.txt")
        yield lambda: not file_view.is_loading()
        self.go_to(file_view, "staged")

        view = self.run_command(command, **args)
        self.assertTrue(view.name().endswith(", STAGE"), view.name())
        yield lambda: self.line(view).lstrip("+") == "staged"

        # Reuses the view, but shows the unstaged changes if there are any
        self.write("b.txt", [*staged, "unstaged"])
        self.window.focus_view(file_view)
        self.assertEqual(self.run_command(command, **args), view)
        yield lambda: not view.name().endswith(", STAGE")
        yield lambda: view.find("unstaged", 0)
        yield AWAIT_WORKER

    def test_views_of_a_commit(self):
        self.write("a.txt", self.changed("line 20", "changed a"))
        self.write("b.txt", self.changed("line 30", "changed b"))
        commit = self.commit("Second")
        self.write("b.txt", ["new", *self.changed("line 30", "changed b")])
        self.commit("Third")

        file_view = self.run_command("gs_show_file_at_commit", commit_hash=commit, filepath=self.path("b.txt"))
        yield lambda: file_view.find("changed b", 0)
        self.go_to(file_view, "changed b")
        commit_view = self.run_command("gs_full_diff")
        self.assertEqual(self.kind(commit_view), "SHOW-COMMIT")
        self.assertIn(commit, commit_view.name())
        self.assertEqual(self.line(commit_view), "+changed b")

        commit_view.run_command("gs_show_commit_open_inline_diff")
        inline_view = self.window.active_view()
        self.views.append(inline_view)
        self.assertEqual(self.kind(inline_view), "INLINE")
        self.assertEqual(self.line(inline_view), "changed b")

        self.go_to(commit_view, "diff --git a/b.txt")
        self.window.focus_view(inline_view)
        self.assertEqual(self.run_command("gs_full_diff"), commit_view)
        self.assertEqual(self.line(commit_view), "+changed b")

        self.window.focus_view(file_view)
        self.assertEqual(self.run_command("gs_inline_diff"), inline_view)

        # A line far from the changes
        self.go_to(file_view, "line 5")
        self.window.focus_view(file_view)
        self.run_command("gs_full_diff")
        self.assertRegex(self.line(commit_view), "^@@ -27,")

        self.window.focus_view(file_view)
        file_diff = self.run_command("gs_diff", current_file=True)
        self.assertEqual(self.kind(file_diff), "DIFF")
        self.assertEqual(self.run_command("gs_full_diff"), commit_view)
        yield AWAIT_WORKER

    @p.expand([(False,), (True,)])
    def test_comparisons(self, from_merge_base):
        first = self.git("rev-parse", "--short", "HEAD").strip()
        self.write("b.txt", self.changed("line 30", "changed b"))
        self.commit("Second")
        self.write("a.txt", self.changed("line 20", "changed a"))
        third = self.commit("Third")
        commits = (
            {"base_commit": f"{first}...{third}"} if from_merge_base else {"base_commit": first, "target_commit": third}
        )
        diff_view = self.run_command("gs_diff", repo_path=self._temp_dir, disable_stage=True, **commits)
        yield lambda: diff_view.find("changed b", 0)
        self.go_to(diff_view, "+changed b")
        inline_view = self.run_command("gs_inline_diff")
        self.assertEqual(self.kind(inline_view), "INLINE")
        self.assertEqual(self.line(inline_view), "changed b")
        self.assertEqual(self.run_command("gs_full_diff"), diff_view)

        # Moving to another commit ends the comparison
        self.window.focus_view(inline_view)
        inline_view.run_command("gs_inline_diff_previous_commit")
        self.assertEqual(self.kind(self.run_command("gs_full_diff")), "SHOW-COMMIT")
        yield AWAIT_WORKER

    def test_does_not_close_views(self):
        self.write("b.txt", self.changed("line 30", "changed b"))
        diff_view = self.run_command("gs_diff", repo_path=self._temp_dir)
        yield lambda: diff_view.find("changed b", 0)
        for command in ("gs_diff", "gs_full_diff"):
            self.assertEqual(self.run_command(command), diff_view)
        self.go_to(diff_view, "+changed b")
        inline_view = self.run_command("gs_inline_diff")
        self.assertNotEqual(inline_view, diff_view)
        self.assertEqual(self.run_command("gs_inline_diff"), inline_view)
        self.assertTrue(diff_view.is_valid())
        yield AWAIT_WORKER

    def test_help(self):
        diff_view = self.run_command("gs_diff", repo_path=self._temp_dir)
        yield AWAIT_WORKER
        diff_view.run_command("gs_diff_help")
        help_view = self.window.active_view()
        self.views.append(help_view)
        self.assertEqual(help_view.name(), "diff help")
        self.assertTrue(help_view.is_read_only())
        self.assertEqual(self.line(help_view), "### Open ###")
        self.window.focus_view(diff_view)
        diff_view.run_command("gs_diff_help")
        self.assertEqual(self.window.active_view(), help_view)
        yield AWAIT_WORKER
