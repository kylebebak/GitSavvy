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

    try:
        import package_control.events
    except ImportError:
        pass
    else:
        if package_control.events.install("GitSavvy") or package_control.events.post_upgrade("GitSavvy"):
            # The "event" (flag) is set for 5 seconds. To not get into a
            # reloader excess we wait for that time, so that the next time
            # this exact `plugin_loaded` handler runs, the flag is already
            # unset.
            sublime.set_timeout_async(reload_plugin, 5000)
            return

    prepare_gitsavvy()


def reload_plugin():
    from .common import util

    print("GitSavvy: Reloading plugin after install.")
    util.reload.reload_plugin(verbose=False, then=prepare_gitsavvy)


def prepare_gitsavvy():
    from .common import util
    from .core import runtime

    runtime.determine_thread_names()

    # Ensure all interfaces are ready.
    sublime.set_timeout_async(lambda: util.view.refresh_gitsavvy(sublime.active_window().active_view()))
