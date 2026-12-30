"""
Color the code in a diff like in a normal file, on a green or red background.

A diff mixes two versions of many files, so its own syntax can't do that.  We
put the old and the new version of each file into hidden views that have the
syntax of the file, and copy the colors from there.

The part on screen is done immediately, the rest in the background.  Until then,
and if we can't load a file, the colors of the diff syntax show.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from itertools import batched, count, groupby
from typing import Literal, NamedTuple

import sublime
from sublime_plugin import EventListener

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
from ..fns import unique
from ..parse_diff import FileHeader, Hunk, HunkLine, SplittedDiff
from ..runtime import AWAIT_UI_THREAD, AWAIT_WORKER, ENSURE_UI_THREAD, HopperR, cooperative_thread_hopper
from ..settings import GitSavvySettings
from ..types import LineNo, ViewId
from ..utils import eat_but_log_errors
from ..view import replace_view_content
from .diff_files import DiffFile, FileLoader, Source, WholeFiles
from .intra_line_colorizer import (
    ADDED_CHAR_SCOPE,
    REMOVED_CHAR_SCOPE,
    Chunk,
    compute_chunk_region,
    compute_intra_line_diffs,
    group_non_context_lines,
    intra_line_diff_for_chunk,
    is_modification_group,
    view_has_changed_factory,
)

__all__ = ("GsRestoreDiffColors",)

type LineType = Literal["added", "removed", "context"]

BLOCK_SIZE = 200  # [lines]
MIN_VIEWPORT = 5000  # [chars] Hidden panels don't have a viewport yet
MAX_LINE_LENGTH = 5000  # [chars] E.g. minified files
DRAW_INTERVAL = 50  # [ms]
FILES_PER_LOAD = 20
REGION_KEYS = "git_savvy.diff_syntax_regions"

PLAIN_CHAR_SCOPES = {"added": ADDED_CHAR_SCOPE, "removed": REMOVED_CHAR_SCOPE}

run_ids = count()
latest_run: dict[ViewId, int] = {}


class Inputs(NamedTuple):
    """Everything the colors depend on.  The text has the hashes of the files, so it stands for them too."""

    change_count: int
    foreground: str
    background: str
    colors: dict[str, dict[str, str]] | None
    max_lines: int | None
    hide_on_minimap: bool

    @classmethod
    def of_view(cls, view: sublime.View) -> Inputs:
        style = view.style()
        settings = GitSavvySettings()
        return cls(
            view.change_count(),
            style["foreground"],
            style["background"],
            settings.get("colors"),
            settings.get("diff_syntax_highlighting_max_lines"),
            bool(settings.get("hide_diff_syntax_highlighting_on_minimap")),
        )


latest_inputs: dict[ViewId, Inputs] = {}


def is_up_to_date(view: sublime.View) -> bool:
    """Return if the diff has the right colors already, or is just getting them."""
    return latest_inputs.get(view.id()) == Inputs.of_view(view)


class GsRestoreDiffColors(EventListener):
    def on_activated(self, view: sublime.View) -> None:
        # The comments view does it itself, as it has the files already
        if has_lost_colors(view) and not view.settings().get("git_savvy.comments_view"):
            highlight_diff(view)

    def on_close(self, view: sublime.View) -> None:
        latest_inputs.pop(view.id(), None)


def has_lost_colors(view: sublime.View) -> bool:
    """Return if we must highlight again.  After a restart, Sublime restores the settings but not the regions."""
    keys = view.settings().get(REGION_KEYS)
    return bool(keys) and not view.get_regions(keys[0])


@eat_but_log_errors()
def highlight_diff(
    view: sublime.View,
    diff_text: str | None = None,
    offset: int = 0,
    whole_files: WholeFiles | None = None,
    blocking: bool = True,
) -> None:
    """Highlight the diff in `view`.  Loads the files from git if `whole_files` is not given.

    By default we block until the part on screen is highlighted, so it doesn't
    flicker.  That's for most diffs less than 100ms.
    """
    diff = SplittedDiff.from_view(view) if diff_text is None else SplittedDiff.from_string(diff_text, offset)
    _highlight_diff(view, diff, whole_files, blocking)


@cooperative_thread_hopper
def _highlight_diff(view: sublime.View, diff: SplittedDiff, whole_files: WholeFiles | None, blocking: bool) -> HopperR:
    view_has_changed = view_has_changed_factory(view)
    yield ENSURE_UI_THREAD
    if view_has_changed():
        return

    run_id = latest_run[view.id()] = next(run_ids)
    inputs = latest_inputs[view.id()] = Inputs.of_view(view)

    def is_outdated() -> bool:
        return view_has_changed() or latest_run.get(view.id()) != run_id

    erase_regions(view)
    max_lines = GitSavvySettings().get("diff_syntax_highlighting_max_lines")
    if max_lines is not None and sum(len(hunk.content().text.splitlines()) for hunk in diff.hunks) > max_lines:
        del latest_run[view.id()]
        compute_intra_line_diffs(view, diff, lambda: latest_inputs.get(view.id()) is not inputs)
        return

    window = view.window() or sublime.active_window()
    # Separate ones, as we switch between the versions within each hunk
    panel_names = {side: f"git-savvy-diff-syntax-{run_id}-{side}" for side in ("old", "new")}
    panels = {side: window.create_output_panel(name, unlisted=True) for side, name in panel_names.items()}
    for panel in panels.values():
        # Otherwise Sublime changes the text we put in, and all colors shift
        panel.settings().set("translate_tabs_to_spaces", False)
    try:
        painter = Painter(view, panels["old"], panels["new"])
        loader = FileLoader(view, whole_files)
        visible = view.visible_region()
        viewport = sublime.Region(visible.a, max(visible.b, visible.a + MIN_VIEWPORT))
        visible_hunks: list[CodeHunk] = []
        others: defaultdict[FileHeader | None, list[Hunk]] = defaultdict(list)
        files: dict[FileHeader | None, DiffFile] = {}
        for hunk in diff.hunks:
            header = diff.head_for_pt(hunk.a)
            if blocking and viewport.intersects(hunk.region()):
                file = files.setdefault(header, DiffFile(header))
                visible_hunks.append(CodeHunk(file, hunk))
            else:
                others[header].append(hunk)

        load_files(loader, visible_hunks)
        pending: list[tuple[CodeHunk, sublime.Region]] = []
        for code in visible_hunks:
            for block in code.blocks():
                if viewport.intersects(block):
                    painter.paint(code, block)
                else:
                    pending.append((code, block))
        painter.draw()

        timer = yield AWAIT_WORKER

        def distance(hunks: list[Hunk]) -> int:
            return min(max(hunk.a - viewport.b, viewport.a - hunk.b) for hunk in hunks)

        def remaining_blocks() -> Iterator[tuple[CodeHunk, sublime.Region]]:
            yield from pending
            by_distance = sorted(others.items(), key=lambda item: distance(item[1]))
            for batch in batched(by_distance, FILES_PER_LOAD):
                code_hunks = []
                for header, hunks in batch:
                    file = files.get(header) or DiffFile(header)
                    code_hunks += [CodeHunk(file, hunk) for hunk in hunks]
                load_files(loader, code_hunks)
                for code in code_hunks:
                    for block in code.blocks():
                        yield code, block

        for code, block in remaining_blocks():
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
        for name in panel_names.values():
            window.destroy_output_panel(name)
        if latest_run.get(view.id()) == run_id:
            del latest_run[view.id()]


def erase_regions(view: sublime.View) -> None:
    for key in view.settings().get(REGION_KEYS, []):
        view.erase_regions(key)
    view.settings().erase(REGION_KEYS)
    # Drawn if the previous diff was over the limit
    view.erase_regions("git-savvy-added-bold")
    view.erase_regions("git-savvy-removed-bold")


def line_type(line: HunkLine) -> LineType:
    return "removed" if line.is_from_line() else "added" if line.is_to_line() else "context"


def load_files(loader: FileLoader, hunks: Iterable[CodeHunk]) -> None:
    hunks = list(hunks)
    loader.load(unique(code.file for code in hunks if not code.starts_at_top))
    for code in hunks:
        code.find_sources()


class CodeHunk:
    def __init__(self, file: DiffFile, hunk: Hunk) -> None:
        self.file = file
        self.lines = [line for line in hunk.content().lines() if not line.is_no_newline_marker()]
        self.chunks: list[Chunk] = list(filter(is_modification_group, group_non_context_lines(hunk)))
        self.changed_chars: dict[sublime.Point, list[sublime.Region]] = defaultdict(list)
        self.is_new = True

        metadata = hunk.header().safely_parse_metadata()
        self.first_line_old, self.first_line_new = metadata[0][0], metadata[-1][0]
        self.is_combined = len(metadata) > 2
        # Nothing above it, so the code in the hunk suffices.  E.g. new and deleted files.
        self.starts_at_top = all(start <= 1 for start, _ in metadata)
        self.can_highlight = False
        self.sources: dict[LineType, Source] = {}
        self.starts: dict[sublime.Point, sublime.Point] = {}
        """Where the lines start in their source, by their position in the diff"""

    def find_sources(self) -> None:
        if self.file.syntax == util.file.PLAIN_TEXT:
            self.can_highlight = True
            return

        old_lines = [line for line in self.lines if line_type(line) != "added"]
        new_lines = [line for line in self.lines if line_type(line) != "removed"]
        if self.starts_at_top:
            old, new = (Source("".join(line.content for line in lines)) for lines in (old_lines, new_lines))
            self.first_line_old = self.first_line_new = 1
        else:
            old, new = self.file.old, self.file.new

        ok = self.add_source(new, new_lines, self.first_line_new, ("added", "context"))
        if self.is_combined:
            # These have multiple old versions, just leave the removed lines without syntax colors
            self.can_highlight = ok
        else:
            self.can_highlight = self.add_source(old, old_lines, self.first_line_old, ("removed",)) and ok

    def add_source(
        self, source: Source | None, lines: list[HunkLine], first_line: LineNo, types: tuple[LineType, ...]
    ) -> bool:
        lines_ = [(n, line) for n, line in enumerate(lines, first_line) if line_type(line) in types]
        if not lines_:
            return True
        # E.g. the file on disk has changed since
        if not source or not all(source.matches(line, n) for n, line in lines_):
            return False
        self.starts.update((line.a, source.starts[n - 1]) for n, line in lines_)
        self.sources.update(dict.fromkeys(types, source))
        return True

    def blocks(self) -> Iterator[sublime.Region]:
        for i in range(0, len(self.lines), BLOCK_SIZE):
            lines = self.lines[i : i + BLOCK_SIZE]
            yield sublime.Region(lines[0].a, lines[-1].b)

    def lines_in(self, block: sublime.Region) -> list[HunkLine]:
        return [line for line in self.lines if block.a <= line.a < block.b]


class Painter:
    def __init__(self, view: sublime.View, old_panel: sublime.View, new_panel: sublime.View) -> None:
        self.view = view
        self.panels: dict[LineType, sublime.View] = {"removed": old_panel, "added": new_panel, "context": new_panel}
        self.panel_sources: dict[sublime.View, Source] = {}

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
        self.plain_chars: dict[LineType, list[sublime.Region]] = {"added": [], "removed": []}

    def paint(self, code: CodeHunk, block: sublime.Region) -> None:
        lines_layer, chars_layer, _ = self.layers
        if code.is_new and code.can_highlight:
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
                if not code.can_highlight:
                    self.plain_chars[type_].extend(regions)
                    continue
                chars_layer[self.text_color, self.char_backgrounds[type_]].extend(regions)
                assign_to_lines(code.changed_chars, chunk, regions)

        if code.can_highlight:
            for line in code.lines_in(block):
                self.paint_line(line, line_type(line), code)

    def paint_line(self, line: HunkLine, type_: LineType, code: CodeHunk) -> None:
        tokens_layer = self.layers[2]
        line_background = self.line_backgrounds[type_]
        content_start = line.a + line.mode_len
        if type_ != "context":
            marker = sublime.Region(line.a, content_start)
            tokens_layer[self.marker_colors[type_], line_background].append(marker)

        source = code.sources.get(type_)
        start = code.starts.get(line.a)
        content = line.content.rstrip()
        if source is None or start is None or not content or len(content) > MAX_LINE_LENGTH:
            return

        panel = self.panels[type_]
        self.fill_panel(panel, source, code.file.syntax)
        delta = content_start - start
        content_region = sublime.Region(content_start, content_start + len(content))
        chars = code.changed_chars.get(line.a, [])
        parts = [(line_background, subtract_regions([content_region], chars))]
        if chars:
            parts.append((self.char_backgrounds[type_], [r.intersection(content_region) for r in chars]))
        for background, regions in parts:
            shifted = [sublime.Region(r.a - delta, r.b - delta) for r in regions if not r.empty()]
            for color, tokens in group_by_text_color(panel, shifted, self.color_of).items():
                if color != self.text_color:
                    tokens_layer[color, background].extend(
                        sublime.Region(token.a + delta, token.b + delta) for token in tokens
                    )

    def fill_panel(self, panel: sublime.View, source: Source, syntax: str) -> None:
        if self.panel_sources.get(panel) is source:
            return
        if panel.settings().get("syntax") != syntax:
            panel.assign_syntax(syntax)
        replace_view_content(panel, source.text)
        self.panel_sources[panel] = source

    def draw(self) -> None:
        pairs = {pair for layer in self.layers for pair, regions in layer.items() if regions}
        flags = sublime.RegionFlags.NO_UNDO | sublime.RegionFlags.DRAW_NO_OUTLINE
        token_flags = flags
        if GitSavvySettings().get("hide_diff_syntax_highlighting_on_minimap"):
            token_flags |= sublime.RegionFlags.HIDE_ON_MINIMAP
        to_draw = [
            (scope_for(pair), regions, layer_flags)
            for layer, layer_flags in zip(self.layers, (flags, flags, token_flags))
            for pair, regions in layer.items()
            if regions
        ]
        to_draw += [
            (PLAIN_CHAR_SCOPES[type_], regions, flags) for type_, regions in self.plain_chars.items() if regions
        ]
        if not to_draw:
            return

        ensure_rules(self.view, pairs)
        keys: list[str] = self.view.settings().get(REGION_KEYS, [])
        for scope, regions, region_flags in to_draw:
            key = f"git-savvy-diff-syntax-{len(keys)}"
            keys.append(key)
            self.view.add_regions(key, regions, scope=scope, flags=region_flags)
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
