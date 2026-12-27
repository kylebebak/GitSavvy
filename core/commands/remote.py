from __future__ import annotations

import re

import sublime

from GitSavvy.core.base_commands import GsWindowCommand
from GitSavvy.core.fns import filter_

from ...common import util
from ..ui_mixins.input_panel import show_single_line_input_panel
from ..ui_mixins.quick_panel import show_remote_panel

__all__ = (
    "gs_remote_add",
    "gs_remote_remove",
    "gs_remote_rename",
)


HUBS = ["https://github.com/", "https://bitbucket.org/"]


def parse_url_from_clipboard(clip_content: str) -> str:
    if not clip_content:
        return ""

    if clip_content.endswith(".git") and re.match(r"^(https?|git)://|git@", clip_content):
        return clip_content

    for hub in HUBS:
        if clip_content.startswith(hub):
            path = clip_content[len(hub) :]
            try:
                owner, name = filter_(path.split("/")[:2])
            except ValueError:
                return ""
            else:
                return f"{hub}{owner}/{name}.git"
    return ""


class gs_remote_add(GsWindowCommand):
    """
    Add remotes
    """

    def run(self):
        clip_content = sublime.get_clipboard(256).strip()
        show_single_line_input_panel("Remote URL", parse_url_from_clipboard(clip_content), self.on_enter_remote)

    def on_enter_remote(self, input_url):
        self.url = input_url
        owner = self.username_from_url(input_url)

        show_single_line_input_panel("Remote name", owner, self.on_enter_name)

    def on_enter_name(self, remote_name):
        self.git("remote", "add", remote_name, self.url)
        if self.savvy_settings.get("fetch_new_remotes", True) or sublime.ok_cancel_dialog(
            "Your remote was added successfully.  Would you like to fetch from this remote?"
        ):
            self.window.run_command("gs_fetch", {"remote": remote_name})


class gs_remote_remove(GsWindowCommand):
    """
    Remove remotes
    """

    def run(self):
        show_remote_panel(self.on_remote_selection, show_url=True)

    @util.actions.destructive(description="remove a remote")
    def on_remote_selection(self, remote):
        self.git("remote", "remove", remote)
        util.view.refresh_gitsavvy_interfaces(self.window, refresh_status_bar=False)


class gs_remote_rename(GsWindowCommand):
    """
    Reame remotes
    """

    def run(self):
        show_remote_panel(self.on_remote_selection, show_url=True)

    def on_remote_selection(self, remote):
        self.remote = remote
        show_single_line_input_panel("New name", remote, self.on_enter_name)

    def on_enter_name(self, new_name):
        if not new_name:
            return
        if new_name == self.remote:
            return
        self.git("remote", "rename", self.remote, new_name)
        self.window.status_message(f"remote {self.remote} was renamed as {new_name}.")
        util.view.refresh_gitsavvy_interfaces(self.window, refresh_status_bar=False)
