from __future__ import annotations

from textwrap import dedent

import sublime

from GitSavvy.core.base_commands import GsTextCommand
from GitSavvy.core.utils import focus_view
from GitSavvy.core.view import place_view, replace_view_content

from ...common import util

__all__ = (
    "gs_blame_help",
    "gs_inline_diff_help",
    "gs_diff_help",
    "gs_show_commit_help",
    "gs_comments_view_help",
    "gs_show_file_at_commit_help",
    "gs_log_graph_help",
    "gs_line_history_help",
    "gs_stash_help",
)


class GsAbstractOpenHelp(GsTextCommand):
    title = "<MUST IMPLEMENT `title` in subclass>"
    key_bindings = "<MUST IMPLEMENT `key_bindings` in subclass>"

    def run(self, edit: sublime.Edit) -> None:
        window = self.view.window()
        assert window
        active_view = window.active_view()

        for view in window.views():
            if view.settings().get("git_savvy.help_view") and view.name() == self.title:
                focus_view(view)
                if active_view:
                    place_view(window, view, after=active_view)
                break
        else:
            view = util.view.create_scratch_view(
                window,
                "help",
                {"title": self.title, "syntax": "Packages/GitSavvy/syntax/help.sublime-syntax"},
            )
            replace_view_content(view, self.key_bindings.format(cr=util.super_key))


class gs_blame_help(GsAbstractOpenHelp):
    title = "BLAME: help"
    key_bindings = dedent("""\
    ### Actions ###
    [enter]        show all commands
    [o]            open commit under cursor
    [l]            show log of surrounding commits

    [w]            ignore white space
    [f]            detect moved or copied lines within same file
    [c]            detect moved or copied lines within same commit
    [a]            detect moved or copied lines within all commits

    [<]            Blame previous commit
    [>]            Blame next commit
    [alt+<]        Blame a commit before this line's commit
    [alt+>]        Blame next commit

    ### Navigation ###
    [g]            show (commit under cursor) in graph
    [h]            move through the current chunks
    [j]/[k]        go to previous/next chunk

    ### Other ###
    [?]            show this help
    [{cr}-,]       Change Settings for current syntax
    """)


class gs_inline_diff_help(GsAbstractOpenHelp):
    title = "INLINE: help"
    key_bindings = dedent("""\
    ### Open ###
    [f]            full diff: all files, or the whole commit
    [e]            diff of only this file
    [o]            file at this version
    [O]            editable file

    ### Actions ###
    [tab]          switch between staged/unstaged area
    [a]/[b]        show/hide the a and b (red or green) sides of the diff
    [l]            stage line, unstage if already staged
    [h]            stage hunk, unstage if already staged
    [L]            reset line
    [H]            reset hunk
    [{cr}-z]       undo last action

    [c]/[C]        commit ([C] to include unstaged)
    [m]            amend previous commit

    ### Navigation ###
    [g]            show context in graph
    [n]/[p]        show next/previous revision of this file
    [j]/[k]        go to previous/next hunk
    [alt+j]/[alt+k]  same, but also stop at staged changes

    ### Comments ###
    [r]            comment on the line or selection, or reply
    [E]            edit your last comment
    [x]/[X]        resolve thread, reopen one
    [[]/[]]        go to previous/next thread
    [R]            show all open threads

    ### Other ###
    [?]            show this help
    [{cr}-,]       Change Settings for current syntax
    """)


class gs_diff_help(GsAbstractOpenHelp):
    title = "DIFF: help"
    key_bindings = dedent("""\
    ### Open ###
    [i]            inline diff of the file under the cursor
    [f]            full diff: all files, or the whole commit
    [e]            diff of only the file under the cursor
    [o]            file at this version
    [O]            editable file

    ### Actions ###
    [tab]          switch between staged/unstaged area
    [s]/[u]/[d]    stage, unstage, or discard hunk or selection
    [S]/[U]/[D]    stage, unstage, or discard complete file
    [space]        select line or hunk; [{cr}+space] to clear the selection
    [{cr}-z]       undo last action

    [c]/[C]        commit ([C] to include unstaged)
    [m]            amend previous commit
    [a]            toggle all files / current file

    ### Navigation ###
    [n]/[p]        show next/previous commit (of this file, if there is only one)
    [j]/[k]        go to previous/next chunk
    [alt+j]/[alt+k]  go to previous/next hunk

    ### Comments ###
    [r]            comment on the line or selection, or reply
    [E]            edit your last comment
    [x]/[X]        resolve thread, reopen one
    [[]/[]]        go to previous/next thread
    [R]            show all open threads

    ### Other ###
    [w]            ignore white space
    [+]/[-]        show more/less context lines
    [?]            show this help
    [{cr}-,]       Change Settings for current syntax
    """)


class gs_show_commit_help(GsAbstractOpenHelp):
    title = "SHOW-COMMIT: help"
    key_bindings = dedent("""\
    ### Open ###
    [i]            inline diff of the file under the cursor
    [f]            full diff: the whole commit
    [e]            diff of only the file under the cursor
    [o]            file at this version; on `#issues`, open a browser
    [O]            editable file

    ### Navigation ###
    [n]/[p]        show next/previous commit (of this file, if there is only one)
    [h]            open commit on GitHub (if available)
    [g]            show in graph
    [j]/[k]        go to previous/next hunk

    ### Comments ###
    [r]            comment on the line or selection, or reply
    [E]            edit your last comment
    [x]/[X]        resolve thread, reopen one
    [[]/[]]        go to previous/next thread
    [R]            show all open threads

    ### Other ###
    [w]            ignore white space
    [?]            show this help
    [M]            toggle between a full view and a panel
    [m]            minimize to a panel, or close if already minimized
    [{cr}-,]       Change Settings for current syntax
    """)


class gs_comments_view_help(GsAbstractOpenHelp):
    title = "AGENT REVIEW: help"
    key_bindings = dedent("""\
    ### Comments ###
    [r]            reply
    [E]            edit your last comment
    [x]/[X]        resolve thread, reopen one
    [[]/[]]        go to previous/next thread

    ### Other ###
    [o]            inline diff of the file under the cursor
    [?]            show this help
    """)


class gs_show_file_at_commit_help(GsAbstractOpenHelp):
    title = "FILE: help"
    key_bindings = dedent("""\
    ### Open ###
    [i]            inline diff of this file
    [f]/[o]        full diff: the whole commit
    [e]            diff of only this file
    [O]            editable file

    ### Actions ###
    [g]            show in graph
    [n]/[p]        show next/previous revision of this file
    [l]            choose different revision of this file
    [j]/[k]        go to previous/next hunk

    ### Other ###
    [m]            show commit info popup
    [?]            show this help
    """)


class gs_log_graph_help(GsAbstractOpenHelp):
    title = "GRAPH: help"
    key_bindings = dedent("""\
    [space]        select commit; [{cr}+space] to clear the selection
    [enter]        open main menu with additional commands
    [a]            toggle --all

    [o]            open commit in a new view; on `#issues`, open a browser
    [m]/[M]        toggle commit panel on the bottom, [M] to also focus the panel
    [{cr}+c]       copy commit's hash, subject or a combination to the clipboard
                   if you copied a branch name, [ctrl+v] to create such a branch

    [f]            edit filters verbatim
    [l]            list paths to add or remove
    [P]/[N]        Show previous tips of the current branch
    [F]            toggle filters

    ### Navigation ###
    [{cr}-r]       Goto tags, branches...
    [h]            Goto HEAD commit
    [up]/[down]    go to previous/next commit (also: [j]/[k])
    Use [alt+up]/[alt+down] for wider jumps

    ### Other ###
    [?]            show this help
    [tab]          transition to next dashboard
    [shift-tab]    transition to previous dashboard
    [{cr}-,]       Change Settings for current syntax
    """)


class gs_line_history_help(GsAbstractOpenHelp):
    title = "LOG: help"
    key_bindings = dedent("""\
    ### Actions ###
    [o]            open commit; on `#issues`, open a browser
    [O]            open file revision at hunk
    [g]            show in graph
    [j]/[k]        go to previous/next hunk

    ### Other ###
    [?]            show this help
    """)


class gs_stash_help(GsAbstractOpenHelp):
    title = "STASH: help"
    key_bindings = dedent("""\
    ### Actions ###
    [enter]        Open action panel
    [a]            apply stash
    [p]            pop stash
    [D]            drop stash
    [j]/[k]        go to previous/next hunk

    ### Other ###
    [?]            show this help
    [{cr}-,]       Change Settings for current syntax
    """)
