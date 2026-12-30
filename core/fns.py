from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from itertools import accumulate as accumulate_
from itertools import chain, islice, tee
from typing import Any

NOT_SET: Any = object()
flatten = chain.from_iterable


def filter_[T](iterable: Iterable[T | None]) -> Iterator[T]:
    return filter(None, iterable)


def consume(it: Iterable) -> None:
    deque(it, 0)


def maybe[T](fn: Callable[[], T]) -> T | None:
    try:
        return fn()
    except Exception:
        return None


def accumulate(iterable: Iterable[int], initial: int | None = None) -> Iterable[int]:
    if initial is None:
        return accumulate_(iterable)
    else:
        return accumulate_(chain([initial], iterable))


def pairwise[T](iterable: Iterable[T]) -> Iterable[tuple[T, T]]:
    "s -> (s0,s1), (s1,s2), (s2, s3), ..."
    a, b = tee(iterable)
    next(b, None)
    return zip(a, b)


def unique[T](iterable: Iterable[T]) -> Iterator[T]:
    seen: set[T] = set()
    for item in iterable:
        if item in seen:
            continue
        seen.add(item)
        yield item


def peek[T](iterable: Iterable[T]) -> tuple[T, Iterable[T]]:
    it = iter(iterable)
    head = next(it)
    return head, chain([head], it)


def drop[T](n: int, iterable: Iterable[T]) -> Iterator[T]:
    return islice(iterable, n, None)


def head[T](iterable: Iterable[T]) -> list[T]:
    return take(1, iterable)


def tail[T](iterable: Iterable[T]) -> Iterator[T]:
    return drop(1, iterable)


def last[T](iterable: Iterable[T], default: T | None = NOT_SET) -> T | None:
    try:
        return deque(iterable, 1)[0]
    except IndexError:
        if default is NOT_SET:
            raise
        return default


# Below functions taken from https://github.com/erikrose/more-itertools
# Copyright (c) 2012 Erik Rose


def take[T](n: int, iterable: Iterable[T]) -> list[T]:
    """Return first *n* items of the iterable as a list.
        >>> take(3, range(10))
        [0, 1, 2]
    If there are fewer than *n* items in the iterable, all of them are
    returned.
        >>> take(10, range(3))
        [0, 1, 2]
    """
    return list(islice(iterable, n))


def partition[T](pred: Callable[[T], bool] | None, iterable: Iterable[T]) -> tuple[Iterator[T], Iterator[T]]:
    """
    Returns a 2-tuple of iterables derived from the input iterable.
    The first yields the items that have ``pred(item) == False``.
    The second yields the items that have ``pred(item) == True``.

        >>> is_odd = lambda x: x % 2 != 0
        >>> iterable = range(10)
        >>> even_items, odd_items = partition(is_odd, iterable)
        >>> list(even_items), list(odd_items)
        ([0, 2, 4, 6, 8], [1, 3, 5, 7, 9])

    If *pred* is None, :func:`bool` is used.

        >>> iterable = [0, 1, False, True, '', ' ']
        >>> false_items, true_items = partition(None, iterable)
        >>> list(false_items), list(true_items)
        ([0, False, ''], [1, True, ' '])

    """
    if pred is None:
        pred = bool

    evaluations = ((pred(x), x) for x in iterable)
    t1, t2 = tee(evaluations)
    return (
        (x for (cond, x) in t1 if not cond),
        (x for (cond, x) in t2 if cond),
    )
