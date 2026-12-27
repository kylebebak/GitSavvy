import os
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from GitSavvy.common import util
from GitSavvy.core.commands import rebase
from GitSavvy.core.git_command import GitCommand


class Command(GitCommand):
    def __init__(self, repo_path):
        self.window = MagicMock()
        self._repo_path = repo_path

    @property
    def repo_path(self):
        return self._repo_path


class TestRebase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = os.path.realpath(tmp.name)
        refresh = patch.object(util.view, "refresh_gitsavvy_interfaces")
        refresh.start()
        self.addCleanup(refresh.stop)

        self.git("init", "-b", "master")
        for name in ("one", "two", "three"):
            with open(os.path.join(self.repo, name), "w") as f:
                f.write(name)
            self.git("add", name)
            self.git("commit", "-m", name)
        # Stop at the commit "two"
        self.git("rebase", "-i", "HEAD~2", env={**os.environ, "GIT_SEQUENCE_EDITOR": "sed -i.bak 1s/^pick/edit/"})
        self.cmd = Command(self.repo)
        self.assertTrue(self.cmd.in_rebase())

    def git(self, *args, **kwargs):
        config = ("-c", "user.name=Me", "-c", "user.email=me@example.com", "-c", "commit.gpgsign=false")
        return subprocess.run(
            ("git", *config, *args), cwd=self.repo, check=True, capture_output=True, text=True, **kwargs
        ).stdout

    def subjects(self):
        return self.git("log", "--format=%s", "master").split()

    def test_continue(self):
        rebase.rebase(self.cmd, "--continue")
        self.assertFalse(self.cmd.in_rebase())
        self.assertEqual(self.subjects(), ["three", "two", "one"])
        self.cmd.window.status_message.assert_called_with("rebase finished")

    def test_abort(self):
        self.git("reset", "--hard", "HEAD~1")
        rebase.rebase(self.cmd, "--abort", "rebase aborted")
        self.assertFalse(self.cmd.in_rebase())
        self.assertEqual(self.subjects(), ["three", "two", "one"])
        self.cmd.window.status_message.assert_called_with("rebase aborted")
