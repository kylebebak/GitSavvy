import os
import re
import subprocess

from unittesting import AWAIT_WORKER

from GitSavvy.core.utils import truncate
from GitSavvy.tests.parameterized import parameterized as p
from GitSavvy.tests.test_git.common import GitRepoTestCase


class TestViewTitles(GitRepoTestCase):
    @p.expand(
        [
            ("Fix the title of a commit", 25, "Fix the title of a commit"),
            ("Fix the title of a commit!", 25, "Fix the title of a commit…"),
            ("Fix the title", 4, "Fix…"),
            ("Fix the title", None, "Fix the title"),
        ]
    )
    def test_truncate(self, text, max_chars, expected):
        self.assertEqual(truncate(text, max_chars), expected)

    def test_long_subjects_are_cut_off(self):
        file_path = os.path.join(self._temp_dir, "f.txt")
        with open(file_path, "w", newline="\n") as f:
            f.write("a\n")
        subject = "Remove git init and clone, and unused functions"
        for args in (["add", "."], ["commit", "-m", subject]):
            subprocess.check_output(["git", *args], cwd=self._temp_dir)

        for command, args, start in (
            ("gs_show_commit", {}, "SHOW-COMMIT: HASH, "),
            ("gs_show_file_at_commit", {"filepath": file_path}, "FILE: f.txt, HASH "),
        ):
            self.window.run_command(command, {"commit_hash": "HEAD", **args})
            view = self.window.active_view()
            self.addCleanup(view.close)
            yield lambda view=view: "…" in view.name()
            title = re.sub(r"\b[0-9a-f]{7,}\b", "HASH", view.name())
            self.assertRegex(title, rf"^{re.escape(start)}Remove git init and clone…, \d{{4}}-\d\d-\d\d$")
            yield AWAIT_WORKER  # Don't close the view while it still updates
