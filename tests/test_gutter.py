import os
import subprocess

from unittesting import DeferrableTestCase

from GitSavvy.common.util.parse_diff import Hunk
from GitSavvy.core.commands.gutter import changed_rows
from GitSavvy.tests.parameterized import parameterized as p
from GitSavvy.tests.test_git.common import GitRepoTestCase

HEAD = "a\nb\nc\nd\ne\nf\ng\nh\n"


class TestChangedRows(DeferrableTestCase):
    @p.expand(
        [
            ("added", (2, 0, 3, 2), ("added", [2, 3])),
            ("changed", (2, 1, 2, 2), ("changed", [1, 2])),
            ("removed", (3, 2, 2, 0), ("removed", [2])),
            ("removed at the start", (1, 2, 0, 0), ("removed", [0])),
            ("removed at the end", (12, 2, 11, 0), ("removed", [10])),
        ]
    )
    def test_rows(self, _, positions, expected):
        type_, rows = changed_rows(Hunk([], [], *positions), last_row=10)
        self.assertEqual((type_, list(rows)), expected)


class TestGutter(GitRepoTestCase):
    def git(self, *args):
        subprocess.check_call(["git", *args], cwd=self._temp_dir)

    def open(self, name, content):
        with open(os.path.join(self._temp_dir, name), "w", newline="") as f:
            f.write(content)
        view = self.window.open_file(os.path.join(self._temp_dir, name))
        self.addCleanup(self.close, view)
        yield lambda: not view.is_loading()
        return view

    def close(self, view):
        view.set_scratch(True)
        view.close()

    def edit(self, view, content):
        view.run_command("select_all")
        view.run_command("insert", {"characters": content})

    def marks(self, view):
        return {
            type_: [view.rowcol(r.a)[0] for r in view.get_regions(f"git-savvy-gutter-{type_}")]
            for type_ in ("added", "removed", "changed")
        }

    def setUp(self):
        yield from self.commit_and_open("f.txt", HEAD)

    def commit_and_open(self, name, content):
        with open(os.path.join(self._temp_dir, name), "w", newline="") as f:
            f.write(content)
        self.git("add", ".")
        self.git("commit", "-m", "Commit", "--allow-empty")
        self.view = yield from self.open(name, content)

    def test_marks_unsaved_changes_and_navigates(self):
        view = self.view
        self.edit(view, "new\na\nB\nc\nd\ng\nh\n")
        expected = {"added": [0], "removed": [5], "changed": [2]}
        yield lambda: self.marks(view) == expected

        rows = []
        for forward in (True, True, True, False):
            view.run_command("gs_navigate_change", {"forward": forward})
            rows.append(view.rowcol(view.sel()[0].b)[0])
        # The cursor starts at the end, so the first jump wraps around
        self.assertEqual(rows, [0, 2, 5, 2])

        self.edit(view, HEAD)
        yield lambda: not any(self.marks(view).values())

    def test_refreshes_after_a_commit(self):
        view = self.view
        self.edit(view, HEAD + "i\n")
        yield lambda: self.marks(view)["added"] == [8]
        view.run_command("save")
        yield lambda: not view.is_dirty()
        self.git("commit", "-am", "Add i")
        view.run_command("gs_refresh_gutter")
        yield lambda: self.marks(view)["added"] == []

    def test_ignores_line_endings_and_bom(self):
        yield from self.commit_and_open("crlf.txt", "\ufeffa\r\nb\r\n")
        view = self.view
        view.run_command("move_to", {"to": "eof"})
        view.run_command("insert", {"characters": "c\n"})
        yield lambda: self.marks(view) == {"added": [2], "removed": [], "changed": []}

    def test_no_marks_on_untracked_files(self):
        view = yield from self.open("untracked.txt", "a\n")
        self.edit(view, "a\nb\n")
        yield 800
        self.assertFalse(any(self.marks(view).values()))
