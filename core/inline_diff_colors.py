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
import re

import sublime

from GitSavvy.common import util

from typing import Dict, Iterable, List, Set, Tuple


ColorPair = Tuple[str, str]
RULES_FOLDER = os.path.join("User", "GitSavvy")
SCOPE_TEMPLATE = "git-savvy.colors.fg-{}.bg-{}"
SCOPE_RE = re.compile(r"fg-([0-9a-f]{6})\.bg-([0-9a-f]{6})$")


def blend(background: str, color: str, opacity: float) -> str:
    return "#" + "".join(
        "{:02x}".format(round(b * (1 - opacity) + c * opacity))
        for b, c in zip(_rgb(background), _rgb(color))
    )


def _rgb(color: str) -> List[int]:
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def scope_for(pair: ColorPair) -> str:
    foreground, background = pair
    return SCOPE_TEMPLATE.format(foreground[1:].lower(), background[1:].lower())


def group_by_text_color(
    view: sublime.View, regions: Iterable[sublime.Region]
) -> Dict[str, List[sublime.Region]]:
    groups: Dict[str, List[sublime.Region]] = {}
    colors: Dict[str, str] = {}
    for region in regions:
        for token, scope in view.extract_tokens_with_scopes(region):
            token = token.intersection(region)
            if token.empty():
                continue
            if scope not in colors:
                colors[scope] = view.style_for_scope(scope)["foreground"][:7]
            group = groups.setdefault(colors[scope], [])
            if group and group[-1].b == token.a:
                group[-1] = sublime.Region(group[-1].a, token.b)
            else:
                group.append(token)
    return groups


def ensure_rules(view: sublime.View, pairs: Iterable[ColorPair]) -> None:
    """Add rules for `pairs` to the color scheme of the view, if missing."""
    missing = {
        pair for pair in pairs
        if view.style_for_scope(scope_for(pair)).get("background") != pair[1]
    }
    if not missing:
        return

    for name in _color_scheme_names(view):
        path = os.path.join(sublime.packages_path(), RULES_FOLDER, name)
        pairs_on_disk = _read_pairs(path)
        if missing <= pairs_on_disk:
            continue
        rules = [
            {"scope": scope_for(pair), "foreground": pair[0], "background": pair[1]}
            for pair in sorted(missing | pairs_on_disk)
        ]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with util.file.safe_open(path, "w", encoding="utf-8") as f:
            f.write(sublime.encode_value({"rules": rules}, pretty=True))


def _color_scheme_names(view: sublime.View) -> Set[str]:
    settings = view.settings()
    color_scheme = settings.get("color_scheme")
    color_schemes = (
        [settings.get("light_color_scheme"), settings.get("dark_color_scheme")]
        if color_scheme == "auto" else
        [color_scheme]
    )
    return {
        os.path.splitext(os.path.basename(name))[0] + ".sublime-color-scheme"
        for name in color_schemes
        if name
    }


def _read_pairs(path: str) -> Set[ColorPair]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            rules = sublime.decode_value(f.read())["rules"]
    except (OSError, ValueError, KeyError, TypeError):
        return set()
    return {
        ("#" + match.group(1), "#" + match.group(2))
        for rule in rules
        if (match := SCOPE_RE.search(rule.get("scope", "")))
    }
