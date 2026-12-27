"""
GitHub methods that are functionally separate from anything Sublime-related.
"""

from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from typing import NamedTuple
from webbrowser import open as open_in_browser

from ..core.settings import GitSavvySettings
from ..core.utils import STARTUPINFO


class GitHubRepo(NamedTuple):
    url: str
    fqdn: str
    owner: str
    repo: str
    token: str | None


@lru_cache(maxsize=128)
def remote_to_url(remote_url: str) -> str:
    """
    Parse out a Github HTTP URL from a remote URI:

    r1 = remote_to_url("git://github.com/timbrel/GitSavvy.git")
    assert r1 == "https://github.com/timbrel/GitSavvy"

    r2 = remote_to_url("git@github.com:timbrel/GitSavvy.git")
    assert r2 == "https://github.com/timbrel/GitSavvy"

    r3 = remote_to_url("https://github.com/timbrel/GitSavvy.git")
    assert r3 == "https://github.com/timbrel/GitSavvy"
    """

    if remote_url.endswith(".git"):
        remote_url = remote_url[:-4]

    if remote_url.startswith("git://"):
        return remote_url.replace("git://", "https://")
    if remote_url.startswith("http"):
        return remote_url
    if url := _transform_ssh_remote_to_https(remote_url):
        return url

    raise ValueError(f'Cannot parse remote "{remote_url}" and transform to url')


def parse_remote(remote_url: str) -> GitHubRepo:
    """
    Given a line of output from `git remote -v`, parse the string and return
    an object with original url, FQDN, owner, repo, and the token to use for
    this particular FQDN (if available).
    """
    url = remote_to_url(remote_url)

    match = re.match(r"https?://([a-zA-Z-\.0-9]+)/([a-zA-Z-\._0-9]+)/([a-zA-Z-\._0-9]+)/?", url)
    if not match:
        raise ValueError(f"Invalid github url: {url}")

    fqdn, owner, repo = match.groups()
    token = GitSavvySettings().get("api_tokens", {}).get(fqdn) or os.environ.get("GITHUB_TOKEN")
    return GitHubRepo(url, fqdn, owner, repo, token)


def _transform_ssh_remote_to_https(remote_url: str) -> str | None:
    match = re.match(r"^ssh://(?:[^@/]+@)?(?P<host>[^/]+)/(?P<path>.+)$", remote_url)
    if not match:
        if "://" in remote_url:
            return None
        match = re.match(r"^(?:[^@/:]+@)?(?P<host>[^:]+):(?P<path>.+)$", remote_url)
        if not match:
            return None

    host, path = match.group("host"), match.group("path").lstrip("/")
    if "/" not in path:
        return None

    return f"https://{_resolve_ssh_hostname(host)}/{path}"


@lru_cache(maxsize=128)
def _resolve_ssh_hostname(hostname: str) -> str:
    return _read_ssh_config_hostname(hostname) or hostname


def _read_ssh_config_hostname(hostname: str) -> str | None:
    try:
        output = subprocess.check_output(
            ["ssh", "-G", hostname],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
            startupinfo=STARTUPINFO,
        )
    except OSError, subprocess.SubprocessError:
        return None

    for line in output.splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            continue

        key, value = parts
        if key.lower() == "hostname" and value:
            return value.strip()

    return None


def construct_github_file_url(rel_path, remote_url, commit_hash, start_line=None, end_line=None) -> str:
    """
    Open the URL corresponding to the provided `rel_path` on `remote_url`.
    """
    github_repo = parse_remote(remote_url)
    line_numbers = f"#L{start_line}-L{end_line}" if start_line is not None else ""

    return f"{github_repo.url}/blob/{commit_hash}/{rel_path}{line_numbers}"


def open_repo(remote_url):
    """
    Open the GitHub repo in a new browser window, given the specified remote url.
    """
    github_repo = parse_remote(remote_url)
    open_in_browser(github_repo.url)


def open_issues(remote_url):
    """
    Open the GitHub issues in a new browser window, given the specified remote url.
    """
    github_repo = parse_remote(remote_url)
    open_in_browser(f"{github_repo.url}/issues")
