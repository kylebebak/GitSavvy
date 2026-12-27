import os
import subprocess

import sublime

from GitSavvy.tests.test_git.common import GitRepoTestCase

HEAD = "a\nb\nc\nd\ne\nf\ng\n"
INDEX = "new\na\nb\nC1\nC2\nd\ne\nf\ng\n"
WORKING_DIR = "new\na\nb\nC1\nC2\nd\ne\nf\nG\n"


class TestStagedHunksInUnstagedView(GitRepoTestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def write(self, content):
        with open(self.file_path, "w", newline="\n") as f:
            f.write(content)

    def setUp(self):
        self.file_path = os.path.join(self._temp_dir, "f.txt")
        self.write(HEAD)
        self.git("add", ".")
        self.git("commit", "-m", "Add f.txt", "--allow-empty")
        self.write(INDEX)
        self.git("add", ".")
        self.write(WORKING_DIR)
        self.window.run_command(
            "gs_inline_diff_open",
            {
                "repo_path": self._temp_dir,
                "file_path": self.file_path,
                "syntax": "Packages/Text/Plain text.tmLanguage",
                # At "d", to not depend on the auto scroll
                "match_position": (5, 0, None),
            },
        )
        self.view = self.window.active_view()
        self.addCleanup(self.view.close)

    def row(self):
        return self.view.rowcol(self.view.sel()[0].b)[0]

    def navigate(self, **args):
        self.view.run_command("gs_inline_diff_navigate_hunk", args)
        return self.row()

    def index(self):
        return self.git("show", ":f.txt")

    def test_navigation(self):
        self.assertEqual(self.view.substr(self.view.line(self.view.sel()[0])), "d")
        self.assertEqual(self.navigate(forward=False, include_staged=True), 3)
        self.assertEqual(self.navigate(forward=False, include_staged=True), 0)
        self.assertEqual(self.navigate(forward=True, include_staged=True), 3)
        self.assertEqual(self.navigate(forward=True), 8)

    def test_highlights_staged_lines(self):
        regions = [self.view.substr(r) for r in self.view.get_regions("git-savvy-staged-lines")]
        self.assertEqual(regions, ["new\n", "C1\nC2\n"])

    def test_unstage_hunk_and_undo(self):
        self.navigate(forward=False, include_staged=True)
        self.view.run_command("gs_inline_diff_stage_or_reset_hunk")
        yield lambda: self.index() == "new\na\nb\nc\nd\ne\nf\ng\n"
        yield lambda: self.view.substr(self.view.line(self.view.sel()[0])) == "C1"

        self.view.run_command("gs_inline_diff_undo")
        yield lambda: self.index() == INDEX

    def test_unstage_line(self):
        self.navigate(forward=False, include_staged=True)
        self.view.run_command("gs_inline_diff_stage_or_reset_line")
        yield lambda: self.index() == "new\na\nb\nC2\nd\ne\nf\ng\n"

    def test_stage_line_while_refreshing(self):
        self.write(WORKING_DIR + "x\ny\nz\n")
        self.view.run_command("gs_inline_diff_refresh", {"sync": True})
        self.view.sel().clear()
        self.view.sel().add(self.view.find("^y$", 0).a)
        # Somebody else, e.g. an agent, adds a line.  Never stage another line than the user saw.
        self.write(WORKING_DIR + "new\nx\ny\nz\n")
        self.view.run_command("gs_inline_diff_refresh", {"sync": False})
        self.view.run_command("gs_inline_diff_stage_or_reset_line")
        yield lambda: self.view.find("^new$", 5)
        yield "AWAIT_WORKER"
        self.assertIn(self.index(), (INDEX, INDEX + "y\n"))

    def test_does_not_discard_staged_lines(self):
        self.navigate(forward=False, include_staged=True)
        self.view.run_command("gs_inline_diff_stage_or_reset_hunk", {"reset": True})
        yield "AWAIT_WORKER"
        self.assertEqual(self.index(), INDEX)
        with open(self.file_path) as f:
            self.assertEqual(f.read(), WORKING_DIR)


class TestUnusualLineSeparators(GitRepoTestCase):
    """Git and Sublime only end lines at a newline, but `str.splitlines` also at e.g. form feeds."""

    def test_stage_line(self):
        head = "a\n\f\nb\u2028b\nc\nd\ne\n"
        path = os.path.join(self._temp_dir, "f.txt")

        def write(content):
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self._temp_dir, encoding="utf-8")

        write(head)
        git("add", ".")
        git("commit", "-m", "Add f.txt")
        write(head + "x\ny\nz\n")
        self.window.run_command(
            "gs_inline_diff_open",
            {"repo_path": self._temp_dir, "file_path": path, "syntax": "Packages/Text/Plain text.tmLanguage"},
        )
        view = self.window.active_view()
        self.addCleanup(view.close)
        yield lambda: view.size()
        self.assertEqual(view.substr(sublime.Region(0, view.size())), head + "x\ny\nz\n")

        view.sel().clear()
        view.sel().add(view.find("^y$", 0))
        view.run_command("move_to", {"to": "bol"})
        view.run_command("gs_inline_diff_stage_or_reset_line")
        yield lambda: git("diff", "--cached")
        self.assertEqual(git("show", ":f.txt"), head + "y\n")


class TestDiscard(GitRepoTestCase):
    def test_discard_line_which_exists_twice(self):
        path = os.path.join(self._temp_dir, "f.txt")

        def write(content):
            with open(path, "w", newline="\n") as f:
                f.write(content)

        def read():
            with open(path) as f:
                return f.read()

        write("a\nb\n")
        subprocess.check_output(["git", "add", "."], cwd=self._temp_dir)
        subprocess.check_output(["git", "commit", "-m", "Add f.txt"], cwd=self._temp_dir)
        changed = "}\nx\na\n}\ny\nb\n"
        write(changed)
        self.window.run_command(
            "gs_inline_diff_open",
            {"repo_path": self._temp_dir, "file_path": path, "syntax": "Packages/Text/Plain text.tmLanguage"},
        )
        view = self.window.active_view()
        self.addCleanup(view.close)
        yield lambda: view.size()

        view.sel().clear()
        view.sel().add(view.text_point(3, 0))
        view.run_command("gs_inline_diff_stage_or_reset_line", {"reset": True})
        yield lambda: read() != changed
        self.assertEqual(read(), "}\nx\na\ny\nb\n")

        view.run_command("gs_inline_diff_undo")
        yield lambda: read() == changed
