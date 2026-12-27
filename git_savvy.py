import sublime

from .common.commands import *
from .common.global_events import *
from .common.ui import *
from .core.commands import *
from .core.interfaces import *
from .core.runtime import *
from .core.settings import *
from .github.commands import *


def plugin_loaded():
    from .common import util
    from .core import runtime

    runtime.determine_thread_names()

    # Ensure all interfaces are ready.
    sublime.set_timeout_async(lambda: util.view.refresh_gitsavvy(sublime.active_window().active_view()))
