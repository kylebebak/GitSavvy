import os
import re
import subprocess

import sublime
from unittesting import DeferrableTestCase

from GitSavvy.core.commands import diff_highlighter
from GitSavvy.core.commands.diff_highlighter import REGION_KEYS, GsRestoreDiffColors, highlight_diff
from GitSavvy.core.settings import GitSavvySettings
from GitSavvy.core.view import replace_view_content
from GitSavvy.tests.test_git.common import GitRepoTestCase

HEADER = "diff --git a/{0} b/{0}\n--- a/{0}\n+++ b/{0}\n"
DIFF = (
    HEADER.format("a.py")
    + """\
@@ -1,4 +1,4 @@
 import os
-x = "old"
+x = "new"
 # comment
"""
)


class HighlighterMixin:
    def highlight(self, text, **kwargs):
        replace_view_content(self.view, text)
        highlight_diff(self.view, **kwargs)
        yield lambda: self.view.id() not in diff_highlighter.latest_run

    def color_of(self, scope):
        return self.view.style_for_scope(scope)["foreground"][:7]

    def drawn(self, text, nth=0):
        """Return the text and background color of the topmost region at `text`."""
        pt = [m.start() for m in re.finditer(re.escape(text), self.view.substr(sublime.Region(0, self.view.size())))][
            nth
        ]
        return self.drawn_at(pt)

    def drawn_at(self, pt):
        rv = None
        for key in self.view.settings().get(REGION_KEYS, []):
            if any(r.a <= pt < r.b for r in self.view.get_regions(key)):
                rv = self.pairs[key]
        return rv

    @property
    def pairs(self):
        return self._pairs

    def record_pairs(self):
        self._pairs = {}
        add_regions = self.view.add_regions

        def recorder(key, regions, scope="", **kwargs):
            match = diff_highlighter_scope(scope)
            if match:
                self._pairs[key] = match
            add_regions(key, regions, scope=scope, **kwargs)

        self.view.add_regions = recorder


class TestDiffHighlighter(HighlighterMixin, DeferrableTestCase):
    def setUp(self):
        sublime.run_command("new_window")
        self.window = sublime.active_window()
        self.addCleanup(self.window.run_command, "close_window")
        self.view = self.window.new_file()
        self.view.set_scratch(True)
        self.view.assign_syntax("Packages/GitSavvy/syntax/diff.sublime-syntax")
        self.addCleanup(self.view.close)
        yield 100

    def test_colors_code_like_the_file(self):
        self.record_pairs()
        yield from self.highlight(DIFF)
        keyword = self.color_of("source.python keyword.control.import")
        string = self.color_of("source.python string.quoted.double")
        comment = self.color_of("source.python comment.line")
        self.assertEqual(self.drawn("import")[0], keyword)
        self.assertEqual(self.drawn("# comment")[0], comment)
        self.assertEqual(self.drawn("old")[0], string)
        self.assertEqual(self.drawn("new")[0], string)
        # Tinted, and context looks like the normal background, but must not be equal
        removed, added, context = self.drawn('"old')[1], self.drawn('"new')[1], self.drawn("import")[1]
        self.assertEqual(len({removed, added, context, self.view.style()["background"][:7]}), 4)
        # The changed characters stand out
        self.assertNotEqual(self.drawn("old")[1], removed)

    def test_colors_everything_in_a_large_diff(self):
        self.record_pairs()
        body = "".join(f"+a{n} = 'text'\n" for n in range(3000))
        yield from self.highlight(HEADER.format("a.py") + "@@ -0,0 +1,3000 @@\n" + body + DIFF)
        string = self.color_of("source.python string.quoted.single")
        for n in (0, 199, 200, 1500, 2999):
            self.assertEqual(self.drawn("text", n)[0], string, n)
        self.assertEqual(self.drawn("# comment")[0], self.color_of("source.python comment.line"))

    def test_whole_files_give_the_right_context(self):
        self.record_pairs()
        text = HEADER.format("a.py") + "@@ -3,1 +3,2 @@\n import this\n+import that\n"
        old = '"""\nDoc\nimport this\n"""\n'
        new = '"""\nDoc\nimport this\nimport that\n"""\n'
        yield from self.highlight(text, whole_files={"a.py": (old, new)})
        docstring = self.color_of("source.python comment.block.documentation.python")
        self.assertEqual(self.drawn("import this")[0], docstring)
        self.assertEqual(self.drawn("import that")[0], docstring)

    def test_unknown_files_and_no_newline_marker(self):
        self.record_pairs()
        text = HEADER.format("unknown") + "@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n"
        yield from self.highlight(text)
        self.assertIsNone(self.drawn("\\ No newline"))
        self.assertIsNotNone(self.drawn("-a\n"))

    def test_combined_diff(self):
        self.record_pairs()
        yield from self.highlight(
            "diff --cc a.py\n--- a/a.py\n+++ b/a.py\n@@@ -1,1 -1,1 +1,2 @@@\n  import os\n++x = 'text'\n"
        )
        self.assertEqual(self.drawn("import")[0], self.color_of("source.python keyword.control.import"))
        self.assertEqual(self.drawn("text")[0], self.color_of("source.python string.quoted.single"))

    def test_redraws_and_cleans_up(self):
        yield from self.highlight(DIFF)
        keys = self.view.settings().get(REGION_KEYS)
        yield from self.highlight(DIFF)
        self.assertEqual(self.view.settings().get(REGION_KEYS), keys)
        self.assertFalse([p for p in self.window.panels() if "git-savvy-diff-syntax" in p])
        yield from self.highlight("")
        self.assertFalse(any(self.view.get_regions(key) for key in keys))

    def test_restores_colors_after_a_restart(self):
        yield from self.highlight(DIFF)
        keys = self.view.settings().get(REGION_KEYS)
        before = {key: self.view.get_regions(key) for key in keys}
        # Sublime restores the text and the settings, but not the regions
        for key in keys:
            self.view.erase_regions(key)
        GsRestoreDiffColors().on_activated(self.view)
        yield lambda: self.view.id() not in diff_highlighter.latest_run
        self.assertEqual({key: self.view.get_regions(key) for key in keys}, before)

    def test_falls_back_to_diff_colors_over_the_limit(self):
        settings = GitSavvySettings()
        name = "diff_syntax_highlighting_max_lines"
        self.addCleanup(settings.set, name, settings.get(name))
        settings.set(name, 3)
        yield from self.highlight(DIFF)
        self.assertIsNone(self.view.settings().get(REGION_KEYS))
        self.assertTrue(self.view.get_regions("git-savvy-added-bold"))
        settings.set(name, 4)
        yield from self.highlight(DIFF)
        self.assertTrue(self.view.settings().get(REGION_KEYS))
        self.assertFalse(self.view.get_regions("git-savvy-added-bold"))

    def test_hides_only_the_syntax_colors_on_the_minimap(self):
        settings = GitSavvySettings()
        name = "hide_diff_syntax_highlighting_on_minimap"
        self.addCleanup(settings.set, name, settings.get(name))
        text_color = self.view.style()["foreground"][:7].lstrip("#").lower()
        add_regions = self.view.add_regions
        hidden = {}

        def recorder(key, regions, scope="", flags=sublime.RegionFlags.NONE, **kwargs):
            if f".fg-{text_color}." in scope:
                hidden["backgrounds"] = bool(flags & sublime.RegionFlags.HIDE_ON_MINIMAP)
            elif ".fg-" in scope:
                hidden["syntax colors"] = bool(flags & sublime.RegionFlags.HIDE_ON_MINIMAP)
            add_regions(key, regions, scope=scope, flags=flags, **kwargs)

        self.view.add_regions = recorder
        for value in (True, False):
            settings.set(name, value)
            yield from self.highlight(DIFF)
            self.assertEqual(hidden, {"backgrounds": False, "syntax colors": value})


DOCSTRING = """\
def parse(line):
    '''
    Split a line.

    Import this
    or call load for the whole thing.
    '''
    if not line:
        return None
    return line
"""


class TestLoadsFiles(HighlighterMixin, GitRepoTestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self._temp_dir, text=True)

    def write(self, content):
        with open(os.path.join(self._temp_dir, "a.py"), "w", newline="\n") as f:
            f.write(content)

    def setUp(self):
        self.view = self.window.new_file()
        self.view.set_scratch(True)
        self.view.settings().set("git_savvy.repo_path", self._temp_dir)
        self.view.assign_syntax("Packages/GitSavvy/syntax/diff.sublime-syntax")
        self.addCleanup(self.view.close)
        self.write(DOCSTRING)
        self.git("add", ".")
        self.git("commit", "--allow-empty", "-m", "Commit")
        self.write(DOCSTRING.replace("call", "import"))
        self.record_pairs()

    def assert_correct(self):
        docstring = self.color_of("source.python comment.block.documentation.python")
        self.assertEqual(self.drawn("Import this")[0], docstring)
        self.assertEqual(self.drawn("or call")[0], docstring)
        self.assertEqual(self.drawn("or import")[0], docstring)
        self.assertEqual(self.drawn("return")[0], self.color_of("source.python keyword.control.flow.return"))

    def test_unstaged(self):
        yield from self.highlight(self.git("diff"))
        self.assert_correct()

    def test_non_blocking(self):
        yield from self.highlight(self.git("diff"), blocking=False)
        self.assert_correct()

    def test_not_a_repository(self):
        self.view.settings().set("git_savvy.repo_path", "/does/not/exist")
        yield from self.highlight(self.git("diff"))
        self.assertEqual(self.pairs, {})

    def test_staged(self):
        self.git("add", ".")
        self.write("something else")
        yield from self.highlight(self.git("diff", "--cached"))
        self.assert_correct()

    def test_reversed(self):
        yield from self.highlight(self.git("diff", "-R"))
        self.assert_correct()

    def test_tabs(self):
        self.write(DOCSTRING.replace("    ", "\t"))
        self.git("commit", "-am", "Use tabs")
        self.write(DOCSTRING.replace("    ", "\t").replace("call", "import"))
        settings = sublime.load_settings("Preferences.sublime-settings")
        before = settings.get("translate_tabs_to_spaces")
        settings.set("translate_tabs_to_spaces", True)
        self.addCleanup(settings.set, "translate_tabs_to_spaces", before)
        yield from self.highlight(self.git("diff"))
        self.assert_correct()

    def test_not_on_screen(self):
        yield from self.highlight("commit abc\n" + "    message\n" * 2000 + self.git("diff"))
        self.assert_correct()

    def test_keeps_diff_colors_if_file_does_not_match(self):
        text = self.git("diff")
        self.write("something else\n" * 20)
        yield from self.highlight(text)
        self.assertEqual(self.pairs, {})
        # But still marks the changed characters
        self.assertEqual(len(self.view.settings().get(REGION_KEYS)), 2)


def diff_highlighter_scope(scope):
    match = re.search(r"fg-([0-9a-f]{6})\.bg-([0-9a-f]{6})$", scope)
    return match and ("#" + match.group(1), "#" + match.group(2))
