from __future__ import annotations

import re
import shlex

import sublime

from GitSavvy.core.base_commands import Args, GsTextCommand, Kont
from GitSavvy.core.fns import filter_
from GitSavvy.core.git_command import GitSavvyError
from GitSavvy.core.utils import flash

__all__ = (
    "gs_log_graph_add_previous_tip",
    "gs_log_graph_remove_previous_tip",
)


def take_current_branch_name(cmd: GsTextCommand, args: Args, done: Kont) -> None:
    current_branch_name = cmd.get_current_branch_name()
    if current_branch_name:
        done(current_branch_name)
    else:
        cmd.window.status_message("Not in detached state.")


def get_filters(view: sublime.View) -> str:
    settings = view.settings()
    return (
        settings.get("git_savvy.log_graph_view.filters", "")
        if settings.get("git_savvy.log_graph_view.apply_filters")
        else ""
    )


def set_filters(view: sublime.View, new_filters: str) -> None:
    settings = view.settings()
    settings.set("git_savvy.log_graph_view.filters", new_filters)
    if not settings.get("git_savvy.log_graph_view.apply_filters"):
        settings.set("git_savvy.log_graph_view.apply_filters", True)
        settings.set("git_savvy.log_graph_view.paths", [])


class gs_log_graph_add_previous_tip(GsTextCommand):
    defaults = {
        "branch_name": take_current_branch_name,
    }

    def run(self, edit, branch_name: str):
        view = self.view
        settings = view.settings()

        def probe_tip(ref: str) -> bool:
            try:
                commit_hash = self.git_throwing_silently("rev-parse", "--short", ref).strip()
            except GitSavvyError as e:
                if f"log for '{branch_name}'" in e.stderr:
                    flash(view, f"The branch '{branch_name}' has no older tip.")
                else:
                    e.show_error_panel()
                    raise
                return False
            else:
                settings.set("git_savvy.log_graph_view.follow", commit_hash)
                return True

        filters = get_filters(view)
        reflog_matcher = re.compile(rf"{re.escape(branch_name)}@{{(?P<revision>\d+)}}")
        filters_splitted = shlex.split(filters)
        matches = [(idx, match) for idx, part in enumerate(filters_splitted) if (match := reflog_matcher.search(part))]
        if matches:
            idx, last_ref = matches[-1]
            previous_tip = f"{branch_name}@{{{int(last_ref.group(1)) + 1}}}"
            if not probe_tip(previous_tip):
                return

            new_filters = " ".join(previous_tip if idx == idx_ else part for idx_, part in enumerate(filters_splitted))

        else:
            previous_tip = f"{branch_name}@{{1}}"
            if not probe_tip(previous_tip):
                return

            new_filters = " ".join(filter_((filters, previous_tip)))

        set_filters(view, new_filters)
        view.run_command("gs_log_graph_refresh")


class gs_log_graph_remove_previous_tip(GsTextCommand):
    defaults = {
        "branch_name": take_current_branch_name,
    }

    def run(self, edit, branch_name: str):
        view = self.view
        settings = view.settings()
        filters = get_filters(view)

        reflog_matcher = re.compile(rf"{re.escape(branch_name)}@{{(?P<revision>\d+)}}")
        filters_splitted = shlex.split(filters)
        matches = [(idx, match) for idx, part in enumerate(filters_splitted) if (match := reflog_matcher.search(part))]
        if matches:
            idx, last_ref = matches[-1]
            next_nr = int(last_ref.group(1)) - 1
            if next_nr > 0:
                previous_tip = f"{branch_name}@{{{next_nr}}}"
                commit_hash = self.git("rev-parse", "--short", previous_tip).strip()
                settings.set("git_savvy.log_graph_view.follow", commit_hash)
            else:
                previous_tip = ""

            new_filters = " ".join(
                filter_(previous_tip if idx == idx_ else part for idx_, part in enumerate(filters_splitted))
            )

        else:
            flash(self.view, f"There is no newer tip for `{branch_name}`.")
            return

        set_filters(view, new_filters)
        view.run_command("gs_log_graph_refresh")
