"""
Color the code in a diff like in a normal file, on a green or red background.

A diff mixes two versions of many files, so its own syntax can't do that.  For
each hunk we put the old and the new version of the code into a hidden view
that has the syntax of the file, and copy the colors from there.

The part on screen is done immediately, the rest in the background.  Until then
the colors of the diff syntax show.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from itertools import accumulate, count, groupby
from typing import Literal, NamedTuple

import sublime

from ...common import util
from ..diff_colors import (
    CHAR_OPACITY,
    DEFAULT_COLORS,
    LINE_OPACITY,
    ColorPair,
    almost,
    blend,
    ensure_rules,
    group_by_text_color,
    scope_for,
    subtract_regions,
    text_color_getter,
)
from ..parse_diff import Hunk, HunkLine, SplittedDiff
from ..runtime import AWAIT_UI_THREAD, AWAIT_WORKER, ENSURE_UI_THREAD, HopperR, cooperative_thread_hopper
from ..settings import GitSavvySettings
from ..utils import eat_but_log_errors
from ..view import replace_view_content
from .intra_line_colorizer import (
    Chunk,
    compute_chunk_region,
    compute_intra_line_diffs,
    group_non_context_lines,
    intra_line_diff_for_chunk,
    is_modification_group,
    view_has_changed_factory,
)

type LineType = Literal["added", "removed", "context"]
type WholeFiles = Mapping[str, tuple[str, str]]
"""The old and new content by file name"""

BLOCK_SIZE = 200  # [lines]
MIN_VIEWPORT = 5000  # [chars] Hidden panels don't have a viewport yet
MAX_LINE_LENGTH = 5000  # [chars] E.g. minified files
DRAW_INTERVAL = 50  # [ms]
REGION_KEYS = "git_savvy.diff_syntax_regions"

run_ids = count()
latest_run: dict[sublime.ViewId, int] = {}


@eat_but_log_errors()
def highlight_diff(
    view: sublime.View, diff_text: str | None = None, offset: int = 0, whole_files: WholeFiles | None = None
) -> None:
    """Highlight the diff in `view`.

    With `whole_files` the colors are always correct.  Without, a hunk that
    starts e.g. within a docstring gets colored as if it were code.
    """
    diff = SplittedDiff.from_view(view) if diff_text is None else SplittedDiff.from_string(diff_text, offset)
    _highlight_diff(view, diff, whole_files or {})


@cooperative_thread_hopper
def _highlight_diff(view: sublime.View, diff: SplittedDiff, whole_files: WholeFiles) -> HopperR:
    view_has_changed = view_has_changed_factory(view)
    yield ENSURE_UI_THREAD
    if view_has_changed():
        return

    run_id = latest_run[view.id()] = next(run_ids)

    def is_outdated() -> bool:
        return view_has_changed() or latest_run.get(view.id()) != run_id

    erase_regions(view)
    max_lines = GitSavvySettings().get("diff_syntax_highlighting_max_lines")
    if max_lines is not None and sum(len(hunk.content().text.splitlines()) for hunk in diff.hunks) > max_lines:
        del latest_run[view.id()]
        compute_intra_line_diffs(view, diff)
        return

    window = view.window() or sublime.active_window()
    panel_name = f"git-savvy-diff-syntax-{run_id}"
    panel = window.create_output_panel(panel_name, unlisted=True)
    try:
        painter = Painter(view, panel)
        visible = view.visible_region()
        viewport = sublime.Region(visible.a, max(visible.b, visible.a + MIN_VIEWPORT))
        pending: list[tuple[CodeHunk, sublime.Region]] = []
        for hunk in diff.hunks:
            if viewport.intersects(hunk.region()):
                code = CodeHunk(diff, hunk, whole_files)
                for block in code.blocks():
                    if viewport.intersects(block):
                        painter.paint(code, block)
                    else:
                        pending.append((code, block))
        painter.draw()

        timer = yield AWAIT_WORKER
        others = [hunk for hunk in diff.hunks if not viewport.intersects(hunk.region())]
        others.sort(key=lambda hunk: max(hunk.a - viewport.b, viewport.a - hunk.b))
        for code, block in _iter_blocks(diff, pending, others, whole_files):
            if is_outdated():
                return
            painter.paint(code, block)
            if timer.exceeded(DRAW_INTERVAL):
                yield AWAIT_UI_THREAD
                if is_outdated():
                    return
                painter.draw()
                timer = yield AWAIT_WORKER

        yield AWAIT_UI_THREAD
        if not is_outdated():
            painter.draw()
    finally:
        window.destroy_output_panel(panel_name)
        if latest_run.get(view.id()) == run_id:
            del latest_run[view.id()]


def _iter_blocks(
    diff: SplittedDiff, pending: list[tuple[CodeHunk, sublime.Region]], hunks: list[Hunk], whole_files: WholeFiles
) -> Iterator[tuple[CodeHunk, sublime.Region]]:
    yield from pending
    for hunk in hunks:
        code = CodeHunk(diff, hunk, whole_files)
        for block in code.blocks():
            yield code, block


def erase_regions(view: sublime.View) -> None:
    for key in view.settings().get(REGION_KEYS, []):
        view.erase_regions(key)
    view.settings().erase(REGION_KEYS)
    # Drawn if the previous diff was over the limit
    view.erase_regions("git-savvy-added-bold")
    view.erase_regions("git-savvy-removed-bold")


def line_type(line: HunkLine) -> LineType:
    return "removed" if line.is_from_line() else "added" if line.is_to_line() else "context"


class Source(NamedTuple):
    """The code of one side of a hunk, and where its lines start, by their position in the diff."""

    text: str
    starts: dict[sublime.Point, sublime.Point]


class CodeHunk:
    def __init__(self, diff: SplittedDiff, hunk: Hunk, whole_files: WholeFiles) -> None:
        # Without a header we still can show what was added and removed
        header = diff.head_for_pt(hunk.a)
        name = header.filename() if header else None
        self.syntax = util.file.get_syntax_for_file(name) if name else util.file.PLAIN_TEXT
        self.lines = [line for line in hunk.content().lines() if not line.is_no_newline_marker()]
        self.chunks: list[Chunk] = list(filter(is_modification_group, group_non_context_lines(hunk)))
        self.changed_chars: dict[sublime.Point, list[sublime.Region]] = defaultdict(list)
        self.is_new = True

        whole_file = whole_files.get(name) if name else None
        old, new = whole_file or (None, None)
        metadata = hunk.header().safely_parse_metadata()
        self.old = make_source([x for x in self.lines if line_type(x) != "added"], old, metadata[0][0])
        self.new = make_source([x for x in self.lines if line_type(x) != "removed"], new, metadata[-1][0])

    def blocks(self) -> Iterator[sublime.Region]:
        for i in range(0, len(self.lines), BLOCK_SIZE):
            lines = self.lines[i : i + BLOCK_SIZE]
            yield sublime.Region(lines[0].a, lines[-1].b)

    def lines_in(self, block: sublime.Region) -> list[HunkLine]:
        return [line for line in self.lines if block.a <= line.a < block.b]


def make_source(lines: list[HunkLine], whole_file: str | None, first_line: int) -> Source:
    if whole_file is None:
        text = "".join(line.content for line in lines)
        starts = accumulate((len(line.content) for line in lines), initial=0)
    else:
        text = whole_file
        all_starts = list(accumulate((len(line) + 1 for line in text.split("\n")), initial=0))
        starts = all_starts[max(0, first_line - 1) :]
    return Source(text, {line.a: start for line, start in zip(lines, starts)})


class Painter:
    def __init__(self, view: sublime.View, panel: sublime.View) -> None:
        self.view = view
        self.panel = panel
        self.panel_source: Source | None = None

        style = view.style()
        self.text_color = style["foreground"][:7]
        background = style["background"][:7]
        colors = {**DEFAULT_COLORS, **((GitSavvySettings().get("colors") or {}).get("inline_diff") or {})}
        self.line_backgrounds: dict[LineType, str] = {
            "added": blend(background, colors["added"], LINE_OPACITY),
            "removed": blend(background, colors["removed"], LINE_OPACITY),
            "context": almost(background),
        }
        self.char_backgrounds: dict[LineType, str] = {
            "added": blend(background, colors["added"], CHAR_OPACITY),
            "removed": blend(background, colors["removed"], CHAR_OPACITY),
        }
        self.color_of = text_color_getter(view)
        self.marker_colors: dict[LineType, str] = {
            "added": self.color_of("git-savvy.diff markup.inserted.diff"),
            "removed": self.color_of("git-savvy.diff markup.deleted.diff"),
        }
        self.start_batch()

    def start_batch(self) -> None:
        # Later ones are drawn on top
        self.layers: tuple[defaultdict[ColorPair, list[sublime.Region]], ...] = tuple(
            defaultdict(list) for _ in range(3)
        )

    def paint(self, code: CodeHunk, block: sublime.Region) -> None:
        lines_layer, chars_layer, _ = self.layers
        if code.is_new:
            code.is_new = False
            # Not per block, as adjacent regions have a visible seam
            for type_, group in groupby(code.lines, key=line_type):
                if type_ != "context":
                    lines = list(group)
                    region = sublime.Region(lines[0].a, lines[-1].b)
                    lines_layer[self.text_color, self.line_backgrounds[type_]].append(region)

        while code.chunks and compute_chunk_region(code.chunks[0]).a < block.b:
            chunk = code.chunks.pop(0)
            for type_, regions in zip(("removed", "added"), intra_line_diff_for_chunk(chunk)):
                chars_layer[self.text_color, self.char_backgrounds[type_]].extend(regions)
                assign_to_lines(code.changed_chars, chunk, regions)

        lines = code.lines_in(block)
        for source, types in ((code.old, ("removed",)), (code.new, ("added", "context"))):
            for line in lines:
                if (type_ := line_type(line)) in types:
                    self.paint_line(line, type_, source, code)

    def paint_line(self, line: HunkLine, type_: LineType, source: Source, code: CodeHunk) -> None:
        tokens_layer = self.layers[2]
        line_background = self.line_backgrounds[type_]
        content_start = line.a + line.mode_len
        if type_ != "context":
            marker = sublime.Region(line.a, content_start)
            tokens_layer[self.marker_colors[type_], line_background].append(marker)

        start = source.starts.get(line.a)
        content = line.content.rstrip()
        if start is None or not content or len(content) > MAX_LINE_LENGTH or code.syntax == util.file.PLAIN_TEXT:
            return

        self.fill_panel(source, code.syntax)
        delta = content_start - start
        content_region = sublime.Region(content_start, content_start + len(content))
        chars = code.changed_chars.get(line.a, [])
        parts = [(line_background, subtract_regions([content_region], chars))]
        if chars:
            parts.append((self.char_backgrounds[type_], [r.intersection(content_region) for r in chars]))
        for background, regions in parts:
            shifted = [sublime.Region(r.a - delta, r.b - delta) for r in regions if not r.empty()]
            for color, tokens in group_by_text_color(self.panel, shifted, self.color_of).items():
                if color != self.text_color:
                    tokens_layer[color, background].extend(
                        sublime.Region(token.a + delta, token.b + delta) for token in tokens
                    )

    def fill_panel(self, source: Source, syntax: str) -> None:
        if self.panel_source is source:
            return
        if self.panel.settings().get("syntax") != syntax:
            self.panel.assign_syntax(syntax)
        replace_view_content(self.panel, source.text)
        self.panel_source = source

    def draw(self) -> None:
        to_draw = [(pair, regions) for layer in self.layers for pair, regions in layer.items() if regions]
        if not to_draw:
            return

        ensure_rules(self.view, {pair for pair, _ in to_draw})
        keys: list[str] = self.view.settings().get(REGION_KEYS, [])
        for pair, regions in to_draw:
            key = f"git-savvy-diff-syntax-{len(keys)}"
            keys.append(key)
            flags = sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.DRAW_NO_OUTLINE
            self.view.add_regions(key, regions, scope=scope_for(pair), flags=flags)
        self.view.settings().set(REGION_KEYS, keys)
        self.start_batch()


def assign_to_lines(
    by_line: dict[sublime.Point, list[sublime.Region]], lines: Chunk, regions: Sequence[sublime.Region]
) -> None:
    starts = [line.a for line in lines]
    for region in regions:
        for line in lines[max(0, bisect_right(starts, region.a) - 1) :]:
            if line.a >= region.b:
                break
            if not (part := region.intersection(line.region())).empty():
                by_line[line.a].append(part)
