from __future__ import annotations

import sublime
from sublime_plugin import WindowCommand

from ..git_command import GitCommand
from ..ui_mixins.input_panel import show_single_line_input_panel

__all__ = ("gs_setup_user",)


NAME_MESSAGE = "Enter your first and last name:"
EMAIL_MESSAGE = "Enter your email address:"
NO_CONFIG_MESSAGE = (
    "It looks like you haven't configured Git yet.  Would you like to enter your name and email for Git to use?"
)


class gs_setup_user(WindowCommand, GitCommand):
    """
    Set user's name and email address in global Git config.
    """

    def run(self):
        if sublime.ok_cancel_dialog(NO_CONFIG_MESSAGE):
            self.get_name()

    def get_name(self):
        show_single_line_input_panel(NAME_MESSAGE, "", self.on_done_name)

    def on_done_name(self, name):
        self.git("config", "--global", "user.name", f"{name}")
        self.get_email()

    def get_email(self):
        show_single_line_input_panel(EMAIL_MESSAGE, "", self.on_done_email)

    def on_done_email(self, email):
        self.git("config", "--global", "user.email", f"{email}")
