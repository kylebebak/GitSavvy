from __future__ import annotations

from sublime_plugin import WindowCommand

from GitSavvy.core.git_command import GitCommand
from GitSavvy.core.ui__quick_panel import show_noop_panel
from GitSavvy.core.ui_mixins.quick_panel import show_remote_panel

__all__ = ("gs_github_configure_remote",)


class gs_github_configure_remote(WindowCommand, GitCommand):
    def run(self):
        remotes = self.get_remotes()
        if len(remotes) == 0:
            self.persist_integration(None)
            show_noop_panel(self.window, "No remotes are defined")
            return

        def on_done(remote_name):
            self.persist_integration(remote_name)
            self.window.status_message(f"Configured {remote_name} to be the integration remote.")

        show_remote_panel(on_done, remotes=remotes, allow_direct=True)

    def persist_integration(self, remote_name: str | None) -> None:
        self.git("config", "--local", "--unset-all", "GitSavvy.ghRemote", throw_on_error=False)
        if remote_name:
            self.git("config", "--local", "--add", "GitSavvy.ghRemote", remote_name)
