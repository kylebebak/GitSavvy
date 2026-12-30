from unittesting import DeferrableTestCase

from GitSavvy.core.commands.diff import compute_patch_for_sel
from GitSavvy.core.parse_diff import SplittedDiff, hunk_length, space_out_diff, space_out_diff_lines

COMMIT = """\
commit 1234567
Author: Me <me@example.com>

    Change two files

diff --git a/one.py b/one.py
index 1111111..2222222 100644
--- a/one.py
+++ b/one.py
@@ -1,3 +1,3 @@ def foo():
 a
-b
+B
 c
@@ -10,2 +10,3 @@ def bar():
 x
+y
 z
diff --git a/two.py b/two.py
index 3333333..4444444 100644
--- a/two.py
+++ b/two.py
@@ -1,2 +1,1 @@
-old
 \\ No newline at end of file
 keep
\\ No newline at end of file
"""

SPACED_COMMIT = """\
commit 1234567
Author: Me <me@example.com>

    Change two files

diff --git a/one.py b/one.py
index 1111111..2222222 100644
--- a/one.py
+++ b/one.py

@@ -1,3 +1,3 @@ def foo():
 a
-b
+B
 c

@@ -10,2 +10,3 @@ def bar():
 x
+y
 z

diff --git a/two.py b/two.py
index 3333333..4444444 100644
--- a/two.py
+++ b/two.py

@@ -1,2 +1,1 @@
-old
 \\ No newline at end of file
 keep
\\ No newline at end of file
"""

# With `diff.suppressBlankEmpty`, git writes empty context lines as empty lines
EMPTY_CONTEXT_LINES = """\
diff --git a/one.py b/one.py
--- a/one.py
+++ b/one.py
@@ -1,3 +1,3 @@

-b
+B

@@ -10,2 +10,2 @@
-x
+X

diff --git a/two.py b/two.py
--- a/two.py
+++ b/two.py
@@ -1 +1 @@
-a
+b
"""

# The empty context lines look like the empty lines we put between hunks already
SPACED_EMPTY_CONTEXT_LINES = """\
diff --git a/one.py b/one.py
--- a/one.py
+++ b/one.py

@@ -1,3 +1,3 @@

-b
+B

@@ -10,2 +10,2 @@
-x
+X

diff --git a/two.py b/two.py
--- a/two.py
+++ b/two.py

@@ -1 +1 @@
-a
+b
"""

COMBINED_DIFF = """\
diff --cc file.py
index 1111111,2222222..3333333
--- a/file.py
+++ b/file.py
@@@ -1,2 -1,2 +1,2 @@@
  a
- b
 -c
++d
@@@ -9,1 -9,1 +10,1 @@@
  z
"""


class TestSpaceOutDiff(DeferrableTestCase):
    def test_puts_an_empty_line_before_each_file_and_hunk(self):
        self.assertEqual(space_out_diff(COMMIT), SPACED_COMMIT)

    def test_adds_exactly_one_empty_line(self):
        self.assertEqual(space_out_diff(SPACED_COMMIT), SPACED_COMMIT)

    def test_adds_nothing_below_empty_context_lines(self):
        self.assertEqual(space_out_diff(EMPTY_CONTEXT_LINES), SPACED_EMPTY_CONTEXT_LINES)

    def test_streaming_lines_gives_the_same_text(self):
        for text in (COMMIT, EMPTY_CONTEXT_LINES, COMBINED_DIFF):
            lines = text.splitlines(keepends=True)
            self.assertEqual("".join(space_out_diff_lines(iter(lines))), space_out_diff(text))

    def test_parses_the_same_hunks_and_headers(self):
        for text in (COMMIT, EMPTY_CONTEXT_LINES, COMBINED_DIFF):
            raw, spaced = SplittedDiff.from_string(text), SplittedDiff.from_string(space_out_diff(text))
            self.assertEqual([h.text for h in spaced.hunks], [h.text for h in raw.hunks])
            self.assertEqual([h.text for h in spaced.headers], [h.text for h in raw.headers])

    def test_the_empty_line_belongs_to_no_hunk(self):
        text = space_out_diff(COMMIT)
        diff = SplittedDiff.from_string(text)
        separator = text.index("\n\n@@ -10,2") + 1
        self.assertIsNone(diff.hunk_for_pt(separator))
        self.assertEqual(diff.hunk_for_pt(separator + 1), diff.hunks[1])

    def test_patches_are_the_same_as_without_the_empty_lines(self):
        spaced = space_out_diff(COMMIT)
        for line in ("-b\n", "+B\n", "+y\n", "-old\n"):
            self.assertEqual(
                compute_patch_for_sel(SplittedDiff.from_string(spaced), {spaced.index(line)}, reverse=False),
                compute_patch_for_sel(SplittedDiff.from_string(COMMIT), {COMMIT.index(line)}, reverse=False),
            )


class TestHunkLength(DeferrableTestCase):
    def test_ends_where_the_header_counts_say(self):
        hunk = "@@ -1,2 +1,2 @@\n a\n-b\n+B\n\n\n"
        self.assertEqual(hunk_length(hunk), len(hunk) - 2)

    def test_includes_the_no_newline_marker(self):
        hunk = "@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file\n\n"
        self.assertEqual(hunk_length(hunk), len(hunk) - 1)

    def test_runs_to_the_end_if_the_counts_are_off(self):
        hunk = "@@ -1,1 +1,1 @@\n a\n b\n\n"
        self.assertEqual(hunk_length(hunk), len(hunk))

    def test_runs_to_the_end_if_the_header_does_not_parse(self):
        hunk = "@@ nonsense @@\n a\n\n"
        self.assertEqual(hunk_length(hunk), len(hunk))
