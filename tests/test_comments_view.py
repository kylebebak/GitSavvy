import os

from GitSavvy.agent_review import comments as store
from GitSavvy.core.commands.diff_highlighter import REGION_KEYS
from GitSavvy.core.commands.inline_diff import is_inline_diff_view
from GitSavvy.tests.test_comments import CommentsTestCase

LONG = [f"line {n}" for n in range(1, 41)]


class TestCommentsView(CommentsTestCase):
    def add(self, path, start, end=None, side="new", text=None, body="Why?"):
        lines = text or store.read_lines(os.path.join(self._temp_dir, path))
        message = store.make_message("user", "You", body)
        return store.add_thread(self.repo, path, side, lines, start, end or start, message)["id"]

    def open_comments(self):
        self.window.run_command("gs_comments_view")
        view = self.window.active_view()
        self.addCleanup(view.close)
        return view

    def content(self, view):
        return view.substr(view.find_by_selector("git-savvy.diff")[0]).splitlines()

    def header(self, view):
        return view.substr(view.line(view.text_point(2, 0))).strip()

    def line(self, view):
        return view.substr(view.line(view.sel()[0]))

    def test_shows_code_around_comments(self):
        self.write("\n".join(LONG) + "\n", "long.txt")
        self.git("add", ".")
        self.git("commit", "-m", "Add long.txt")
        changed = [*LONG[:19], "changed", *LONG[20:]]
        self.write("\n".join(changed) + "\n", "long.txt")
        self.write("x\ny\n", "untracked.txt")
        self.add("long.txt", 3)  # Not near a change
        self.add("long.txt", 18)
        self.add("long.txt", 25)  # Shares a hunk with the one above
        self.add("untracked.txt", 1)

        view = self.open_comments()
        content = self.content(view)
        self.assertEqual(
            [line for line in content if line[:2] in ("@@", "++", "--", "+c", "-l", "+x", "+y")],
            [
                "--- a/long.txt",
                "+++ b/long.txt",
                "@@ -1,8 +1,8 @@",
                "@@ -13,18 +13,18 @@",
                "-line 20",
                "+changed",
                "--- a/untracked.txt",
                "+++ b/untracked.txt",
                "@@ -0,0 +1,2 @@",
                "+x",
                "+y",
            ],
        )
        # Exactly one empty line between files, and before each hunk
        first_file = next(i for i, line in enumerate(content) if line.startswith("diff --git "))
        for index, line in enumerate(content):
            if index > first_file and line.startswith(("diff --git ", "@@")):
                self.assertEqual(content[index - 1], "", line)
                self.assertNotEqual(content[index - 2], "", line)
        self.assertEqual(self.header(view), "4 open, 0 waiting for you")
        self.assertEqual(self.line(view), " line 3")

        lines = []
        for _ in range(3):
            view.run_command("gs_comment_navigate")
            lines.append(self.line(view))
        self.assertEqual(lines, [" line 18", " line 25", "+x"])

    def test_opens_inline_diff_at_comment(self):
        self.write("".join(f"{line}\n" for line in ["new", *LONG]), "long.txt")
        self.add("long.txt", 30)
        self.open_comments()
        self.window.run_command("gs_inline_diff")
        view = self.window.active_view()
        self.addCleanup(view.close)
        self.assertTrue(is_inline_diff_view(view))
        self.assertEqual(self.line(view), "line 29")
        self.assertEqual(len(self.shown(view)), 1)

    def test_opens_from_status_view(self):
        self.add("f.txt", 1)
        self.window.run_command("gs_show_status")
        status_view = self.window.active_view()
        self.addCleanup(status_view.close)
        self.assertTrue(status_view.settings().get("git_savvy.status_view"))
        view = self.open_comments()
        self.assertEqual(self.header(view), "1 open, 0 waiting for you")

    def test_answer_and_resolve_in_place(self):
        first = self.add("f.txt", 1, body="1")
        second = self.add("f.txt", 8, body="2")
        view = self.open_comments()
        view.run_command("gs_comment_navigate")
        self.assertEqual(self.line(view), " g")
        store.reply(self.repo, second, store.make_message("agent", "claude", "Because"))
        yield lambda: self.header(view) == "2 open, 1 waiting for you"
        view.run_command("gs_comment")
        self.write_comment("Ok")
        self.assertEqual(self.header(view), "2 open, 0 waiting for you")
        view.run_command("gs_comment_resolve")
        self.assertEqual([t["id"] for t in self.threads()], [first])
        self.assertEqual(self.header(view), "1 open, 0 waiting for you, 1 resolved ([X] to reopen)")
        view.run_command("gs_comment_navigate")
        view.run_command("gs_comment_resolve")
        self.assertEqual(self.header(view), "No open comments, 2 resolved ([X] to reopen)")

    def test_removed_lines_and_files(self):
        self.add("f.txt", 3, side="old", text=store.split_lines("a\nb\nc\nd\ne\nf\ng\n"))
        self.write("1\n2\n3\n", "gone.txt")
        self.add("gone.txt", 2)
        os.unlink(os.path.join(self._temp_dir, "gone.txt"))
        view = self.open_comments()
        self.assertEqual(self.line(view), "-c")
        view.run_command("gs_comment_navigate")
        self.assertEqual(self.line(view), "-2")
        self.assertEqual([s[2] for s in self.shown(view)], [False, True])

    def test_comment_and_agent_commit(self):
        view = self.open()
        self.comment(view, 3)
        self.git("commit", "-am", "Commit")
        view = self.open_comments()
        self.assertEqual(self.line(view), " C")
        self.assertEqual(self.shown(view)[0][2], False)

    def test_restores_colors_after_a_restart(self):
        self.write("x = 1\n", "untracked.py")
        self.add("untracked.py", 1)
        view = self.open_comments()
        keys = view.settings().get(REGION_KEYS)
        self.assertTrue(keys)
        for key in keys:
            view.erase_regions(key)
        view.run_command("gs_comments_refresh")
        self.assertTrue(view.get_regions(keys[0]))
