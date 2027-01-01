from GitSavvy.core.git_command import mixin_base
from GitSavvy.core.utils import cache_in_store_as


class IgnoreMixin(mixin_base):
    @cache_in_store_as("skipped_files")
    def get_skipped_files(self) -> list[str]:
        """Return all files for which skip-worktree is set."""
        return [
            file_path
            for line in self.git("ls-files", "-v").splitlines()
            if line.startswith("S")
            if (file_path := line[2:])
        ]

    def set_skip_worktree(self, *file_paths: str) -> None:
        self.git("update-index", "--skip-worktree", *file_paths)

    def unset_skip_worktree(self, *file_paths: str) -> None:
        self.git("update-index", "--no-skip-worktree", *file_paths)
