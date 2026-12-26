import os
import subprocess

from unittesting import DeferrableTestCase

from GitSavvy.core.commands.line_blame import KEY, gs_refresh_line_blame, time_ago
from GitSavvy.tests.parameterized import parameterized as p
from GitSavvy.tests.test_git.common import GitRepoTestCase


class TestTimeAgo(DeferrableTestCase):
    @p.expand(
        [
            (0, "just now"),
            (60, "1 minute ago"),
            (7300, "2 hours ago"),
            (86400 * 29, "29 days ago"),
            (86400 * 364, "12 months ago"),
            (86400 * 365 * 4, "4 years ago"),
        ]
    )
    def test_time_ago(self, seconds, expected):
        self.assertEqual(time_ago(seconds), expected)


class TestLineBlame(GitRepoTestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def commit(self, name, content, message):
        with open(os.path.join(self._temp_dir, name), "w", newline="") as f:
            f.write(content)
        self.git("add", ".")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def go_to(self, view, line):
        view.run_command("goto_line", {"line": line})

    def test_blame(self):
        self.commit("old.txt", "1\n2\n3\n4\n5\n6\n", "First")
        second = self.commit("old.txt", "0\n1\n2\n3\nfour\n5\n6\n", "Second <b>")
        self.git("mv", "old.txt", "new.txt")
        self.git("commit", "-m", "Rename")
        third = self.commit("new.txt", "00\n0\n1\n2\n3\nfour\n5\n6\n", "Third")

        view = self.window.open_file(os.path.join(self._temp_dir, "new.txt"))
        yield lambda: not view.is_loading()
        yield lambda: view.get_status(KEY).startswith(f"{third[:7]} | ")

        # An unsaved line above, and a line from before the rename
        view.run_command("insert", {"characters": "unsaved\n"})
        self.go_to(view, 7)
        yield lambda: view.get_status(KEY).startswith(f"{second[:7]} | ")
        self.assertEqual([view.rowcol(r.a)[0] for r in view.get_regions(KEY)], [6])

        command = gs_refresh_line_blame(view)
        blame = command.blame_line(os.path.realpath(view.file_name()), 7)
        self.assertEqual((blame.commit_hash, blame.line, blame.summary), (second, 5, "Second <b>"))

        command.open_commit(blame)
        diff_view = self.window.active_view()
        self.addCleanup(diff_view.close)
        self.assertTrue(diff_view.settings().get("git_savvy.inline_diff_view"))
        yield lambda: diff_view.size() > 0
        self.assertEqual(diff_view.substr(diff_view.line(diff_view.sel()[0])), "four")
        self.assertEqual(
            [diff_view.substr(r) for r in diff_view.get_regions("git-savvy-added-lines")], ["0\n", "four\n"]
        )

        # Uncommitted lines have no blame
        self.window.focus_view(view)
        self.go_to(view, 1)
        yield 800
        self.assertEqual(view.get_status(KEY), "")
        view.set_scratch(True)
        view.close()
