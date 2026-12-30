import os
import subprocess
import tempfile

from unittesting import DeferrableTestCase

from GitSavvy.core.git_mixins.history import EMPTY_TREE, HistoryMixin
from GitSavvy.tests.mockito import verify, when
from GitSavvy.tests.parameterized import parameterized as p

examples = [
    ("from commit to working dir", "abc", None, ["abc", None]),
    ("from commit to commit", "abc", "def", ["abc", "def"]),
    ("from commit to commit", "abc", "HEAD", ["abc", "HEAD"]),
    ("from working dir to commit", None, "def", ["-R", "def"]),
    ("from working dir to HEAD", None, "HEAD", ["-R", "HEAD"]),
]


class FakeSettings(HistoryMixin):
    savvy_settings = {}


class TestDescribeGraphLine(DeferrableTestCase):
    @p.expand(examples)
    def test_no_context_diff_logic(self, _, base, target, cmd):
        test = HistoryMixin()
        when(test, strict=False).git("diff", ...).thenReturn("irrelevant")
        test.no_context_diff(base, target)
        common = ["diff", "--no-color", "-U0"]
        verify(test).git(*(common + cmd))

    def test_no_context_diff_add_file_if_given(self):
        test = FakeSettings()
        when(test, strict=False).git("diff", ...).thenReturn("irrelevant")
        when(test, strict=False).git("log", ...).thenReturn("")  # no renames
        test.no_context_diff("a", "b", "foofile.py")
        common = ["diff", "--no-color", "-U0"]
        cmd = ["a", "b", "--", "foofile.py"]
        verify(test).git(*(common + cmd))


class RealGit(HistoryMixin):
    """Run the mixin against an actual repository."""

    repo_path = ""

    def __init__(self, repo_path):
        self.repo_path = repo_path

    def git(self, *args, **kwargs):
        return subprocess.check_output(["git"] + [arg for arg in args if arg], cwd=self.repo_path).decode()

    def git_streaming(self, *args, **kwargs):
        return iter(self.git(*args).splitlines(keepends=True))

    def get_rel_path(self, path):
        return os.path.relpath(path, self.repo_path) if os.path.isabs(path) else path

    def get_short_hash(self, commit_hash):
        return self.git("rev-parse", "--short", commit_hash).strip()


class TestFollowRenames(DeferrableTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = os.path.realpath(tmp.name)
        self.test = RealGit(self.repo)
        self.path = os.path.join(self.repo, "new", "file.txt")
        self.test.git("init", "-q")

        lines = [f"line {n}" for n in range(20)]
        self.contents = []
        self.commits = []
        self.commit("old.txt", lines)
        lines = ["top"] + lines
        self.commit("old.txt", lines)
        lines = lines + ["bottom"]
        os.mkdir(os.path.join(self.repo, "new"))
        self.test.git("mv", "old.txt", "new/file.txt")
        self.commit("new/file.txt", lines)
        lines = ["very top"] + lines
        self.commit("new/file.txt", lines)

    def commit(self, name, lines):
        content = "\n".join(lines) + "\n"
        with open(os.path.join(self.repo, name), "w", newline="\n") as f:
            f.write(content)
        self.test.git("add", "-A")
        self.test.git(
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            name,
        )
        self.commits.append(self.test.get_short_hash("HEAD"))
        self.contents.append(content)

    def test_previous_commit_crosses_rename_and_stops_at_initial_revision(self):
        actual = []
        commit = self.commits[-1]
        while commit:
            actual.append(commit)
            commit = self.test.previous_commit_of_file(commit, self.path)
        self.assertEqual(actual, self.commits[::-1])

    def test_read_content_at_each_commit(self):
        for commit, content in zip(self.commits, self.contents):
            name = self.test.file_path_at(self.path, commit)
            self.assertEqual(self.test.get_file_content_at_commit(name, commit), content)

    @p.expand(
        [
            ("before the rename", 0, "+top"),
            ("across the rename", 1, "+bottom"),
            ("after the rename", 2, "+very top"),
        ]
    )
    def test_diff_has_only_the_actual_change(self, _, idx, expected):
        diff = self.test.no_context_diff(self.commits[idx], self.commits[idx + 1], self.path)
        self.assertEqual(self.changes(diff), [expected])

    def test_initial_revision_is_all_new(self):
        initial = self.commits[0]
        diff = self.test.git("diff", "-U0", EMPTY_TREE, initial, "--", self.test.file_path_at(self.path, initial))
        self.assertEqual(self.changes(diff), ["+" + line for line in self.contents[0].splitlines()])

    def test_map_lines_across_rename(self):
        first, last = self.commits[0], self.commits[-1]
        self.assertEqual(self.test.find_matching_lineno(first, last, 10, self.path), 12)
        self.assertEqual(self.test.find_matching_lineno(last, first, 12, self.path), 10)
        self.assertEqual(self.test.find_matching_lineno(first, None, 10, self.path), 12)
        self.assertEqual(self.test.find_matching_lineno(None, first, 12, self.path), 10)

    def changes(self, diff):
        return [
            line for line in diff.splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
        ]
