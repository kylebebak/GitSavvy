import json
import os
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from GitSavvy.agent_review import comments
from GitSavvy.tests.parameterized import parameterized as p

CODE = """\
import os

def first():
    if a:
        return 1
    }

def second():
    value = compute()
    if value:
        return 2
    }

def third():
    return 3
"""
LINES = comments.split_lines(CODE)


def comment_on(start, end):
    return {
        "start": start,
        "end": end,
        "text": LINES[start - 1 : end],
        "before": LINES[max(0, start - 4) : start - 1],
        "after": LINES[end : end + 3],
    }


def edited(*edits):
    text = CODE
    for old, new in edits:
        assert old in text
        text = text.replace(old, new)
    return text


class TestLocate(unittest.TestCase):
    @p.expand(
        [
            ("unchanged", (9, 9), CODE, (9, 9, False)),
            ("moved down", (9, 10), "# new\n# new\n" + CODE, (11, 12, False)),
            ("moved up", (9, 9), edited(("import os\n\n", "")), (7, 7, False)),
            ("a repeated line, moved", (12, 12), "# new\n" * 6 + CODE, (18, 18, False)),
            ("a repeated line, deleted", (12, 12), edited(("return 2\n    }\n", "return 2\n")), (11, 11, True)),
            ("edited", (9, 9), edited(("value = compute()", "value = load()")), (9, 9, True)),
            ("edited and moved", (9, 9), "# new\n" + edited(("value = compute()", "value = load()")), (10, 10, True)),
            ("replaced by more lines", (9, 9), edited(("value = compute()", "x = 1\n    value = x")), (9, 10, True)),
            ("deleted", (9, 9), edited(("    value = compute()\n", "")), (8, 8, True)),
            ("deleted first line", (1, 1), edited(("import os\n", "")), (1, 1, True)),
            ("deleted function", (14, 15), edited(("def third():\n    return 3\n", "")), (13, 13, True)),
            ("all around it changed", (9, 9), "a\nb\n    value = compute()\nc\n", (3, 3, False)),
            ("everything changed", (9, 9), "a\nb\nc\n", (3, 3, True)),
            ("empty file", (9, 9), "", (1, 1, True)),
        ]
    )
    def test_locate(self, _, commented, text, expected):
        self.assertEqual(comments.locate(comment_on(*commented), comments.split_lines(text)), expected)


class TestStore(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = os.path.join(os.path.realpath(temp_dir.name), "repo")
        env = patch.dict(os.environ, {"GITSAVVY_COMMENTS_DIR": os.path.join(temp_dir.name, "comments")})
        env.start()
        self.addCleanup(env.stop)
        os.mkdir(self.root)
        self.git("init", "-b", "master")
        self.write("f.py", CODE)
        self.commit("one")
        self.repo = comments.describe_repo(self.root)

    def git(self, *args, **kwargs):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=True, **kwargs)

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-m", message)

    def write(self, name, content):
        with open(os.path.join(self.root, name), "w") as f:
            f.write(content)

    def cli(self, *args, stdin="", cwd=None, ok=True):
        result = subprocess.run(
            ["python3", comments.__file__, *args],
            cwd=cwd or self.root,
            input=stdin,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout if ok else result.stderr

    def add(self, body="why?", start=9, end=9):
        message = comments.make_message("user", "You", body)
        return comments.add_thread(self.repo, "f.py", "new", LINES, start, end, message)["id"]

    def open_ids(self, folder=None):
        return [t["id"] for t in comments.open_threads(comments.describe_repo(folder or self.root))]

    def test_conversation(self):
        id = self.add("why *compute*?\n\n- é")
        self.write("f.py", "# new\n" + CODE)
        output = self.cli("list")
        self.assertIn("1 open on branch master waiting for you, 0 for the user", output)
        self.assertIn(f"## {id} f.py:10\nCommented lines:\n        value = compute()\n", output)
        self.assertIn("why *compute*?\n\n- é", output)

        self.cli("reply", id, "--name", "claude", stdin="Because.\n")
        self.assertIn("0 open on branch master waiting for you, 1 for the user", self.cli("list"))
        self.assertIn("claude, ", self.cli("list", "--all"))
        with self.assertRaises(comments.CommentsError):
            comments.edit_last_message(self.repo, id, "too late")

        comments.reply(self.repo, id, comments.make_message("user", "You", "ok"))
        comments.edit_last_message(self.repo, id, "ok!")
        self.assertIn("ok!", self.cli("list"))

        comments.resolve(self.repo, id)
        self.assertNotIn(id, self.cli("list", "--all"))
        self.assertIn("No open thread", self.cli("reply", id, stdin="x", ok=False))

    def test_tells_which_commit_the_user_looked_at(self):
        message = comments.make_message("user", "You", "Why?")
        self.add("On the working tree")
        self.assertNotIn("in commit", self.cli("list"))
        comments.add_thread(self.repo, "f.py", "new", LINES, 1, 1, message, seen_in="abc1234")
        self.assertIn("(the user commented on this in commit abc1234)", self.cli("list"))

    def test_agent_adds_thread(self):
        os.mkdir(os.path.join(self.root, "sub"))
        self.cli("add", "../f.py", "9-10", stdin="Look", cwd=os.path.join(self.root, "sub"))
        (thread,) = comments.open_threads(self.repo)
        self.assertEqual((thread["path"], thread["text"]), ("f.py", LINES[8:10]))
        self.assertFalse(comments.waits_for_agent(thread))

        for args, stdin in ((("f.py", "9"), " "), (("f.py", "99"), "x"), (("f.py", "a"), "x"), (("../g", "1"), "x")):
            self.assertTrue(self.cli("add", *args, stdin=stdin, ok=False).startswith("error: "))
        self.assertEqual(len(self.open_ids()), 1)

    def test_scoped_to_branch_not_commit(self):
        id = self.add()
        self.write("f.py", "# new\n" + CODE)
        self.commit("two")
        self.assertEqual(self.open_ids(), [id])

        self.git("checkout", "-b", "other")
        self.assertEqual(self.open_ids(), [])
        worktree = self.root + "-worktree"
        self.git("worktree", "add", worktree, "master")
        self.assertEqual(self.open_ids(worktree), [id])

    def test_uses_branch_during_rebase(self):
        id = self.add()
        self.write("f.py", "# two\n")
        self.commit("two")
        self.git("rebase", "-i", "HEAD~1", env={**os.environ, "GIT_SEQUENCE_EDITOR": "sed -i.bak s/^pick/edit/"})
        self.assertEqual(self.git("branch", "--show-current").stdout, b"")
        self.assertEqual(self.open_ids(), [id])

    def test_describes_unusual_heads(self):
        self.git("tag", "master")
        self.assertEqual(comments.describe_repo(self.root), self.repo._replace(branch="heads/master"))
        self.git("checkout", "--detach")
        self.assertEqual(comments.describe_repo(self.root), self.repo._replace(branch=comments.DETACHED))
        self.git("checkout", "--orphan", "no-commits")
        self.assertEqual(comments.describe_repo(self.root), self.repo._replace(branch="no-commits", commit=None))
        with self.assertRaises(comments.CommentsError):
            comments.describe_repo(os.path.dirname(self.root))

    def test_concurrent_writers(self):
        with ThreadPoolExecutor(8) as pool:
            ids = set(pool.map(lambda n: self.add(str(n)), range(30)))
        self.assertEqual(set(self.open_ids()), ids)

    def test_drops_old_resolved_threads(self):
        old, recent, open_ = self.add(), self.add(), self.add()
        with patch.object(comments, "now", lambda: "2020-01-01T00:00:00Z"):
            with patch.object(comments, "KEEP_RESOLVED", time.time()):
                comments.resolve(self.repo, old)
        comments.resolve(self.repo, recent)
        self.assertEqual([t["id"] for t in comments.load(self.repo)], [recent, open_])

    def test_never_overwrites_unreadable_file(self):
        self.add()
        path = comments.store_path(self.repo.common_dir)
        for content in ("{broken", json.dumps({"version": 99})):
            with open(path, "w") as f:
                f.write(content)
            self.assertIn("Can't read", self.cli("list", ok=False))
            with self.assertRaises(comments.CommentsError):
                self.add()
            with open(path) as f:
                self.assertEqual(f.read(), content)
