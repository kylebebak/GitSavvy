import sys

from . import actions, dates, debug, diff_string, file, log, reload, view
from .parse_diff import parse_diff

super_key = "super" if sys.platform == "darwin" else "ctrl"
