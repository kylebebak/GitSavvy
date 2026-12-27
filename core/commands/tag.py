from __future__ import annotations

import re

from GitSavvy.core.base_commands import GsTextCommand
from GitSavvy.core.utils import uprint, yes_no_switch

from ...common import util
from ..git_command import GitSavvyError
from ..ui__quick_panel import noop, show_actions_panel
from ..ui_mixins.input_panel import show_single_line_input_panel

__all__ = ("gs_tag_create",)


MAYBE_SEMVER = re.compile(r"\d+\.\d+(\.\d+)?")

TAG_CREATE_PROMPT = "Enter tag:"
TAG_CREATE_MESSAGE = 'Tag "{}" created.'
TAG_CREATE_MESSAGE_PROMPT = "Enter message:"
TAG_ALREADY_EXISTS_MESSAGE = "tag '{0}' already exists"
RECREATE_TAG_UNDO_MESSAGE = """\
GitSavvy: Re-created tag '{0}', in case you want to undo, run:
  $ git tag --force {0} {1}
"""


class gs_tag_create(GsTextCommand):
    """
    Through a series of panels, allow the user to add a tag and message.
    """

    def run(self, edit: object, tag_name: str = "", target_commit: str | None = None) -> None:
        window = self.view.window()
        if not window:
            return
        self.window = window
        self.target_commit = target_commit
        show_single_line_input_panel(TAG_CREATE_PROMPT, tag_name, self.on_entered_name)

    def on_entered_name(self, tag_name: str) -> None:
        """
        After the user has entered a tag name, validate the tag name and prompt for
        a tag message.
        """
        if not tag_name:
            return

        stdout = self.git("check-ref-format", "--normalize", "refs/tags/" + tag_name, throw_on_error=False)

        if not stdout:
            util.log.display_panel(self.window, f"'{tag_name}' is not a valid tag name.")
            return None

        self.tag_name = stdout.strip()[10:]

        if MAYBE_SEMVER.search(tag_name) and self.savvy_settings.get("only_ask_to_annotate_versions"):
            show_single_line_input_panel(
                TAG_CREATE_MESSAGE_PROMPT,
                self.savvy_settings.get("default_tag_message").format(tag_name=tag_name),
                self.on_entered_message,
            )
        else:
            self.on_entered_message()

    def on_entered_message(self, message: str | None = None, force: bool = False) -> None:
        """
        Create a tag with the specified tag name and message.
        """
        try:
            if not message:
                self.git_throwing_silently("tag", yes_no_switch("--force", force), self.tag_name, self.target_commit)
            else:
                self.git_throwing_silently(
                    "tag", yes_no_switch("--force", force), self.tag_name, self.target_commit, "-F", "-", stdin=message
                )
        except GitSavvyError as e:
            if TAG_ALREADY_EXISTS_MESSAGE.format(self.tag_name) in e.stderr and not force:

                def overwrite_action():
                    old_hash = self.git("rev-parse", self.tag_name).strip()
                    uprint(RECREATE_TAG_UNDO_MESSAGE.format(self.tag_name, old_hash))
                    self.on_entered_message(message, force=True)

                show_actions_panel(
                    self.window,
                    [
                        noop(f"Abort, a tag named '{self.tag_name}' already exists."),
                        (f"Re-create the tag at {self.target_commit}.", overwrite_action),
                    ],
                )
                return

            else:
                e.show_error_panel()
                raise

        self.window.status_message(TAG_CREATE_MESSAGE.format(self.tag_name))
        util.view.refresh_gitsavvy_interfaces(self.window)
