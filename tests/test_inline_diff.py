import sublime
from unittesting import DeferrableTestCase

from GitSavvy.common.util.parse_diff import Hunk
from GitSavvy.core.commands.inline_diff import rows_of_staged_lines, subtract_regions
from GitSavvy.tests.parameterized import parameterized as p


def hunk(head_start, head_length, saved_start, saved_length):
    return Hunk([], [], head_start, head_length, saved_start, saved_length)


class TestRowsOfStagedLines(DeferrableTestCase):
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
        self.assertEqual(rows_of_staged_lines(staged, unstaged), expected)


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
