from __future__ import annotations

import os

import sublime
from sublime_plugin import EventListener, WindowCommand

from ..core.settings import SettingsMixin
from ..core.utils import focus_view
from . import util

IGNORE_NEXT_ACTIVATE = False
SEEN = set()


class GsInterfaceFocusEventListener(EventListener):
    """
    Trigger handlers for view life-cycle events.
    """

    # When the user just opened e.g. the goto or command palette overlay
    # prevent a refresh signal on closing that panel.
    # Whitelist "Terminus" which reports itself as a widget.
    def on_deactivated(self, view):
        global IGNORE_NEXT_ACTIVATE
        settings = view.settings()
        IGNORE_NEXT_ACTIVATE = settings.get("is_widget") and not settings.get("terminus_view")

    def on_activated(self, view):
        global IGNORE_NEXT_ACTIVATE
        vid = view.id()
        if vid in SEEN and IGNORE_NEXT_ACTIVATE:
            return

        if view.settings().get("is_widget"):
            return

        SEEN.add(vid)
        util.view.refresh_gitsavvy(view)

    def on_close(self, view):
        SEEN.discard(view.id())
        util.view.handle_closed_view(view)


NATIVE_GIT_EDITOR_FILES = {
    "MERGE_MSG",
    "COMMIT_EDITMSG",
    "PULLREQ_EDITMSG",
    "git-rebase-todo",
}


class GitCommandFromTerminal(EventListener, SettingsMixin):
    def on_load(self, view: sublime.View) -> None:
        file_path = view.file_name()
        if not file_path:
            return

        basename = os.path.basename(file_path)
        if basename in NATIVE_GIT_EDITOR_FILES:
            view.set_scratch(True)
            if basename != "git-rebase-todo":
                util.view.mark_as_lintable(view)

            # Sublime has problems focusing the view for example if we
            # start a "rebase -i" session from within Sublime itself,
            # e.g. using "Terminus".  So we try to force focus
            # here.
            focus_view(view)

    def on_pre_close(self, view: sublime.View) -> None:
        file_path = view.file_name()
        if file_path and os.path.basename(file_path) in NATIVE_GIT_EDITOR_FILES and os.path.exists(file_path):
            view.run_command("save")


PROJECT_MSG = """
<body>
<p>Add the key <code>"GitSavvy"</code> as follows</p>
<code>
{<br>
  "settings": {<br>
    "GitSavvy": {<br>
        // GitSavvy settings go here<br>
    }<br>
  }<br>
}<br>
</code>
</body>
""".replace(" ", "&nbsp;")


class ProjectSettingsListener(EventListener):
    def on_post_window_command(self, window, command, args):
        if command == "edit_settings" and args.get("user_file", "").endswith(".sublime-project"):
            view = sublime.active_window().active_view()
            data = window.project_data()
            if view and "GitSavvy" not in data.get("settings", {}):
                sublime.set_timeout_async(lambda: view.show_popup(PROJECT_MSG, max_width=550))


class GsEditProjectSettingsCommand(WindowCommand):
    def run(self):
        project_file_name = self.window.project_file_name()
        project_data = self.window.project_data()
        if not project_file_name or project_data is None:
            sublime.error_message("No project data found.")
            return

        self.window.run_command(
            "edit_settings",
            {"user_file": project_file_name, "base_file": "${packages}/GitSavvy/GitSavvy.sublime-settings"},
        )
