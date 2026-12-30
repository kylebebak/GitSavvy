from GitSavvy.core.base_commands import GsWindowCommand

from ...common import util
from ..ui__quick_panel import show_quick_panel
from ..ui_mixins.quick_panel import show_branch_panel
from .log import LogMixin
from .reflog import RefLogMixin

__all__ = (
    "gs_reset",
    "gs_reset_branch",
    "gs_reset_reflog",
)


GIT_RESET_MODES = [
    # See analysis at
    # http://stackoverflow.com/questions/34149356/what-exactly-is-the-difference-between-all-the-git-reset-modes/34155307#34155307
    ["--soft", "stage   differences (safe)"],
    ["--mixed", "unstage differences (safe)"],
    ["--hard", "discard uncommitted changes, overwrite working dir (unsafe)"],
    ["--keep", "keep    uncommitted changes, update working dir    (safe)"],
    ["--merge", "discard staged, keep unstaged, update working (abort if unsafe)"],
]
MODES = [mode for mode, _ in GIT_RESET_MODES]


class ResetMixin(GsWindowCommand):
    def do_action(self, commit_hash, **kwargs):
        if not commit_hash:
            return
        self._selected_hash = commit_hash

        last_reset_mode_used = self.current_state().get("last_reset_mode_used") or "--mixed"

        def on_done(index):
            self.on_reset(MODES[index])

        show_quick_panel(self.window, GIT_RESET_MODES, on_done, selected_index=MODES.index(last_reset_mode_used))

    def on_reset(self, reset_mode):
        def do_reset():
            self.update_store({"last_reset_mode_used": reset_mode})
            self.git("reset", reset_mode, self._selected_hash)
            util.view.refresh_gitsavvy_interfaces(self.window, refresh_sidebar=True)

        if reset_mode == "--hard":
            util.actions.destructive("perform a hard reset")(do_reset)()
        else:
            do_reset()


class gs_reset(ResetMixin, LogMixin):
    pass


class gs_reset_branch(ResetMixin):
    def run(self, **kwargs):
        show_branch_panel(self.on_branch_selection)

    def on_branch_selection(self, branch):
        self.do_action(branch)


class gs_reset_reflog(ResetMixin, RefLogMixin):
    pass
