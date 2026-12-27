from __future__ import annotations

import os
from contextlib import contextmanager

import sublime

from GitSavvy.core.fns import maybe

PLAIN_TEXT = "Packages/Text/Plain text.tmLanguage"
syntax_file_map: dict[str, str] = {}


def guess_syntax_for_file(window: sublime.Window, filename: str) -> str:
    view = window.find_open_file(filename)
    if view:
        syntax = view.settings().get("syntax")
        remember_syntax_choice(filename, syntax)
        return syntax
    return get_syntax_for_file(filename)


def remember_syntax_choice(filename: str, syntax: str) -> None:
    syntax_file_map[get_file_extension(filename) or filename] = syntax


def get_syntax_for_file(filename: str, default: str = PLAIN_TEXT) -> str:
    return (
        syntax_file_map.get(filename)
        or syntax_file_map.get(get_file_extension(filename))
        or maybe(lambda: sublime.find_syntax_for_file(filename).path)  # ty: ignore[missing-union-attribute]
        or default
    )


def get_file_extension(filename: str) -> str:
    return os.path.splitext(filename)[1][1:]


@contextmanager
def safe_open(filename, mode, *args, **kwargs):
    try:
        with open(filename, mode, *args, **kwargs) as file:
            yield file
    except PermissionError as e:
        sublime.ok_cancel_dialog(f"GitSavvy could not access file: \n{e}")
        raise e
    except OSError as e:
        sublime.ok_cancel_dialog(f"GitSavvy encountered an OS error: \n{e}")
        raise e
