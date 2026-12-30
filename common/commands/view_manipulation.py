from sublime_plugin import TextCommand

from ...core.git_command import GitCommand

__all__ = ("gs_handle_arrow_keys",)


class gs_handle_arrow_keys(TextCommand, GitCommand):
    """
    Set the arrow_keys_navigation view setting if needed.
    It allows navigation by using arrow keys.
    """

    def run(self, edit):
        if self.savvy_settings.get("arrow_keys_navigation"):
            self.view.settings().set("git_savvy.arrow_keys_navigation", True)
