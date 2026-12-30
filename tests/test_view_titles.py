import os
import re
import subprocess

from unittesting import AWAIT_WORKER

from GitSavvy.tests.test_git.common import GitRepoTestCase


class TestViewTitles(GitRepoTestCase):
    def test_show_the_hash_and_the_date_but_not_the_subject(self):
        file_path = os.path.join(self._temp_dir, "f.txt")
        with open(file_path, "w", newline="\n") as f:
            f.write("a\n")
        for args in (["add", "."], ["commit", "-m", "Subject"]):
            subprocess.check_output(["git", *args], cwd=self._temp_dir)

        for command, args, start in (
            ("gs_show_commit", {}, "SHOW-COMMIT: "),
            ("gs_show_file_at_commit", {"filepath": file_path}, "FILE: f.txt, "),
        ):
            self.window.run_command(command, {"commit_hash": "HEAD", **args})
            view = self.window.active_view()
            self.addCleanup(view.close)
            date = r"\d{4}-\d\d-\d\d"
            yield lambda view=view: re.search(date, view.name())
            title = re.sub(r"\b[0-9a-f]{7,}\b", "HASH", view.name())
            self.assertRegex(title, rf"^{re.escape(start)}HASH, {date}$")
            yield AWAIT_WORKER  # Don't close the view while it still updates
