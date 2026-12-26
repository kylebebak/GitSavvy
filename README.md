# GitSavvy

[![License: MIT](https://img.shields.io/badge/-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

GitSavvy is a powerful and mature plugin for Sublime Text that brings most of Git's functionalities directly into the text editor.

Some users stick to Sublime Text because of GitSavvy.

This is a permanent fork of [timbrel/GitSavvy](https://github.com/timbrel/GitSavvy).  See [why it exists](#why-this-is-a-permanent-fork) and [what it changes in the inline diff view](#inline-diff-view).


## Why this is a permanent fork

This fork split off in April 2026, just before upstream release 2.58.0.  It doesn't merge from upstream, and there is no plan to start.

- **Focus.**  GitSavvy is a great tool for viewing, staging, committing and navigating history from inside the editor.  Upstream has since grown in other directions, such as [GitHub CI status](https://github.com/timbrel/GitSavvy/releases/tag/2.62.0) and [worktree management](https://github.com/timbrel/GitSavvy/releases/tag/2.61.0).  Those are better handled by other tools.
- **Pace.**  Upstream added about 700 commits between April and December 2026.  That is too much to review, and merging it unreviewed isn't an option for a tool that stages and discards your work.
- **Small, deliberate changes.**  This fork fixes bugs and improves the views it already has.  New features need a good reason.

The tradeoff is that upstream fixes don't arrive automatically.  A fix that matters here gets ported or rewritten by hand.

If you want the newest features, use [upstream](https://github.com/timbrel/GitSavvy).  All credit for GitSavvy goes to its authors and contributors.


## Installation

Package Control installs upstream GitSavvy, not this fork.  To install the fork:

1. If you have upstream GitSavvy installed, remove it.
2. Clone this repository into your Packages folder (`Preferences: Browse Packages`).  The folder must be named `GitSavvy`:

   ```
   git clone https://github.com/kylebebak/GitSavvy.git GitSavvy
   ```

3. Restart Sublime Text.


**Note:** GitSavvy requires Git versions at or greater than 2.18.0.  However, it is highly recommended to use a more recent version of Git, as some advanced rebasing features in GitSavvy require at least version 2.38.0. Upgrading to the latest version of Git will ensure that you can take full advantage of all the features and improvements available in GitSavvy.

**Note:** This fork needs a Sublime Text build that ships with Python 3.14.


## Development

A pre-push hook runs every check: ruff for linting and formatting, ty for types, and the tests.  There is no CI.

1. Install [ruff](https://docs.astral.sh/ruff/) and [ty](https://docs.astral.sh/ty/), and make sure `subl` is on your `PATH`.
2. Install the `UnitTesting` package with Package Control.
3. From the root of the repository, link the hook:

```
cd .git/hooks && ln -s -f ../../pre-push
```

The tests run inside Sublime Text, so it must be open when you push.  The hook checks the files on disk, including uncommitted changes.

To run the checks without pushing, run `pre-push`.  To push without them, use `git push --no-verify`.


## TLDR; aka Quick Start

When you first install GitSavvy, you may not notice any immediate changes to your Sublime Text interface. Except that you may see the checked out branch name and dirty status displayed in the status bar.  (You can change this in the settings if you want to.)  It's important to note that GitSavvy actually adds a lot of commands to Sublime's Command Palette, which can be accessed by pressing `ctrl+shift+p` on Windows or `cmd+shift+p` on macOS.  These commands are typically prefixed with `git: `, while all GitHub features are prefixed with `github: `.

GitSavvy comes with dedicated views and is basically famous for it.  In order to get started with GitSavvy, it's a good idea to become familiar with the `git: status` and `git: Repo History` views first. These views are a great entry point into the GitSavvy world and will help you get comfortable with the plugin before diving deeper into its other features.  (In fact, *I* did not venture beyond the `git: status` view for the first year or so but hey, GitSavvy also changed a lot since then.)

In the special GitSavvy views, you can always toggle the help view by pressing `[?]`.  In the Repo History. the most important keys to remember are `[enter]` for the main menu and `[r]` for the rebase menu.


## Global shortcuts; aka Recommended Start

GitSavvy does not ship any global shortcuts as that would be rude; however, without defining any
bindings on your own, you will get stuck as that's just not fast enough.

Here are some entry points into the GitSavvy world:

```
  // The equivalent of `git status`
  { "keys": ["ctrl+shift+s"], "command": "gs_show_status"},

  // "all: true" or not true is up to you, *I* prefer "true" and configure
  // git's remotes to not fetch everything upstream, just a subset I'm interested
  // in.  Any way you decide, when the view is open, `[a]` will toggle that flag
  // dynamically.
  // Btw. you can use `f` to e.g. pick-axe, but it is IMO easier to just select
  // something in any view, and then to open the context menu (e.g. right mouse click),
  // choose: `GitSavvy: Pick-axe`.
  // By another way, you can use `l` to open a file/folder chooser to limit the
  // output, but I usually use the Command Palette (`fh` for `File History`) for that.
  { "keys": ["ctrl+shift+g"], "command": "gs_graph", "args": { "all": true }},

  // `gs_commit` is important as you can open it and if you haven't anything
  // staged it will show all changes.  Use `u` in the diff to unselect parts of
  // your changes. `[ctrl+enter]` will commit.
  { "keys": ["ctrl+shift+c"], "command": "gs_commit"},

  // *I* think the Line History is the quicker blame, so I use that actually a lot.
  // Select some line, e.g. `[ctrl+l]`, and then `[ctrl+shift+l]` to see the history
  // of the selected lines.  Works also in diffs, e.g. to follow the history of a hunk!
  { "keys": ["ctrl+shift+l"], "command": "gs_line_history"},

  // Navigate between changes, works in normal buffers and GitSavvy views.
  { "keys": ["ctrl+."], "command": "gs_super_next" },
  { "keys": ["ctrl+,"], "command": "gs_super_prev" },

  // "current_file: true" or not (t.i. show all changes) is up to you. *I* prefer
  // to start with "true". `[a]` will toggle between both modes.
  // `[l]` will open the file chooser, `[N]` and `[P]` switch to the next or previous
  // files immediately.
  // Use `[space]` to select individual lines. Or `[,]` and `[.]` and the two super
  // move commands above.
  // If you're happy, move along with e.g. `[c]` to commit or `[m]` to amend the previous
  // commit.
  {
      "keys": ["ctrl+shift+."],
      "command": "gs_diff",
      "args": { "current_file": true }
  },
  // I use the inline diff seldom but it has the `[a]`/`[b]` toggle to see the code
  // in one of the two states, before and after. And it has `[n]` and `[p]` to walk
  // back and forth in the file history...
  {
      "keys": ["ctrl+shift+,"],
      "command": "gs_inline_diff",
  },
  // ... but I actually prefer the command `gs_show_file_at_commit` ("Show File at HEAD")
  // which also has `[n]` and `[p]` walking but hides the diffing portion but just
  // shows Sublime Text's gutter annotations for changes.
  // Do note the `[l]` which let's you choose any revision of a file.
  // For completeness, e.g.:
  { "keys": ["ctrl+alt+shift+h"], "command": "gs_show_file_at_commit" },
```

That is a lot to digest and you haven't even checked out a different branch or anything.
To be honest, I create and checkout new branches usually using the Command Palette (`chn`).
More branching can be found in the `Git: branch` special view.  E.g. `[ctrl+shift+s, tab]`
(open the status view, then shift to the branches sub view using `[tab]`).  Obviously you
can create branches here as well, here using `[b]`.  But you can also create branhces in the
Repo History.  Very often there are multiple ways to the same goal.

The Repo History is your friend for anything really.  Lesser known is the `[s]` knob that
hides all commits so you can quickly see the branches and tags only.  Using `[ctrl+r]` you
can quickly search and select a branch or tag.

Use `[o]` to see the full commit/patch under cursor, then `[p]` and `[n]` to walk the history.
When you spot an spelling in one of the commit messages, `[W]` will let you reWord the message.

Or use `[space]` to select two commits, then open the main menu with `[enter]` to open a diff
between them for example.

Or `[N]` (and `[P]`) to see and walk the *reflog*, i.e. to flip in the previous position/tip of
your current branch (`@{1}`).  (For example to check or undo a rebase.)

You see, endless, deep, savvy features.

## Repo History

<table>
    <tr>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/246386732-78eda8f2-c308-411f-ba57-c1294f97b32b.png">
                <img src="https://user-images.githubusercontent.com/8558/246386732-78eda8f2-c308-411f-ba57-c1294f97b32b.png" width="100%">
            </a>
        </td>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/246387053-4c9d372d-017d-400a-a783-346905c86d37.png">
                <img src="https://user-images.githubusercontent.com/8558/246387053-4c9d372d-017d-400a-a783-346905c86d37.png" width="100%">
            </a>
        </td>
    </tr>
    <tr>
        <td width="50%">Note the visual connection between fixup commits and the commits they are associated with.</td>
        <td width="50%">When the cursor is positioned on a fixup (or squash) commit, the `[r]`ebase menu will provide a specific action to apply that fixup.</td>
    </tr>
</table>

You can review any rebase afterwards.  E.g.

<table>
    <tr>
        <td width="33%">
            <a href="https://user-images.githubusercontent.com/8558/246387264-b442cf0f-ab77-4694-a1ea-08d8e20a441a.png">
                <img src="https://user-images.githubusercontent.com/8558/246387264-b442cf0f-ab77-4694-a1ea-08d8e20a441a.png" width="100%">
            </a>
        </td>
        <td width="33%">
            <a href="https://user-images.githubusercontent.com/8558/246387423-a2f6b82f-cf65-4566-af23-78fbc47f1382.png">
                <img src="https://user-images.githubusercontent.com/8558/246387423-a2f6b82f-cf65-4566-af23-78fbc47f1382.png" width="100%">
            </a>
        </td>
        <td width="33%">
            <a href="https://user-images.githubusercontent.com/8558/246387583-9779f505-cdad-435a-8b65-3737845506eb.png">
                <img src="https://user-images.githubusercontent.com/8558/246387583-9779f505-cdad-435a-8b65-3737845506eb.png" width="100%">
            </a>
        </td>
    </tr>
    <tr>
        <td width="33%">Open the `[r]`ebase menu again.  (The currently checked out branch is named "which" here.)</td>
        <td width="33%">Show the previous tip of the currently checked out branch side by side.</td>
        <td width="33%">Showing the main menu, maybe show a diff between both variants or undo by selecting "Move ...".</td>
    </tr>
</table>

If you encounter merge conflicts that need to be resolved manually, displaying the diff can help ensure that you haven't introduced 
any unintended changes or made mistakes.  (In most cases, the diff will be empty, indicating that both tips are identical in terms 
of code.)  From the main menu you can also choose to "Move" or to "Reset" the branch back to the previous tip, effectively undoing
the rebase.  "Move" will simply move the branch label, while "Reset" performs your typical reset operation that can also modify 
Git's staging area and discard uncommitted changes, depending on the mode you choose.  Usually choose "Move" here to undo a rebase.  


## Line History

GitSavvy has a feature called "Line History," also known as git's "wtf?" view. This allows you to view the commit history of specific lines within the repository. It's a great way to quickly research the history of a particular piece of code before using the traditional `blame` view.

To access Line History, you can start on any normal view by selecting some lines, such as a function, and then issuing the `git: Line History` command from the command palette.  But really, you can start on any diff/patch that GitSavvy shows you.

To make it more seamless, I recommend, again, to make a shortcut. For example, you can add the following to your user keybindings:

```
  { "keys": ["ctrl+shift+l"], "command": "gs_line_history"},
```

Once you have that, you can use `ctrl+l` to select some lines, followed by `ctrl+shift+l` to follow
those lines.

GitSavvy will then show you snippets of commits/patches to show you the evolution of those lines.
`[o]` on such an excerpt will open the complete commit.  `[O]` will display the version of the file
as it existed at that specific point in time. And `[f]` for example will initiate a fixup commit
for the commit under the cursor.   (Either with the stage, or with all changes if nothing is staged
yet, as usual.)

*Tip*: The Line History is also available from any view where we show a diff or patch.  (It is thus
 available from within the Line History views.)  On such a view you don't necessarily have to
 select any lines, as it will select the current hunk for you by default, giving you
 the *"hunk-history"*, so to speak.

*Even deeper*: After `[o]` or `[O]` you can navigate around in time with `[n]` (next) and `[p]`
 (previous).  You can show the commit's context using `[g]`, and the hunks context by opening the
 inline diff.  That's easier with more keybindings:

```
  { "keys": ["ctrl+shift+,"], "command": "gs_inline_diff" },
  { "keys": ["ctrl+shift+."], "command": "gs_diff", "args": {"current_file": true} },
```

That's pretty crazy, right?  All views are connected, and you can really navigate around the
history.


## Inline Diff View

The inline diff view (`git: diff current file inline`) shows a whole file with its changes in place.  Most of the work in this fork went into it.

**Added in this fork**

- **Syntax highlighting on changed lines**, on a green or red background.  Changed characters get a stronger shade.
- **Staged lines in blue.**  Jump to them and unstage them without leaving the view.
- **Untracked files** show as all added, and you can stage parts of them.
- **Gutter markers:** plus for added, minus for removed, blue dot for staged.
- **Staged and unstaged hunk counts** in the status bar.
- **Colors that fit dark and light color schemes.**  Change them with `added`, `removed` and `staged` under `colors` > `inline_diff` in the settings.
- **No LSP diagnostics**, because the view mixes old and new code.

**Fixed in this fork**

- Unstaging could change the wrong line if there were other staged changes above it.
- Going to the previous or next commit failed across file renames.
- The first version of a file showed the wrong content, or failed.

**Keys**

| Key | Action |
|---|---|
| `.` / `,` | Go to the next / previous change |
| `alt+.` / `alt+,` | Same, but also stop at staged changes |
| `h` / `l` | Stage the hunk / line, or unstage it if it is already staged |
| `H` / `L` | Discard the hunk / line in the working tree |
| `tab` | Switch between unstaged and staged changes |
| `n` / `p` | Go to the next / previous commit of the file |
| `a` / `b` | Fold the added / removed lines, to see the file before / after |
| `r` | Comment on the line or selection, or reply to a comment |
| `e` / `x` | Edit your last comment / resolve the thread (`X` reopens it) |
| `}` / `{` | Go to the next / previous comment |
| `R` | Show all open comments |
| `o` | Open the file at the cursor |
| `?` | Show all keys |

Staging and discarding only work on uncommitted changes, not when viewing older commits.

To open the view with a shortcut, add these to your key bindings.  The second one opens the staged changes directly:

```
  { "keys": ["ctrl+shift+,"], "command": "gs_inline_diff" },
  { "keys": ["ctrl+alt+shift+,"], "command": "gs_inline_diff", "args": { "cached": true } },
```

See [the docs](docs/staging.md#git-diff-current-file-inline) for more.

## Review Comments for Coding Agents

Press `r` in the inline diff to comment on a line or selection, then ask your agent to address your comments.  Its replies show up below the code.  `GitSavvy: Agent Review` in the command palette, or `R` in the status view or the inline diff, shows all open threads with the code around them.  There, `.` and `,` move between threads and `o` opens the inline diff.

Comments belong to a branch, not a commit, and stay open until you resolve them.  They are stored in `~/.local/share/gitsavvy/comments`, outside of your repository.

Agents learn how to read and answer comments from a skill.  To install it for Claude Code, run this in the root of this repository:

```
ln -s "$PWD/agent_review" ~/.claude/skills/gitsavvy-comments
```

## Changes in the Gutter

While you edit a file, the gutter marks what changed since `HEAD`, including unsaved changes: plus for added, minus on the line below removed ones, orange square for changed.  This replaces the GitGutter package, so uninstall that one.

To jump between changes, add key bindings, for example:

```
  { "keys": ["super+shift+option+j"], "command": "gs_navigate_change", "args": { "forward": true } },
  { "keys": ["super+shift+option+k"], "command": "gs_navigate_change", "args": { "forward": false } },
```

## Blame for the Current Line

The last commit that touched the current line is shown next to it and in the status bar.  Click the commit hash to open the inline diff of the file at that commit.  Both follow renames.

## Git Diff View
GitSavvy provides a `git diff` view that allows users to stage, unstage, and reset (discard) files, hunks, or individual lines.

## Fixup/Squash Helpers
GitSavvy offers fixup/squash helpers that can be accessed from various views, including the "Line History" view.

## GitHub Integration
GitSavvy provides GitHub integration that allows users to reference issues/collaborators when committing, open the current file or a commit on GitHub at the selected line, and create a new pull request from the current branch.

## GitHub-Style Blame View
GitSavvy offers a "blame" view that shows hunk metadata and allows users to view the commit that made the change, similar to GitHub's blame view.

## Other highlights

<table>
    <tr>
        <th>Status dashboard</th>
        <th>Tags dashboard</th>
    </tr>
    <tr>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/246819874-283e25d6-510a-4f33-ae24-1f57d533462d.png">
                <img src="https://user-images.githubusercontent.com/8558/246819874-283e25d6-510a-4f33-ae24-1f57d533462d.png" width="100%">
            </a>
        </td>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/246406488-1b7013b0-36c0-4e8d-90bf-7814d5c8e180.png">
                <img src="https://user-images.githubusercontent.com/8558/246406488-1b7013b0-36c0-4e8d-90bf-7814d5c8e180.png" width="100%">
            </a>
        </td>
    </tr>
    <tr>
        <td width="50%">Display and overview and offer actions to manipulate your project state.</td>
        <td width="50%">View and manipulate local and remote tags.</td>
    </tr>
</table>

<table>
    <tr>
        <th>Diff</th>
    </tr>
    <tr>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/290011169-1af9e0e4-aadd-4539-b7ac-d4979b9d0910.mp4">
                <img src="https://user-images.githubusercontent.com/8558/290011195-35d53963-fe57-4c46-b418-e8ed3bf02f54.gif" width="100%">
            </a>
        </td>
    </tr>
    <tr>
        <td width="50%">Stage, unstage or discard hunks, files or individual lines. <a href="https://user-images.githubusercontent.com/8558/290011169-1af9e0e4-aadd-4539-b7ac-d4979b9d0910.mp4">(video)</a></td>
    </tr>
</table>

<table>
    <tr>
        <th>Github integration</th>
    </tr>
    <tr>
        <td width="50%">
            <a href="https://user-images.githubusercontent.com/8558/246403219-313ca580-d4ea-4125-a10d-5f72ef6571ec.png">
                <img src="https://user-images.githubusercontent.com/8558/246403219-313ca580-d4ea-4125-a10d-5f72ef6571ec.png" width="100%">
            </a>
        </td>
    </tr>
    <tr>
        <td width="50%">Reference issues and collaborators in commits.  Open files on GitHub in the browser, with lines pre-selected.  Create pull requests.  Fork a repository.</td>
    </tr>
</table>


