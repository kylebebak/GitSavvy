import os
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from GitSavvy.core import git_command
from GitSavvy.core.commands import init


class TestInit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.realpath(tmp.name)
        self.window = MagicMock()
        self.window.folders.return_value = [self.folder]
        self.window.extract_variables.return_value = {}
        self.window.active_view.return_value.settings.return_value = {}
        self.cmd = init.gs_offer_init(self.window)

    def offer(self, answer):
        with patch.object(init, "sublime") as sublime, patch.object(init.util.view, "refresh_gitsavvy"):
            sublime.ok_cancel_dialog.return_value = answer
            self.cmd.run(self.folder)
            return sublime.ok_cancel_dialog.called

    def is_repo(self):
        return os.path.isdir(os.path.join(self.folder, ".git"))

    def test_runs_git_init(self):
        self.assertTrue(self.offer(True))
        self.assertTrue(self.is_repo())
        self.assertFalse(self.offer(True))

    def test_asks_only_once_if_declined(self):
        self.addCleanup(init.declined_folders.discard, self.folder)
        self.assertTrue(self.offer(False))
        self.assertFalse(self.offer(True))
        self.assertFalse(self.is_repo())

    def test_offers_init_after_repo_was_deleted(self):
        subprocess.run(("git", "init"), cwd=self.folder, check=True, capture_output=True)
        self.assertEqual(self.cmd.get_repo_path(), self.folder)

        os.rename(os.path.join(self.folder, ".git"), os.path.join(self.folder, "deleted"))
        with patch.object(git_command, "enqueue_on_worker") as enqueue:
            self.assertRaises(ValueError, self.cmd.get_repo_path)
        enqueue.assert_called_once_with(self.window.run_command, "gs_offer_init", {"folder": self.folder})
