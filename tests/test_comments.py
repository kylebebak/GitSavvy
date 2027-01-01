import os
import subprocess
import tempfile
from unittest.mock import patch

from GitSavvy.agent_review import comments as store
from GitSavvy.core.commands import comments
from GitSavvy.tests.test_git.common import GitRepoTestCase

HEAD = "a\nb\nc\nd\ne\nf\ng\n"
WORKING_DIR = "a\nb\nC\nC2\nd\ne\nf\ng\n"  # The view also shows the removed "c", in row 2


class CommentsTestCase(GitRepoTestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def write(self, content, name="f.txt"):
        with open(os.path.join(self._temp_dir, name), "w", newline="\n") as f:
            f.write(content)

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        env = patch.dict(os.environ, {"GITSAVVY_COMMENTS_DIR": temp_dir.name})
        env.start()
        self.addCleanup(env.stop)
        comments.drafts.clear()
        self.write(HEAD)
        self.git("add", ".")
        self.git("commit", "-m", "Commit", "--allow-empty")
        self.write(WORKING_DIR)
        self.repo = store.describe_repo(self._temp_dir)

    def open(self, **kwargs):
        self.window.run_command(
            "gs_inline_diff_open",
            {
                "repo_path": self._temp_dir,
                "file_path": os.path.join(self._temp_dir, "f.txt"),
                "syntax": "Packages/Text/Plain text.tmLanguage",
                "match_position": (0, 0, None),
                **kwargs,
            },
        )
        view = self.window.active_view()
        self.addCleanup(view.close)
        return view

    def select(self, view, first, last=None):
        view.sel().clear()
        end = view.text_point(first if last is None else last + 1, 0)
        view.sel().add_all([comments.sublime.Region(view.text_point(first, 0), end)])

    def write_comment(self, text, save=True):
        panel = self.window.find_output_panel(comments.EDITOR_PANEL)
        panel.run_command("append", {"characters": text})
        if save:
            panel.run_command("gs_comment_editor_save")
        return panel.substr(comments.sublime.Region(0, panel.size()))

    def comment(self, view, first, last=None, text="Why?"):
        self.select(view, first, last)
        view.run_command("gs_comment")
        self.write_comment(text)

    def shown(self, view):
        return sorted(
            (s.first, s.last, s.outdated, [m["body"] for m in s.thread["messages"]])
            for s in comments.states[view.id()].shown
        )

    def threads(self):
        return store.open_threads(self.repo)


class TestComments(CommentsTestCase):
    def test_comment_on_lines(self):
        view = self.open()
        self.comment(view, 3, 5)
        self.comment(view, 2, text="Removed")
        self.assertEqual(self.shown(view), [(2, 2, False, ["Removed"]), (3, 5, False, ["Why?"])])
        self.assertEqual(
            [
                (t["path"], t["side"], t["start"], t["end"], t["text"])
                for t in sorted(self.threads(), key=lambda t: t["side"])
            ],
            [("f.txt", "new", 3, 5, ["C", "C2", "d"]), ("f.txt", "old", 3, 3, ["c"])],
        )

    def test_conversation(self):
        view = self.open()
        self.comment(view, 3)
        self.select(view, 3)
        view.run_command("gs_comment_edit")
        self.write_comment(" really")
        self.assertEqual(self.shown(view), [(3, 3, False, ["Why? really"])])

        store.reply(self.repo, self.threads()[0]["id"], store.make_message("agent", "claude", "Because"))
        # Found by polling
        yield lambda: self.shown(view) == [(3, 3, False, ["Why? really", "Because"])]

        view.run_command("gs_comment_edit")  # Refused, already answered
        view.run_command("gs_comment")
        self.write_comment("Ok")
        self.assertEqual(self.shown(view), [(3, 3, False, ["Why? really", "Because", "Ok"])])

        view.run_command("gs_comment_resolve")
        self.assertEqual(self.shown(view), [])
        view.run_command("gs_comment_reopen")
        self.assertEqual(len(self.shown(view)), 1)

    def test_choose_which_thread_to_reopen(self):
        view = self.open()
        self.comment(view, 3, text="First")
        self.comment(view, 6, text="Second")
        for row in (3, 6):
            self.select(view, row)
            view.run_command("gs_comment_resolve")
        self.assertEqual(self.shown(view), [])

        with patch.object(comments, "show_quick_panel") as show_quick_panel:
            view.run_command("gs_comment_reopen")
        _, items, on_done = show_quick_panel.call_args.args
        on_done([item.trigger for item in items].index("First"))
        self.assertEqual([s[3] for s in self.shown(view)], [["First"]])

        view.run_command("gs_comment_reopen")  # Only one is left
        self.assertEqual([s[3] for s in self.shown(view)], [["First"], ["Second"]])

    def test_agent_changes_code_and_replies(self):
        view = self.open()
        self.comment(view, 6)
        self.write("new\n" + WORKING_DIR.replace("e", "E"))
        store.reply(self.repo, self.threads()[0]["id"], store.make_message("agent", "claude", "Changed"))
        yield lambda: self.shown(view)[0][3] == ["Why?", "Changed"]
        self.assertTrue(view.substr(view.line(0)) == "new")
        row, _, outdated, _ = self.shown(view)[0]
        self.assertEqual((view.substr(view.line(view.text_point(row, 0))), outdated), ("E", True))

    def test_comments_survive_commits_and_show_where_the_text_is(self):
        view = self.open()
        self.comment(view, 3)  # "C"
        self.comment(view, 7)  # "f"
        self.git("commit", "-am", "Commit")
        view.run_command("gs_inline_diff_refresh")
        self.assertEqual([s[:3] for s in self.shown(view)], [(2, 2, False), (6, 6, False)])

        old = self.open(target_commit=self.git("rev-parse", "HEAD~1").strip())
        self.assertEqual([s[:3] for s in self.shown(old)], [(5, 5, False)])

    def test_keeps_draft(self):
        view = self.open()
        self.select(view, 3)
        view.run_command("gs_comment")
        self.write_comment("Half", save=False)
        self.window.run_command("hide_panel")
        self.select(view, 7)
        view.run_command("gs_comment")
        self.assertEqual(self.write_comment("", save=False), "")
        self.select(view, 3)
        view.run_command("gs_comment")
        self.write_comment(" done")
        self.assertEqual(self.shown(view), [(3, 3, False, ["Half done"])])

    def test_navigation(self):
        view = self.open()
        self.comment(view, 3)
        self.comment(view, 6)
        rows = []
        self.select(view, 0)
        for forward in (True, True, False):
            view.run_command("gs_comment_navigate", {"forward": forward})
            rows.append(view.rowcol(view.sel()[0].b)[0])
        self.assertEqual(rows, [3, 6, 3])

    def test_removes_cards_left_by_a_plugin_reload(self):
        view = self.open()
        self.comment(view, 3)
        old = comments.states.pop(view.id())
        view.run_command("gs_comments_refresh")
        self.assertEqual(view.query_phantoms([p.id for p in old.phantoms.phantoms])[0].empty(), True)

    def test_render_escapes(self):
        self.assertEqual(
            comments.render_body("a < b\n  `x`  &"), "a &lt; b<br>&nbsp;&nbsp;<code>x</code>&nbsp;&nbsp;&amp;"
        )
