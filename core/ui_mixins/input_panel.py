from __future__ import annotations

from collections.abc import Callable

import sublime

ValueCallback = Callable[[str], None]
CancelCallback = Callable[[], None]


def show_single_line_input_panel(
    caption: str,
    initial_text: str,
    on_done: ValueCallback,
    on_change: ValueCallback | None = None,
    on_cancel: CancelCallback | None = None,
    select_text: bool = True,
) -> sublime.View:
    window = sublime.active_window()
    v = window.show_input_panel(caption, initial_text, on_done, on_change, on_cancel)
    if select_text:
        v.run_command("select_all")
    v.settings().set("git_savvy.single_line_input_panel", True)
    return v
