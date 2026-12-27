"""
Draw text on a colored background without losing its syntax colors.

Sublime paints a filled region's text in a single color, taken from the scope
of the region.  To keep the syntax colors we add one set of regions per text
color.  Each needs a color scheme rule which pairs that text color with the
background.

Sublime merges color schemes of the same name across packages, so we only write
a file with our additional rules, and don't have to switch the color scheme of
the view.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from functools import lru_cache

import sublime

from GitSavvy.common import util

ColorPair = tuple[str, str]
Style = dict[str, str]
DEFAULT_COLORS = {"added": "#2ec85a", "removed": "#f03c46", "staged": "#3c8cf0"}
LINE_OPACITY = 0.22
CHAR_OPACITY = 0.42
RULES_FOLDER = os.path.join("User", "GitSavvy")
SCOPE_TEMPLATE = "git-savvy.colors.fg-{}.bg-{}"


def blend(background: str, color: str, opacity: float) -> str:
    return "#" + "".join(f"{round(b * (1 - opacity) + c * opacity):02x}" for b, c in zip(_rgb(background), _rgb(color)))


def almost(color: str) -> str:
    """Return a color that looks the same.

    Sublime inverts the text if a region has exactly the background of the view.
    """
    red = _rgb(color)[0]
    return f"#{red - 1 if red == 255 else red + 1:02x}{color[3:]}"


def _rgb(color: str) -> list[int]:
    return [int(color[i : i + 2], 16) for i in (1, 3, 5)]


def scope_for(pair: ColorPair) -> str:
    foreground, background = pair
    return SCOPE_TEMPLATE.format(foreground[1:].lower(), background[1:].lower())


def text_color_getter(view: sublime.View) -> Callable[[str], str]:
    return lru_cache(maxsize=None)(lambda scope: view.style_for_scope(scope)["foreground"][:7])


def group_by_text_color(
    view: sublime.View, regions: Iterable[sublime.Region], color_of: Callable[[str], str]
) -> dict[str, list[sublime.Region]]:
    groups: dict[str, list[sublime.Region]] = {}
    for region in regions:
        for token, scope in view.extract_tokens_with_scopes(region):
            token = token.intersection(region)
            if token.empty():
                continue
            group = groups.setdefault(color_of(scope), [])
            if group and group[-1].b == token.a:
                group[-1] = sublime.Region(group[-1].a, token.b)
            else:
                group.append(token)
    return groups


def subtract_regions(regions: Iterable[sublime.Region], holes: list[sublime.Region]) -> list[sublime.Region]:
    """Return `regions` without the parts covered by `holes`, both sorted."""
    rv = []
    for region in regions:
        start = region.a
        for hole in holes:
            if hole.b <= start or hole.a >= region.b:
                continue
            if hole.a > start:
                rv.append(sublime.Region(start, hole.a))
            start = hole.b
        if start < region.b:
            rv.append(sublime.Region(start, region.b))
    return rv


def ensure_rules(view: sublime.View, pairs: Iterable[ColorPair]) -> None:
    """Add rules for `pairs` to the color scheme of the view, if missing."""
    missing = {pair for pair in pairs if view.style_for_scope(scope_for(pair)).get("background") != pair[1]}
    if missing:
        add_rules(view, {scope_for(pair): {"foreground": pair[0], "background": pair[1]} for pair in missing})


def add_rules(view: sublime.View, rules: dict[str, Style]) -> None:
    """Add rules, by scope, to the color scheme of the view."""
    for name in _color_scheme_names(view):
        path = os.path.join(sublime.packages_path(), RULES_FOLDER, name)
        rules_on_disk = _read_rules(path)
        merged = {**rules_on_disk, **rules}
        if merged == rules_on_disk:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with util.file.safe_open(path, "w", encoding="utf-8") as f:
            content = {"rules": [{"scope": scope, **style} for scope, style in sorted(merged.items())]}
            f.write(sublime.encode_value(content, pretty=True))


def _color_scheme_names(view: sublime.View) -> set[str]:
    settings = view.settings()
    color_scheme = settings.get("color_scheme")
    color_schemes = (
        [settings.get("light_color_scheme"), settings.get("dark_color_scheme")]
        if color_scheme == "auto"
        else [color_scheme]
    )
    return {os.path.splitext(os.path.basename(name))[0] + ".sublime-color-scheme" for name in color_schemes if name}


def _read_rules(path: str) -> dict[str, Style]:
    try:
        with open(path, encoding="utf-8") as f:
            rules = sublime.decode_value(f.read())["rules"]
            return {rule.pop("scope"): rule for rule in rules}
    except OSError, ValueError, KeyError, TypeError:
        return {}
