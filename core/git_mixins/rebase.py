from __future__ import annotations

import re

from GitSavvy.core.fns import filter_
from GitSavvy.core.git_command import mixin_base

EXTRACT_BRANCH_NAME = re.compile(r'^[^[]+\[(.*?)(?:[\^\~]+[\d]*)*\]')


class NearestBranchMixin(mixin_base):
    """ Provide reusable methods for detecting the nearest of a branch relatives """

    def branch_relatives(self, branch: str) -> list[str]:
        """ Get list of all relatives from ``git show-branch`` results """
        output: str = self.git("show-branch", "--no-color")

        try:
            prelude, body = re.split(r'^-+$', output, flags=re.M)
        except ValueError:
            # If there is only one branch, git changes the output format
            # and omits the prelude and column indicator.
            lines = filter_(output.splitlines())
        else:
            match = re.search(r'^(\s+)\*', prelude, re.M)
            if not match:
                print(f"branch {branch} not found in header information")
                return []

            branch_column = len(match.group(1))
            lines = (
                line
                for line in filter_(body.splitlines())
                if line[branch_column] != ' '
            )

        relatives: list[str] = []
        for line in lines:
            match = EXTRACT_BRANCH_NAME.match(line)
            if match:
                branch_name = match.group(1)
                if branch_name != branch and branch_name not in relatives:
                    relatives.append(branch_name)

        return relatives

    def nearest_branch(self, branch: str | None, default: str = "master") -> str:
        """
        Find the nearest commit in current branch history that exists
        on a different branch and return that branch name.

        If no such branch is found, return the given default ("master" if not
        specified).

        """
        relatives = self.branch_relatives(branch or default)
        if not relatives:
            return default

        return relatives[0]
