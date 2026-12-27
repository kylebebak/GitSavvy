import re

import sublime
from unittesting import DeferrableTestCase

from GitSavvy.core.commands import diff_highlighter
from GitSavvy.core.commands.diff_highlighter import REGION_KEYS, highlight_diff
from GitSavvy.core.settings import GitSavvySettings
from GitSavvy.core.view import replace_view_content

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


class TestDiffHighlighter(DeferrableTestCase):
    def setUp(self):
        sublime.run_command("new_window")
        self.window = sublime.active_window()
        self.addCleanup(self.window.run_command, "close_window")
        self.view = self.window.new_file()
        self.view.set_scratch(True)
        self.view.assign_syntax("Packages/GitSavvy/syntax/diff.sublime-syntax")
        self.addCleanup(self.view.close)
        yield 100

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


def diff_highlighter_scope(scope):
    match = re.search(r"fg-([0-9a-f]{6})\.bg-([0-9a-f]{6})$", scope)
    return match and ("#" + match.group(1), "#" + match.group(2))
