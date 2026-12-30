from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

import sublime

T = TypeVar("T")
P = ParamSpec("P")


def destructive(description: str) -> Callable[[Callable[P, T]], Callable[P, T | None]]:
    def decorator(fn: Callable[P, T]) -> Callable[P, T | None]:
        @wraps(fn)
        def wrapped_fn(*args: P.args, **kwargs: P.kwargs) -> T | None:
            message = (
                f"You are about to {description}.  This is a destructive action.  \n\nAre you SURE you want to do this?"
            )
            if not sublime.ok_cancel_dialog(message):
                return None

            return fn(*args, **kwargs)

        return wrapped_fn

    return decorator
