import sublime
from unittesting import DeferrableTestCase

from GitSavvy.common.util.parse_diff import Hunk
from GitSavvy.core.commands.inline_diff import find_staged_lines, make_reverse_patch
from GitSavvy.core.diff_colors import subtract_regions
from GitSavvy.tests.parameterized import parameterized as p


def hunk(head_start, head_length, saved_start, saved_length):
    return Hunk([], [], head_start, head_length, saved_start, saved_length)


class TestFindStagedLines(DeferrableTestCase):
    @p.expand(
        [
            ("nothing unstaged", [hunk(1, 0, 2, 2)], [], [1, 2]),
            ("staged removal has no line", [hunk(3, 2, 2, 0)], [], []),
            ("unstaged addition above", [hunk(4, 0, 5, 1)], [hunk(2, 0, 3, 3)], [7]),
            ("unstaged addition below", [hunk(1, 0, 2, 1)], [hunk(4, 0, 5, 3)], [1]),
            ("unstaged change above", [hunk(4, 0, 5, 1)], [hunk(2, 1, 2, 1)], [5]),
            ("line changed again", [hunk(1, 0, 2, 2)], [hunk(3, 1, 3, 1)], [1]),
        ]
    )
    def test_rows(self, _, staged, unstaged, expected):
        self.assertEqual(list(find_staged_lines(staged, unstaged)), expected)


class TestMakeReversePatch(DeferrableTestCase):
    CHANGE = ["@@ -2,2 +5,2 @@\n", "-a\n", "-b\n", "+c\n", "+d\n"]
    REMOVAL = ["@@ -8 +6,0 @@\n", "-a\n"]
    NO_EOL = ["@@ -3,0 +4 @@\n", "+a\n", "\\ No newline at end of file\n"]
    ADDED_EOL = ["@@ -3 +3,2 @@\n", "-a\n", "\\ No newline at end of file\n", "+a\n", "+b\n"]

    @p.expand(
        [
            ("hunk", CHANGE, (2, 2, 5, 2), None, "@@ -5,2 +5,2 @@\n-a\n-b\n+c\n+d\n"),
            ("removed line", CHANGE, (2, 2, 5, 2), 1, "@@ -5,1 +5,0 @@\n-b\n"),
            ("added line", CHANGE, (2, 2, 5, 2), 3, "@@ -6,0 +6,1 @@\n+d\n"),
            ("removal only", REMOVAL, (8, 1, 6, 0), None, "@@ -7,1 +7,0 @@\n-a\n"),
            ("no newline", NO_EOL, (3, 0, 4, 1), 0, "@@ -4,0 +4,1 @@\n+a\n\\ No newline at end of file\n"),
            ("not the last line anymore", ADDED_EOL, (3, 1, 3, 2), 0, "@@ -3,1 +3,0 @@\n-a\n"),
        ]
    )
    def test_patch(self, _, raw_lines, positions, line_index, expected):
        self.assertEqual(make_reverse_patch(Hunk(raw_lines, [], *positions), line_index), expected)


class TestSubtractRegions(DeferrableTestCase):
    @p.expand(
        [
            ("no holes", [(0, 5)], [], [(0, 5)]),
            ("in the middle", [(0, 5)], [(1, 2)], [(0, 1), (2, 5)]),
            ("at the edges", [(0, 5)], [(0, 1), (4, 5)], [(1, 4)]),
            ("everything", [(0, 5)], [(0, 5)], []),
            ("multiple regions", [(0, 5), (8, 9)], [(3, 5), (6, 7)], [(0, 3), (8, 9)]),
        ]
    )
    def test_subtract(self, _, regions, holes, expected):
        actual = subtract_regions([sublime.Region(*r) for r in regions], [sublime.Region(*r) for r in holes])
        self.assertEqual([(r.a, r.b) for r in actual], expected)
