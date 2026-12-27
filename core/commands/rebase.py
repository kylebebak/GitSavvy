from __future__ import annotations

import shlex

import sublime

from GitSavvy.common import util
from GitSavvy.core.base_commands import GsWindowCommand
from GitSavvy.core.runtime import on_new_thread, throttled
from GitSavvy.core.utils import get_sublime_executable

__all__ = (
    "gs_rebase_abort",
    "gs_rebase_continue",
    "gs_rebase_skip",
)


class gs_rebase_abort(GsWindowCommand):
    @on_new_thread
    def run(self) -> None:
        rebase(self, "--abort", "rebase aborted")


class gs_rebase_continue(GsWindowCommand):
    @on_new_thread
    def run(self) -> None:
        rebase(self, "--continue")


class gs_rebase_skip(GsWindowCommand):
    @on_new_thread
    def run(self) -> None:
        rebase(self, "--skip")


def rebase(cmd: GsWindowCommand, action: str, ok_message: str = "rebase finished") -> None:
    window = cmd.window
    # Git opens an editor for the commit message after a conflict was resolved.
    executable = get_sublime_executable().replace("\\", "/")
    editor = f"{shlex.quote(executable)} -w"
    try:
        cmd.git("rebase", action, show_panel=True, custom_environ={"GIT_EDITOR": editor})
        if not cmd.in_rebase():
            sublime.set_timeout(throttled(close_panel, window), 800)
    finally:
        window.status_message("rebase needs your attention" if cmd.in_rebase() else ok_message)
        util.view.refresh_gitsavvy_interfaces(window, refresh_sidebar=True)


def close_panel(window: sublime.Window) -> None:
    if window.active_panel() == "output.GitSavvy":
        window.run_command("hide_panel", {"panel": "output.GitSavvy"})
