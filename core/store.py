from __future__ import annotations

import threading
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from collections.abc import Set as AbstractSet
from functools import partial
from typing import TYPE_CHECKING, TypedDict

from .utils import eat_but_log_errors

if TYPE_CHECKING:
    from GitSavvy.core.git_mixins.active_branch import Commit
    from GitSavvy.core.git_mixins.branches import Branch
    from GitSavvy.core.git_mixins.stash import Stash
    from GitSavvy.core.git_mixins.status import HeadState, WorkingDirState
    from GitSavvy.core.git_mixins.tags import TagList
    from GitSavvy.core.git_mixins.worktrees import Worktree

    class RepoStore(TypedDict, total=False):
        status: WorkingDirState
        head: HeadState
        long_status: str
        short_status: str
        branches: list[Branch]
        remotes: dict[str, str]
        worktrees: list[Worktree]
        remotes_with_no_tags_set: set[str]
        local_tags: TagList
        last_branches: deque[str | None]
        last_branch_used_to_pull_from: str | None
        last_branch_used_to_rebase_from: str | None
        last_remote_used: str | None
        last_remote_used_for_push: str | None
        last_remote_used_with_option_all: str | None
        last_reset_mode_used: str | None
        short_hash_length: int
        skipped_files: list[str]
        slow_repo: bool
        stashes: list[Stash]
        recent_commits: list[Commit]
        descriptions: dict[str, str]
        default_graph_options: dict[str, str]
    RepoPath = str
    SubscriberKey = str
    Keys = AbstractSet[str]


def initial_state() -> RepoStore:
    return {
        "last_branches": deque([None] * 2, 2),
    }


state: defaultdict[RepoPath, RepoStore] = defaultdict(initial_state)
subscribers: dict[SubscriberKey, tuple[RepoPath, Keys, Callable]] = {}

lock = threading.Lock()


def update_state(repo_path: RepoPath, partial_state: RepoStore) -> None:
    with lock:
        state[repo_path].update(partial_state)
    notify_all(repo_path, partial_state.keys(), state[repo_path])


def notify_all(repo_path: RepoPath, updated_keys: Keys, current_state: RepoStore) -> None:
    for (subscribed_repo_path, keys, fn) in subscribers.values():
        if (
            subscribed_repo_path in {repo_path, "*"}
            and updated_keys & keys
        ):
            with eat_but_log_errors():
                fn(repo_path, current_state)


def current_state(repo_path: RepoPath) -> RepoStore:
    return state[repo_path]


def subscribe(repo_path: RepoPath, keys: Keys, fn: Callable) -> Callable[[], None]:
    key = uuid.uuid4().hex
    subscribers[key] = (repo_path, keys, fn)
    return partial(_unsubscribe, key)


def _unsubscribe(key: SubscriberKey) -> None:
    subscribers.pop(key, None)
