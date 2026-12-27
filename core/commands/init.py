from __future__ import annotations

import os

import sublime

from GitSavvy.core.base_commands import GsWindowCommand

from ...common import util
from ..git_command import is_git_directory

__all__ = ("gs_offer_init",)


declined_folders: set[str] = set()


class gs_offer_init(GsWindowCommand):
    """
    Offer to run `git init` after a command found no repo.  Ask once per folder and session.
    """

    def run(self, folder: str) -> None:
        # A command may look for the repo, and thus get us here, multiple times
        if folder in declined_folders or is_git_directory(os.path.join(folder, ".git")):
            return

        name = folder.replace(os.path.expanduser("~"), "~", 1)
        if not sublime.ok_cancel_dialog(f"{name} isn't a Git repo.\n\nRun `git init` there?", "Run git init"):
            declined_folders.add(folder)
            return

        self.git("init", working_dir=folder)
        self.window.status_message(f"Initialized a Git repo in {name}.")
        util.view.refresh_gitsavvy(self.window.active_view())
