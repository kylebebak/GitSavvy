import sublime
from sublime_plugin import TextCommand

from ..git_command import GitCommand
from .branch import *
from .status import *
from .status_main_actions import *
from .tags import *


class gs_tab_cycle(TextCommand, GitCommand):
    """Replace the dashboard with the next (or previous) one."""

    commands: dict[str, tuple[str, dict[str, bool]]] = {
        "status": ("gs_show_status", {}),
        "branch": ("gs_show_branch", {}),
        "tags": ("gs_show_tags", {}),
        "graph": ("gs_graph", {"all": True}),
    }

    def run(self, edit: sublime.Edit, source: str, reverse: bool = False) -> None:
        to_load = self.get_next(source, reverse)
        window = self.view.window()
        if not window or to_load in (None, source):
            return

        window.run_command(*self.commands[to_load])
        self.view.close()

    def get_next(self, source: str, reverse: bool) -> str | None:
        tab_order: list[str] = self.savvy_settings.get("tab_order")
        if source not in tab_order:
            return tab_order[0] if tab_order else None
        return tab_order[(tab_order.index(source) + (-1 if reverse else 1)) % len(tab_order)]
