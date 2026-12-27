"""
Load the files of a diff.

A diff only has parts of a file, but e.g. to know if a line is within a
docstring you need everything above it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from itertools import accumulate

import sublime

from ...common import util
from ..exceptions import GitSavvyError
from ..git_command import GitCommand
from ..parse_diff import FileHeader, HunkLine
from ..types import LineNo

type WholeFiles = Mapping[str, tuple[str, str]]
"""The old and new content by file name"""

MAX_FILE_SIZE = 1_000_000  # [bytes]
INDEX_RE = re.compile(r"^index ([0-9a-f,]+)\.\.([0-9a-f]+)", re.M)


class Source:
    """One version of a file, or a part of it."""

    def __init__(self, text: str) -> None:
        self.text = text.replace("\r\n", "\n")
        self.starts = list(accumulate((len(line) + 1 for line in self.text.split("\n")), initial=0))

    def matches(self, line: HunkLine, line_no: LineNo) -> bool:
        return line_no <= len(self.starts) and self.text.startswith(
            line.content.rstrip("\r\n"), self.starts[line_no - 1]
        )


class DiffFile:
    def __init__(self, header: FileHeader | None) -> None:
        self.name = header.filename() if header else None
        self.syntax = util.file.get_syntax_for_file(self.name) if self.name else util.file.PLAIN_TEXT
        self.old: Source | None = None
        self.new: Source | None = None
        self.is_loaded = self.syntax == util.file.PLAIN_TEXT

        match = INDEX_RE.search(header.text) if header else None
        self.old_id, self.new_id = match.groups() if match else ("", "")


class FileLoader(GitCommand):
    def __init__(self, view: sublime.View, whole_files: WholeFiles | None) -> None:
        self.view = view
        self.whole_files = whole_files
        self.root: str | None = view.settings().get("git_savvy.repo_path")

    def load(self, files: Iterable[DiffFile]) -> None:
        files = [file for file in files if not file.is_loaded]
        for file in files:
            file.is_loaded = True
        if self.whole_files is not None:
            for file in files:
                if file.name and file.name in self.whole_files:
                    file.old, file.new = map(Source, self.whole_files[file.name])
            return

        if not self.root or not files:
            return
        try:
            blobs = self.read_blobs({id for file in files for id in (file.old_id, file.new_id) if id.strip("0")})
        except GitSavvyError, OSError:
            blobs = {}
        for file in files:
            file.old = blobs.get(file.old_id) or self.read_from_disk(file)
            file.new = blobs.get(file.new_id) or self.read_from_disk(file)

    def read_blobs(self, ids: set[str]) -> dict[str, Source]:
        # Combined diffs have multiple old versions, e.g. "abc,def"
        names = [id for id in ids if "," not in id]
        if not names:
            return {}

        blobs = {}
        # One process for the sizes and the contents, as starting git is the slow part.
        # `FILES_PER_LOAD` ensures that the requests fit into the buffer of the pipe.
        proc = self.git(
            "cat-file", "--batch-command", working_dir=self.root, show_panel_on_error=False, just_the_proc=True
        )
        with proc:
            sizes = {}
            proc.stdin.write("".join(f"info {name}\n" for name in names).encode())
            proc.stdin.flush()
            for name in names:
                # <id> blob <size>, or e.g. <name> missing
                match = re.search(rb" blob (\d+)$", proc.stdout.readline())
                if match and int(match.group(1)) <= MAX_FILE_SIZE:
                    sizes[name] = int(match.group(1))

            proc.stdin.write("".join(f"contents {name}\n" for name in sizes).encode())
            proc.stdin.close()
            for name, size in sizes.items():
                proc.stdout.readline()
                blobs[name] = Source(self.lax_decode(proc.stdout.read(size)))
                proc.stdout.readline()
        return blobs

    def read_from_disk(self, file: DiffFile) -> Source | None:
        """Unstaged versions are not in git yet.  Consumers must check that the lines match."""
        assert self.root and file.name
        path = os.path.join(self.root, file.name)
        try:
            if os.path.getsize(path) > MAX_FILE_SIZE:
                return None
            with open(path, "rb") as f:
                return Source(self.lax_decode(f.read()))
        except OSError:
            return None
