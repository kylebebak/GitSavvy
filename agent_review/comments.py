#!/usr/bin/env python3
"""
Read and answer the review comments a user left in GitSavvy's inline diff.

GitSavvy imports this module, and coding agents run it as a script.  They use
whatever `python3` they find, so only use the standard library and syntax that
works in Python 3.9.
"""

from __future__ import annotations

import argparse
import calendar
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from typing import Any, NamedTuple

VERSION = 1
CONTEXT_LINES = 3
MAX_REPLACED_LINES = 100
KEEP_RESOLVED = 30 * 86400  # [s]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
DETACHED = "(detached HEAD)"

Thread = dict[str, Any]
Git = Callable[..., str]


class CommentsError(Exception):
    pass


class Repo(NamedTuple):
    root: str
    common_dir: str
    branch: str
    commit: str | None


class Location(NamedTuple):
    start: int  # 1-based, inclusive
    end: int
    outdated: bool


# REPOSITORY


def git_in(folder: str) -> Git:
    def git(*args: str) -> str:
        try:
            result = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=True)
        except subprocess.CalledProcessError as e:
            raise CommentsError(e.stderr.strip()) from e
        except FileNotFoundError as e:  # The folder is gone
            raise CommentsError(str(e)) from e
        return result.stdout

    return git


def describe_repo(folder: str) -> Repo:
    git = git_in(folder)
    paths = ("rev-parse", "--path-format=absolute", "--show-toplevel", "--absolute-git-dir", "--git-common-dir")
    commit: str | None
    try:
        # Ask only once, as starting git is slow and we do this each time we draw a diff
        output = git(*paths, "HEAD", "--abbrev-ref=loose", "HEAD")
        root, git_dir, common_dir, commit, branch = output.splitlines()
    except CommentsError:
        # No commits yet
        root, git_dir, common_dir = git(*paths).splitlines()
        commit, branch = None, git("symbolic-ref", "--short", "HEAD").strip()
    if branch == "HEAD":
        branch = branch_of_rebase(git_dir)
    return Repo(root, os.path.realpath(common_dir), branch, commit)


def branch_of_rebase(git_dir: str) -> str:
    # HEAD is detached during a rebase
    for folder in ("rebase-merge", "rebase-apply"):
        try:
            with open(os.path.join(git_dir, folder, "head-name"), encoding="utf-8") as f:
                name = f.read().strip()
        except OSError:
            continue
        if name.startswith("refs/heads/"):
            return name[len("refs/heads/") :]
    return DETACHED


# STORAGE


def comments_dir() -> str:
    # The override is for the tests
    return os.environ.get("GITSAVVY_COMMENTS_DIR") or os.path.expanduser("~/.local/share/gitsavvy/comments")


def store_path(common_dir: str) -> str:
    folder = os.path.dirname(common_dir) if os.path.basename(common_dir) == ".git" else common_dir
    digest = hashlib.sha256(common_dir.encode()).hexdigest()[:8]
    return os.path.join(comments_dir(), f"{os.path.basename(folder)}-{digest}.json")


def load(repo: Repo) -> list[Thread]:
    path = store_path(repo.common_dir)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except ValueError as e:
        raise CommentsError(f"Can't read {path}: {e}") from e
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise CommentsError(f"Can't read {path}: unknown version")
    return data["threads"]


@contextmanager
def update(repo: Repo) -> Generator[list[Thread]]:
    """Yield the threads to change in place, and save them afterwards."""
    path = store_path(repo.common_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        threads = load(repo)
        yield threads
        oldest = time.time() - KEEP_RESOLVED
        threads = [t for t in threads if not t["resolved_at"] or parse_time(t["resolved_at"]) > oldest]
        fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        try:
            with open(fd, "w", encoding="utf-8") as f:
                json.dump({"version": VERSION, "repo": repo.common_dir, "threads": threads}, f, indent=2)
            os.replace(temp_path, path)
        except BaseException:
            os.unlink(temp_path)
            raise


def open_threads(repo: Repo) -> list[Thread]:
    threads = [t for t in load(repo) if t["branch"] == repo.branch and not t["resolved_at"]]
    return sorted(threads, key=lambda t: (t["path"], t["start"]))


def resolved_threads(repo: Repo) -> list[Thread]:
    """Return the resolved threads of the branch, the one resolved last first."""
    threads = [t for t in load(repo) if t["branch"] == repo.branch and t["resolved_at"]]
    return sorted(threads, key=lambda t: t["resolved_at"], reverse=True)


def find_open(threads: list[Thread], thread_id: str) -> Thread:
    for thread in threads:
        if thread["id"] == thread_id and not thread["resolved_at"]:
            return thread
    raise CommentsError(f"No open thread {thread_id}")


def waits_for_agent(thread: Thread) -> bool:
    return thread["messages"][-1]["from"] == "user"


def now() -> str:
    return time.strftime(TIME_FORMAT, time.gmtime())


def parse_time(value: str) -> int:
    return calendar.timegm(time.strptime(value, TIME_FORMAT))


def make_message(from_: str, name: str, body: str) -> dict[str, str]:
    body = body.strip()
    if not body:
        raise CommentsError("The comment is empty")
    return {"from": from_, "name": name, "at": now(), "body": body}


def add_thread(
    repo: Repo,
    path: str,
    side: str,
    lines: list[str],
    start: int,
    end: int,
    message: dict[str, str],
    seen_in: str | None = None,
) -> Thread:
    """
    Comment on the lines `start` to `end` of a file with the content `lines`.

    `seen_in` is the commit the user looked at, if it wasn't the working tree or the index.
    """
    if not 1 <= start <= end <= len(lines):
        raise CommentsError(f"{path} has {len(lines)} lines")
    thread = {
        "id": uuid.uuid4().hex[:6],
        "branch": repo.branch,
        "commit": repo.commit,
        "seen_in": seen_in,
        "path": path,
        "side": side,
        "start": start,
        "end": end,
        "text": lines[start - 1 : end],
        "before": lines[max(0, start - 1 - CONTEXT_LINES) : start - 1],
        "after": lines[end : end + CONTEXT_LINES],
        "resolved_at": None,
        "messages": [message],
    }
    with update(repo) as threads:
        threads.append(thread)
    return thread


def reply(repo: Repo, thread_id: str, message: dict[str, str]) -> Thread:
    with update(repo) as threads:
        thread = find_open(threads, thread_id)
        thread["messages"].append(message)
    return thread


def edit_last_message(repo: Repo, thread_id: str, body: str) -> None:
    with update(repo) as threads:
        thread = find_open(threads, thread_id)
        last = thread["messages"][-1]
        if last["from"] != "user":
            raise CommentsError("Already answered, reply instead")
        thread["messages"][-1] = make_message("user", last["name"], body)


def resolve(repo: Repo, thread_id: str) -> None:
    with update(repo) as threads:
        find_open(threads, thread_id)["resolved_at"] = now()


def reopen(repo: Repo, thread_id: str) -> None:
    with update(repo) as threads:
        for thread in threads:
            if thread["id"] == thread_id:
                thread["resolved_at"] = None


# FINDING THE COMMENTED LINES AGAIN


def split_lines(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def find_text(thread: Thread, lines: list[str]) -> Location | None:
    """Find the unchanged commented lines."""
    text = thread["text"]
    starts = [i for i in range(len(lines) - len(text) + 1) if lines[i] == text[0] and lines[i : i + len(text)] == text]
    if not starts:
        return None

    def score(start: int) -> int:
        return count_above(thread, lines, start) + count_below(thread, lines, start + len(text))

    # Lines like `}` are everywhere, only trust them next to their neighbors
    best = max(starts, key=lambda start: (score(start), -abs(start + 1 - thread["start"])))
    if score(best) or (len(starts) == 1 and any(map(is_distinctive, text))):
        return Location(best + 1, best + len(text), False)
    return None


def locate(thread: Thread, lines: list[str]) -> Location:
    """Find the commented lines, or else the place where they were."""
    found = find_text(thread, lines)
    if found:
        return found

    size = len(thread["text"])
    above = {i: n for i in range(len(lines) + 1) if (n := count_above(thread, lines, i))}
    below = {i: n for i in range(len(lines) + 1) if (n := count_below(thread, lines, i))}

    def distance(start: int) -> int:
        return abs(start + 1 - thread["start"])

    pairs = [(a, b) for a in above for b in below if 0 <= b - a <= size + MAX_REPLACED_LINES]
    if pairs:
        a, b = max(pairs, key=lambda p: (above[p[0]] + below[p[1]], -(p[1] - p[0]), -distance(p[0])))
    elif above:
        a = max(above, key=lambda i: (above[i], -distance(i)))
        b = a + size
    elif below:
        b = max(below, key=lambda i: (below[i], -distance(i - size)))
        a = b - size
    else:
        a = thread["start"] - 1
        b = a + size
    # If nothing replaced the lines, use the line above
    last = max(1, len(lines))
    start = min(max(a + 1, 1), last) if a != b else min(max(a, 1), last)
    return Location(start, min(max(b, start), last), True)


def count_above(thread: Thread, lines: list[str], index: int) -> int:
    """Count the lines above `index` that are the lines above the comment."""
    return count_equal(reversed(thread["before"]), reversed(lines[max(0, index - CONTEXT_LINES) : index]))


def count_below(thread: Thread, lines: list[str], index: int) -> int:
    return count_equal(thread["after"], lines[index : index + CONTEXT_LINES])


def count_equal(expected: Iterable[str], actual: Iterable[str]) -> int:
    count = 0
    distinctive = False
    for a, b in zip(expected, actual):
        if a != b:
            break
        count += 1
        distinctive = distinctive or is_distinctive(a)
    return count if distinctive else 0


def is_distinctive(line: str) -> bool:
    return any(map(str.isalnum, line))


# COMMAND LINE


def read_lines(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            return split_lines(f.read())
    except FileNotFoundError:
        return []


def format_thread(thread: Thread, root: str) -> str:
    lines = read_lines(os.path.join(root, thread["path"]))
    start, end, outdated = locate(thread, lines)
    notes = []
    if not lines:
        notes.append("the file is gone or empty")
    elif thread["side"] == "old":
        notes.append("on removed lines, which were near here")
    elif outdated:
        notes.append("the commented lines have changed since")

    output = [f"## {thread['id']} {thread['path']}:{start}" + (f"-{end}" if end != start else "")]
    if notes:
        output.append(f"({notes[0]})")
    if seen_in := thread.get("seen_in"):  # Older threads don't have it
        output.append(f"(the user commented on this in commit {seen_in})")
    output.append("Commented lines:")
    output += [f"    {line}" for line in thread["text"]]
    for message in thread["messages"]:
        output += ["", f"{message['name']}, {message['at']}:", message["body"]]
    return "\n".join(output)


def command_list(repo: Repo, args: argparse.Namespace) -> str:
    threads = open_threads(repo)
    waiting = [t for t in threads if waits_for_agent(t)]
    summary = f"{len(waiting)} open on branch {repo.branch} waiting for you, {len(threads) - len(waiting)} for the user"
    return "\n\n".join([summary] + [format_thread(t, repo.root) for t in (threads if args.all else waiting)])


def command_reply(repo: Repo, args: argparse.Namespace) -> str:
    reply(repo, args.thread, make_message("agent", args.name, sys.stdin.read()))
    return f"Replied to {args.thread}"


def command_add(repo: Repo, args: argparse.Namespace) -> str:
    path = os.path.realpath(args.path)
    relative_path = os.path.relpath(path, os.path.realpath(repo.root))
    if relative_path.startswith("..") or not os.path.isfile(path):
        raise CommentsError(f"No such file in this repository: {args.path}")
    start, _, end = args.lines.partition("-")
    try:
        first, last = int(start), int(end or start)
    except ValueError:
        raise CommentsError(f"Expected a line or a range like 3-5, not {args.lines}") from None
    message = make_message("agent", args.name, sys.stdin.read())
    thread = add_thread(repo, relative_path, "new", read_lines(path), first, last, message)
    return f"Added {thread['id']}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Read and answer the review comments of the current branch.")
    commands = parser.add_subparsers(required=True, metavar="command")

    list_ = commands.add_parser("list", help="show the open threads waiting for you")
    list_.add_argument("--all", action="store_true", help="include those waiting for the user")
    list_.set_defaults(run=command_list)

    reply_ = commands.add_parser("reply", help="answer a thread, reads the text from stdin")
    reply_.add_argument("thread")
    reply_.set_defaults(run=command_reply)

    add = commands.add_parser("add", help="start a thread, reads the text from stdin")
    add.add_argument("path")
    add.add_argument("lines", help="a line or a range, e.g. 12 or 12-15")
    add.set_defaults(run=command_add)

    for command in (reply_, add):
        command.add_argument("--name", default="agent", help="who is writing")

    args = parser.parse_args()
    try:
        print(args.run(describe_repo(os.getcwd()), args))
    except CommentsError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
