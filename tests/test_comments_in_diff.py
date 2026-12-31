import os

import sublime
from unittesting import AWAIT_WORKER

from GitSavvy.core.commands import comments
from GitSavvy.tests.test_comments import CommentsTestCase

LONG = [f"line {n}" for n in range(1, 41)]


class TestCommentsInDiff(CommentsTestCase):
    def setUp(self):
        super().setUp()
        self.write(self.lines(LONG), "long.txt")
        self.git("add", "long.txt")
        self.git("commit", "-m", "Add long.txt", "--allow-empty")
        self.write(self.lines(self.long_with("line 20", "changed")), "long.txt")

    def lines(self, lines):
        return "".join(f"{line}\n" for line in lines)

    def long_with(self, line, text):
        return [text if line_ == line else line_ for line_ in LONG]

    def open_diff(self, **kwargs):
        self.window.run_command("gs_diff", {"repo_path": self._temp_dir, **kwargs})
        view = self.window.active_view()
        self.addCleanup(view.close)
        return view

    def open_file_diff(self, name="f.txt", **kwargs):
        return self.open_diff(file_path=os.path.join(self._temp_dir, name), **kwargs)

    def row(self, view, text):
        region = view.find(f"^{text}$", 0)
        self.assertGreaterEqual(region.a, 0, f"{text!r} is not in the view")
        return view.rowcol(region.a)[0]

    def text_of_row(self, view, row):
        return view.substr(view.line(view.text_point(row, 0)))

    def shown_lines(self, view):
        return sorted(
            (self.text_of_row(view, s.first), self.text_of_row(view, s.last), s.outdated)
            for s in comments.states[view.id()].shown
        )

    def notice(self, view):
        state = comments.states[view.id()]
        return [p.content for p in state.phantoms.phantoms if "outside these changes" in p.content]

    def add(self, path, start, end=None, side="new"):
        lines = comments.store.read_lines(os.path.join(self._temp_dir, path))
        message = comments.store.make_message("user", "You", "Why?")
        comments.store.add_thread(self.repo, path, side, lines, start, end or start, message)

    def test_comment_on_added_and_removed_lines(self):
        view = self.open_file_diff()
        self.comment(view, self.row(view, r"\+C"), self.row(view, r"\+C2"))
        self.comment(view, self.row(view, "-c"), text="Removed")
        self.assertEqual(self.shown_lines(view), [("+C", "+C2", False), ("-c", "-c", False)])
        self.assertEqual(
            sorted((t["side"], t["start"], t["end"], t["text"]) for t in self.threads()),
            [("new", 3, 4, ["C", "C2"]), ("old", 3, 3, ["c"])],
        )

        # The inline diff shows them too
        inline = self.open()
        self.assertEqual([s[:2] for s in self.shown(inline)], [(2, 2), (3, 4)])

    def test_several_files_and_threads_outside_the_hunks(self):
        self.add("long.txt", 21)  # Next to the change
        self.add("long.txt", 2)  # Far from it
        self.add("f.txt", 2)
        view = self.open_diff()
        yield lambda: view.find("changed", 0).a >= 0
        self.assertEqual(self.shown_lines(view), [(" b", " b", False), (" line 21", " line 21", False)])
        self.assertEqual(len(self.notice(view)), 1)
        self.assertIn("1 comment outside", self.notice(view)[0])

        # Comments of other files don't count in the diff of one file
        file_diff = self.open_file_diff("f.txt")
        self.assertEqual(self.shown_lines(file_diff), [(" b", " b", False)])
        self.assertEqual(self.notice(file_diff), [])

        # With more context lines, line 8 is in the hunk of `f.txt`
        self.add("f.txt", 8)
        view.run_command("gs_comments_refresh")
        self.assertIn("2 comments outside", self.notice(view)[0])
        self.window.focus_view(view)
        view.run_command("gs_diff_zoom", {"amount": 3})
        yield lambda: (" g", " g", False) in self.shown_lines(view)
        yield AWAIT_WORKER

    def test_staging_a_hunk_with_a_card(self):
        view = self.open_file_diff()
        self.comment(view, self.row(view, r"\+C"))
        self.select(view, self.row(view, r"\+C"))
        view.run_command("gs_diff_stage_or_reset_hunk")
        yield lambda: "STAGE" in view.name()  # The view switches to the staged changes, as nothing is left
        yield lambda: self.shown_lines(view) == [("+C", "+C", False)]

        view.run_command("gs_diff_toggle_cached_mode")
        yield lambda: "STAGE" not in view.name()
        yield lambda: comments.states[view.id()].shown == []
        self.assertIn("1 comment outside", self.notice(view)[0])
        yield AWAIT_WORKER

    def test_only_shows_found_text_in_staged_diffs(self):
        view = self.open_file_diff()
        self.comment(view, self.row(view, r"\+C"))
        self.git("add", ".")
        self.write(self.lines(["a", "b", "D", "C2", "d", "e", "f", "g"]))
        self.assertEqual(self.open_file_diff(in_cached_mode=True), view)
        self.assertEqual(self.shown_lines(view), [("+C", "+C", False)])

        # The unstaged changes show the thread as outdated
        view.run_command("gs_diff_toggle_cached_mode")
        self.assertEqual(self.shown_lines(view), [("+D", "+D", True)])

        # In the staged changes only where its text is found
        self.git("add", ".")
        self.write(self.lines(["a", "b", "C", "C2", "d", "e", "f", "g"]))
        self.assertIn("1 comment outside", self.notice(self.open_file_diff(in_cached_mode=True))[0])
        view.run_command("gs_diff_toggle_cached_mode")
        self.assertEqual(self.shown_lines(view), [("+C", "+C", False)])

    def test_comparisons(self):
        first = self.git("rev-parse", "HEAD").strip()  # Has `long.txt` without the change
        self.add("long.txt", 20)
        view = self.open_file_diff("long.txt", base_commit=first, disable_stage=True)
        self.assertEqual(self.shown_lines(view), [("+changed", "+changed", False)])

        self.git("commit", "-am", "Change long.txt")
        between_commits = self.open_file_diff("long.txt", base_commit=first, target_commit="HEAD", disable_stage=True)
        self.assertEqual(self.shown_lines(between_commits), [("+changed", "+changed", False)])
        self.comment(between_commits, self.row(between_commits, "-line 20"), text="Removed")
        self.assertEqual(
            self.shown_lines(between_commits), [("+changed", "+changed", False), ("-line 20", "-line 20", False)]
        )
        self.assertEqual(self.seen_in(), [None, self.short_hash("HEAD")])

    def test_comparison_with_the_merge_base(self):
        self.git("commit", "-am", "Change")
        self.git("branch", "-f", "feature")
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.write(self.lines(["new", *LONG[:19], *LONG[20:]]), "long.txt")  # Has no "line 20"
        self.git("commit", "-am", "Change on master")
        view = self.open_file_diff("long.txt", base_commit="master...feature", disable_stage=True)
        self.comment(view, self.row(view, "-line 20"), text="Removed")
        self.comment(view, self.row(view, r"\+changed"))
        self.assertEqual(self.shown_lines(view), [("+changed", "+changed", False), ("-line 20", "-line 20", False)])
        self.assertEqual(self.seen_in(), [self.short_hash("feature")] * 2)

    def seen_in(self):
        return [t["seen_in"] for t in self.threads()]

    def short_hash(self, name):
        return self.git("rev-parse", "--short", name).strip()

    def open_commit(self, commit="HEAD", **kwargs):
        self.window.run_command("gs_show_commit", {"commit_hash": commit, **kwargs})
        view = self.window.active_view()
        self.addCleanup(view.close)
        return view

    def test_commit(self):
        self.add("f.txt", 3)  # Before committing it
        self.add("long.txt", 2)
        self.git("commit", "-am", "Change both")
        view = self.open_commit()
        self.assertEqual(self.shown_lines(view), [("+C", "+C", False)])
        self.assertEqual(self.notice(view), [])

        self.comment(view, self.row(view, "-line 20"), text="Removed")
        self.assertEqual(self.shown_lines(view), [("+C", "+C", False), ("-line 20", "-line 20", False)])
        self.assertEqual(self.seen_in(), [None, None, self.short_hash("HEAD")])

        # The commit message has no lines to comment on
        self.select(view, 0)
        view.run_command("gs_comment")
        self.assertNotEqual(self.window.active_panel(), f"output.{comments.EDITOR_PANEL}")

        # The parent doesn't have the lines
        view.run_command("gs_show_commit_open_previous_commit")
        self.assertEqual(comments.states[view.id()].shown, [])
        view.run_command("gs_show_commit_open_next_commit")
        self.assertEqual(len(self.shown_lines(view)), 2)
        yield AWAIT_WORKER

    def test_drafts_belong_to_a_commit(self):
        for text in ("one", "two"):
            self.write(self.lines([text]), "draft.txt")
            self.git("add", "draft.txt")
            self.git("commit", "-m", text)
        view = self.open_commit()
        self.select(view, self.row(view, r"\+two"))
        view.run_command("gs_comment")
        self.write_comment("About two", save=False)
        self.window.run_command("hide_panel")
        view.run_command("gs_show_commit_open_previous_commit")
        self.select(view, self.row(view, r"\+one"))
        view.run_command("gs_comment")
        self.assertEqual(self.write_comment("", save=False), "")
        self.window.run_command("hide_panel")
        yield AWAIT_WORKER

    def test_first_and_renaming_commit(self):
        self.git("checkout", "-q", "--orphan", "other")
        self.git("commit", "-qam", "First")
        self.repo = comments.store.describe_repo(self._temp_dir)
        view = self.open_commit()
        self.comment(view, self.row(view, r"\+C"))
        self.assertEqual(self.shown_lines(view), [("+C", "+C", False)])

        self.git("mv", "long.txt", "renamed.txt")
        self.write(self.lines(self.long_with("line 30", "changed too")), "renamed.txt")
        self.git("commit", "-qam", "Rename")
        view = self.open_commit()
        self.comment(view, self.row(view, "-line 30"))
        self.assertEqual(self.shown_lines(view), [("-line 30", "-line 30", False)])
        self.git("checkout", "-qf", "master")
        yield AWAIT_WORKER

    def test_commit_panel_has_no_comments(self):
        self.git("commit", "-am", "Change")
        self.add("f.txt", 3)
        self.window.run_command("gs_show_commit_info", {"commit_hash": "HEAD"})
        panel = self.window.find_output_panel("show_commit_info")
        self.addCleanup(self.window.destroy_output_panel, "show_commit_info")
        yield lambda: panel.find(r"^\+C$", 0)
        panel.run_command("gs_show_commit_refresh")
        self.assertNotIn(panel.id(), comments.states)
        self.assertFalse(comments.gs_comment(panel).is_enabled())
        yield AWAIT_WORKER

    def test_does_not_comment_on_a_file_that_changed_meanwhile(self):
        view = self.open_file_diff()
        self.write(self.lines(["new", "a", "b", "C", "C2", "d", "e", "f", "g"]))
        self.select(view, self.row(view, r"\+C"))
        view.run_command("gs_comment")
        self.assertNotEqual(self.window.active_panel(), f"output.{comments.EDITOR_PANEL}")
        yield lambda: view.find("+new", 0, sublime.FindFlags.LITERAL).a >= 0

        self.comment(view, self.row(view, r"\+C"))
        self.assertEqual([(t["start"], t["text"]) for t in self.threads()], [(4, ["C"])])
        yield AWAIT_WORKER

    def test_deleted_file(self):
        os.remove(os.path.join(self._temp_dir, "f.txt"))
        view = self.open_file_diff()
        self.comment(view, self.row(view, "-c"))
        self.assertEqual([(t["path"], t["side"], t["start"]) for t in self.threads()], [("f.txt", "old", 3)])
        self.assertEqual(self.shown_lines(view), [("-c", "-c", False)])

    def test_needs_lines_of_one_file(self):
        view = self.open_diff()
        yield lambda: view.find("changed", 0).a >= 0
        view.sel().clear()
        start, end = (view.text_point(self.row(view, text), 0) for text in (r"\+C", r"\+changed"))
        view.sel().add(sublime.Region(start, end))
        view.run_command("gs_comment")
        self.assertNotEqual(self.window.active_panel(), f"output.{comments.EDITOR_PANEL}")
        self.assertEqual(self.threads(), [])
        yield AWAIT_WORKER
