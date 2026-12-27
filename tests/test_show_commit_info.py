import os
import subprocess

from GitSavvy.tests.test_git.common import GitRepoTestCase


class TestMaximizeCommitInfoPanel(GitRepoTestCase):
    def test_keeps_the_cursor(self):
        with open(os.path.join(self._temp_dir, "f.txt"), "w", newline="\n") as f:
            f.write("a\nb\nc\n")
        subprocess.check_output(["git", "add", "."], cwd=self._temp_dir)
        subprocess.check_output(["git", "commit", "-m", "Add f.txt"], cwd=self._temp_dir)

        self.window.run_command("gs_show_commit_info", {"commit_hash": "HEAD"})
        panel = self.window.find_output_panel("show_commit_info")
        self.addCleanup(self.window.destroy_output_panel, "show_commit_info")
        yield lambda: panel.find("^\\+b$", 0)
        cursor = panel.find("^\\+b$", 0).a
        panel.sel().clear()
        panel.sel().add(cursor)

        panel.run_command("gs_show_commit_info_maximize_panel")
        view = self.window.active_view()
        self.addCleanup(view.close)
        self.assertTrue(view.settings().get("git_savvy.show_commit_view"))
        self.assertEqual([(s.a, s.b) for s in view.sel()], [(cursor, cursor)])
