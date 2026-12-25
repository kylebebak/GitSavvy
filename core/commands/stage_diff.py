"""
Implements a special view that displays an editable diff of unstaged changes.
"""

import os

import sublime
from sublime_plugin import TextCommand, WindowCommand

from ...common import util
from ..git_command import GitCommand
from ..view import replace_view_content

TITLE = "STAGE-DIFF: {}"
MESSAGE = f"Press {util.super_key}-Enter to apply the diff.  Close the window to cancel."


class GsStageDiffCommand(WindowCommand, GitCommand):
    """
    Create a new view to display the project's unstaged changes.
    """

    def run(self):
        repo_path = self.repo_path
        stage_diff_view = util.view.create_scratch_view(
            self.window,
            "git_stage_diff",
            {
                "syntax": "Packages/GitSavvy/syntax/diff.sublime_syntax",
                "title": TITLE.format(os.path.basename(repo_path)),
                "read_only": False,
                "git_savvy.repo_path": repo_path,
            },
        )

        stdout = self.git("diff", "--no-color")
        content = MESSAGE + "\n\n" + stdout
        replace_view_content(stage_diff_view, content)


class GsStageDiffApplyCommand(TextCommand, GitCommand):
    """
    Apply the commit as it is presented in the view to the index. Then close the view.
    """

    def run(self, edit):
        diff_content = self.view.substr(sublime.Region(0, self.view.size()))
        self.git("apply", "--cached", "-", stdin=diff_content)
        self.view.close()
