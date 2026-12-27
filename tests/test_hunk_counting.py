from unittesting import DeferrableTestCase

import GitSavvy.core.commands.diff as module
from GitSavvy.core.commands.intra_line_colorizer import group_non_context_lines, intra_line_diff_for_chunk
from GitSavvy.core.fns import accumulate, unzip
from GitSavvy.core.parse_diff import HunkHeader
from GitSavvy.tests.parameterized import parameterized as p

f1 = """\
@@ -383,3 +383,3 @@ class gs_diff_zoom(TextCommand):
         step_size = max(abs(amount), MIN_STEP_SIZE)
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
         if amount > 0:
"""

f2 = """\
@@ -383,2 +383,3 @@ class gs_diff_zoom(TextCommand):
         step_size = max(abs(amount), MIN_STEP_SIZE)
+        values
         values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
"""

f3 = """\
@@ -383,3 +383,2 @@ class gs_diff_zoom(TextCommand):
         step_size = max(abs(amount), MIN_STEP_SIZE)
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
         if amount > 0:
"""

f4 = """\
@@ -383,4 +383,3 @@ class gs_diff_zoom(TextCommand):
         step_size = max(abs(amount), MIN_STEP_SIZE)
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
-        if amount > 0:
+        zif amount > 0:
             next_value = next(x for x in values if x > current)
"""


class TestDiffRecountingLinesFunctions(DeferrableTestCase):
    @p.expand(
        [
            ("sym modification", f1, [383, 384, 384, 385], [383, 383, 384, 385]),
            ("addition", f2, [383, 383, 384], [383, 384, 385]),
            ("deletion", f3, [383, 384, 385], [383, 383, 384]),
            ("asym modification", f4, [383, 384, 385, 385, 386], [383, 383, 383, 384, 385]),
            ("deletion first", "@@ -1,2 +1,1 @@\n-a\n b\n", [1, 2], [0, 1]),
            ("addition first", "@@ -1,1 +1,2 @@\n+a\n b\n", [0, 1], [1, 2]),
            ("new file", "@@ -0,0 +1,2 @@\n+a\n+b\n", [0, 0], [1, 2]),
            (
                "x",
                """\
@@ -381,8 +381,7 @@ class gs_diff_zoom(TextCommand):
         current = settings.get('git_savvy.diff_view.context_lines')

         MINIMUM, DEFAULT, MIN_STEP_SIZE = 1, 3, 5
-        step_size = max(abs(amount), MIN_STEP_SIZE)
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
         if amount > 0:
             next_value = next(x for x in values if x > current)
         else:
""",
                [381, 382, 383, 384, 385, 385, 386, 387, 388],
                [381, 382, 383, 383, 383, 384, 385, 386, 387],
            ),
        ]
    )
    def test_recount_lines_of_hunk(self, _, PATCH, aside, bside):
        diff = module.SplittedDiff.from_string(PATCH)
        hunk = diff.hunks[0]
        actual = module.recount_lines(hunk)
        EXPECTED = list(zip(aside, bside))
        self.assertEqual(EXPECTED, [a_b for line, a_b in actual])

    @p.expand(
        [
            ("sym modification", f1, [383, 384, 384, 385]),
            ("addition", f2, [383, 384, 385]),
            ("deletion", f3, [383, 384, 384]),
            ("asym modification", f4, [383, 384, 384, 384, 385]),
            (
                "no newline marker",
                "@@ -1,1 +1,2 @@\n-a\n\\ No newline at end of file\n+a\n+b\n",
                [1, 1, 1, 2],
            ),
        ]
    )
    def test_recount_for_jump_to_file(self, _, PATCH, EXPECTED):
        diff = module.SplittedDiff.from_string(PATCH)
        hunk = diff.hunks[0]
        actual = module.recount_lines_for_jump_to_file(hunk)
        self.assertEqual(EXPECTED, [line.b for line in actual])


header = """\
diff --git a/core/commands/diff.py b/core/commands/diff.py
index 5b91be74..f1925fb2 100644
--- a/core/commands/diff.py
+++ b/core/commands/diff.py
"""


class TestDiffPatchGeneration(DeferrableTestCase):
    @p.expand(
        [
            (
                "modification",
                """\
 @@ -383,3 +383,3 @@ class gs_diff_zoom(TextCommand):
          step_size = max(abs(amount), MIN_STEP_SIZE)
|-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
|+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -384,1 +384,1 @@
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            (
                "first line of modification",
                """\
 @@ -383,3 +383,3 @@ class gs_diff_zoom(TextCommand):
          step_size = max(abs(amount), MIN_STEP_SIZE)
|-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
 +        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -384,1 +383,0 @@
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            (
                "single deletion",
                """\
 @@ -383,3 +383,2 @@ class gs_diff_zoom(TextCommand):
          step_size = max(abs(amount), MIN_STEP_SIZE)
|-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -384,1 +383,0 @@
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            # Note how A and B stage "the" line after "383 step_size" differently!
            # In (A) the line comes still *after* the deletion line.
            (
                "second line of modification (A)",
                """\
 @@ -383,3 +383,3 @@ class gs_diff_zoom(TextCommand):
          step_size = max(abs(amount), MIN_STEP_SIZE)
 -        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
|+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -384,0 +385,1 @@
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            (
                "single addition             (B)",
                """\
 @@ -383,2 +383,3 @@ class gs_diff_zoom(TextCommand):
          step_size = max(abs(amount), MIN_STEP_SIZE)
|+        values
          values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
""",
                """\
@@ -383,0 +384,1 @@
+        values
""",
            ),
            # 3-line modification;
            # first line being a deletion, 2nd and 3rd a symmetric modification.
            (
                "stage 3rd line",
                """\
 @@ -383,4 +383,3 @@ class gs_diff_zoom(TextCommand):
          MINIMUM, DEFAULT, MIN_STEP_SIZE = 1, 3, 5
 -        step_size = max(abs(amount), MIN_STEP_SIZE)
 -        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
|+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -385,0 +386,1 @@
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            (
                "then stage 2nd line",
                """\
 @@ -383,4 +383,2 @@ class gs_diff_zoom(TextCommand):
          MINIMUM, DEFAULT, MIN_STEP_SIZE = 1, 3, 5
 -        step_size = max(abs(amount), MIN_STEP_SIZE)
|-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
          values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
""",
                """\
@@ -385,1 +384,0 @@
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            #
            (
                "First stage 2nd line",
                """\
 @@ -383,4 +383,3 @@ class gs_diff_zoom(TextCommand):
          MINIMUM, DEFAULT, MIN_STEP_SIZE = 1, 3, 5
 -        step_size = max(abs(amount), MIN_STEP_SIZE)
|-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
 +        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -385,1 +384,0 @@
-        values = chain([MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
            (
                "Then stage 3rd line",
                """\
 @@ -383,3 +383,3 @@ class gs_diff_zoom(TextCommand):
          MINIMUM, DEFAULT, MIN_STEP_SIZE = 1, 3, 5
 -        step_size = max(abs(amount), MIN_STEP_SIZE)
|+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
          if amount > 0:
""",
                """\
@@ -384,0 +385,1 @@
+        values = chain([0, MINIMUM, DEFAULT], count(step_size, step_size))
""",
            ),
        ]
    )
    def test_patch_generation(self, _, input, patch):
        marker, content = unzip((line[0], line[1:] or "\n") for line in input.splitlines(keepends=True))
        all_line_starts = list(accumulate(map(len, content), initial=len(header)))
        line_starts = {all_line_starts[i] for i, m in enumerate(marker) if m.strip()}
        diff_text = header + "".join(content)
        diff = module.SplittedDiff.from_string(diff_text)
        actual = module.compute_patch_for_sel(diff, line_starts, reverse=False)
        expected = header + patch
        if _.startswith("_"):
            if expected == actual:
                raise AssertionError("unexpected success")
            else:
                return  # Ok, expected failure

        self.assertEqual(expected, actual)

    @p.expand(
        [
            ("first line removed, stage", "-a\n b\n", [0], False, "@@ -1,1 +0,0 @@\n-a\n"),
            ("first line removed, discard", "-a\n b\n", [0], True, "@@ -1,1 +0,0 @@\n-a\n"),
            ("first line added", "+a\n b\n", [0], False, "@@ -0,0 +1,1 @@\n+a\n"),
            (
                "keep marker with its line",
                " a\n-b\n\\ No newline at end of file\n+c\n",
                [1],
                False,
                "@@ -2,1 +1,0 @@\n-b\n\\ No newline at end of file\n",
            ),
            (
                "discard line above an added one",
                " a\n-b\n\\ No newline at end of file\n+c\n",
                [1],
                True,
                "@@ -2,1 +1,0 @@\n-b\n",
            ),
            ("only the marker", " a\n-b\n\\ No newline at end of file\n+c\n", [2], False, None),
        ]
    )
    def test_patch_generation_at_file_boundaries(self, _, content, selected, reverse, patch):
        lines = content.splitlines(keepends=True)
        a_length = sum(line[0] in " -" for line in lines)
        b_length = sum(line[0] in " +" for line in lines)
        hunk_header = f"@@ -1,{a_length} +1,{b_length} @@\n"
        all_line_starts = list(accumulate(map(len, lines), initial=len(header) + len(hunk_header)))
        diff = module.SplittedDiff.from_string(header + hunk_header + content)
        actual = module.compute_patch_for_sel(diff, {all_line_starts[i] for i in selected}, reverse)
        self.assertEqual(header + patch if patch else "", actual)


class TestIntraLineDiffForCombinedDiffs(DeferrableTestCase):
    def test_interleaved_modifications(self):
        diff = module.SplittedDiff.from_string("""\
@@@ -1,2 -1,2 +1,2 @@@
- line x0
 -line y0
++line z0
- line x1
 -line y1
++line z1
""")
        chunks = group_non_context_lines(diff.hunks[0])
        self.assertEqual(
            [[line.content.strip() for line in chunk] for chunk in chunks],
            [["line x0", "line z0"], ["line x1", "line z1"], ["line y0", "line z0"], ["line y1", "line z1"]],
        )
        for chunk in chunks:
            intra_line_diff_for_chunk(chunk)


class HunkHeaderNumberExtraction(DeferrableTestCase):
    @p.expand(
        [
            ("@@ -685,8 +686,14 @@ ...", [(685, 8), (686, 14)]),
            ("@@@ -685,8 -644 +686,14 @@@ ...", [(685, 8), (644, 1), (686, 14)]),
            ('@@ -7,0 +8 @@ RCall = "6f49c342-dc21-5d91-9882-a32aef131414"', [(7, 0), (8, 1)]),
            ("@@ -295 +313 @@ docs-main:iai-2.0.0:", [(295, 1), (313, 1)]),
        ]
    )
    def test_safely_parse_metadata(self, input, expected):
        actual = HunkHeader(input).safely_parse_metadata()
        self.assertEqual(expected, actual)
