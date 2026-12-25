from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

import sublime

from ...core.settings import GitSavvySettings

T = TypeVar("T")
P = ParamSpec("P")


def destructive(description: str) -> Callable[[Callable[P, T]], Callable[P, T | None]]:
    def decorator(fn: Callable[P, T]) -> Callable[P, T | None]:
        @wraps(fn)
        def wrapped_fn(*args: P.args, **kwargs: P.kwargs) -> T | None:
            if GitSavvySettings().get("prompt_before_destructive_action"):
                message = (
                    f"You are about to {description}.  "
                    "This is a destructive action.  \n\n"
                    "Are you SURE you want to do this?  \n\n"
                    "(you can disable this prompt in "
                    "GitSavvy settings)"
                )
                if not sublime.ok_cancel_dialog(message):
                    return None

            return fn(*args, **kwargs)

        return wrapped_fn

    return decorator
