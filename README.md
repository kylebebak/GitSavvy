# GitSavvy

[![License: MIT](https://img.shields.io/badge/-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

GitSavvy is a powerful and mature plugin for Sublime Text that brings much of Git directly into the text editor.

This is a permanent fork of [timbrel/GitSavvy](https://github.com/timbrel/GitSavvy). See [why it exists](#why-this-is-a-permanent-fork) and [what it changes in the inline diff view](#inline-diff-view).

## Why this is a permanent fork

- **Focus.** GitSavvy is a great tool for viewing, staging, committing and navigating history from inside the editor. Upstream has since grown in other directions, such as [GitHub CI status](https://github.com/timbrel/GitSavvy/releases/tag/2.62.0) and [worktree management](https://github.com/timbrel/GitSavvy/releases/tag/2.61.0). Those are better handled by other tools.
- **Pace.** Upstream added about 700 commits between April and December 2026. That is too much to review, and merging it unreviewed isn't an option for a tool that stages and discards your work.
- **Small, deliberate changes.** This fork fixes bugs and improves the views it already has. New features need a good reason.

### Philosophy

LLMs write all of the code now, and they run Git well. That changes what a Git UI is for:

- **Reading and judging changes** matters more than ever, so diffs, blame, history and [review comments](#review-comments-for-coding-agents) are the main focus of this plugin.
- **Small, direct actions** stay, such as staging the hunk under the cursor. Pressing one key is still faster than prompting.
- **Complex Git operations** are left to an LLM or the command line. This fork removed interactive rebase, fixups, bisect and git-flow.
- **Performance** is a feature. Views have to open, scroll and redraw fast, even with large diffs, so we measure changes that could slow them down.
- **Simplicity** comes before options and features. Less code and fewer settings mean fewer bugs, and a tool that's easier to understand and change.

## Development

A pre-push hook runs every check: ruff for linting and formatting, ty for types, and the tests. There is no CI.

1. Install [ruff](https://docs.astral.sh/ruff/) and [ty](https://docs.astral.sh/ty/), and make sure `subl` is on your `PATH`. Run `uv sync` to get the type stubs for Sublime's API.
2. Install the `UnitTesting` package with Package Control.
3. From the root of the repository, link the hook:

```sh
cd .git/hooks && ln -s -f ../../pre-push
```

The tests run inside Sublime Text, so it must be open when you push. The hook checks the files on disk, including uncommitted changes.

To run the checks without pushing, run `pre-push`. To push without them, use `git push --no-verify`.

## Inline Diff View

The inline diff view (`git: diff current file inline`) shows a whole file with its changes in place. Most of the work in this fork went into it.

**Added in this fork**

- **Syntax highlighting on changed lines**, on a green or red background. Changed characters get a stronger shade.
- **Staged lines in blue.** Jump to them and unstage them without leaving the view.
- **Untracked files** show as all added, and you can stage parts of them.
- **Gutter markers:** plus for added, minus for removed, blue dot for staged.
- **Staged and unstaged hunk counts** in the status bar.
- **Colors that fit dark and light color schemes.** Change them with `added`, `removed` and `staged` under `colors` > `inline_diff` in the settings.
- **No LSP diagnostics**, because the view mixes old and new code.

**Fixed in this fork**

- Unstaging could change the wrong line if there were other staged changes above it.
- Going to the previous or next commit failed across file renames.
- The first version of a file showed the wrong content, or failed.

**Keys**

| Key               | Action                                                         |
| ----------------- | -------------------------------------------------------------- |
| `j` / `k`         | Go to the previous / next change                               |
| `alt+j` / `alt+k` | Same, but also stop at staged changes                          |
| `h` / `l`         | Stage the hunk / line, or unstage it if it is already staged   |
| `H` / `L`         | Discard the hunk / line in the working tree                    |
| `tab`             | Switch between unstaged and staged changes                     |
| `n` / `p`         | Go to the next / previous commit of the file                   |
| `a` / `b`         | Fold the added / removed lines, to see the file before / after |
| `r`               | Comment on the line or selection, or reply to a comment        |
| `E` / `x`         | Edit your last comment / resolve the thread (`X` reopens one)  |
| `[` / `]`         | Go to the previous / next comment                              |
| `R`               | Show all open comments                                         |
| `o` / `O`         | Open the file at this version / the editable file              |
| `f` / `e`         | Open the full diff / the diff of only this file                |
| `?`               | Show all keys                                                  |

Staging and discarding only work on uncommitted changes, not when viewing older commits.

To open the view with a shortcut, add these to your key bindings. The second one opens the staged changes directly:

```json
  { "keys": ["ctrl+shift+,"], "command": "gs_inline_diff" },
  { "keys": ["ctrl+alt+shift+,"], "command": "gs_inline_diff", "args": { "cached": true } },
```

## Moving Between Views

The same keys work in the read-only views, and keep the cursor on the same line where possible. `?` shows all keys of a view in a new tab.

| Key | Opens                                                                                      |
| --- | ------------------------------------------------------------------------------------------ |
| `i` | `INLINE:`, the inline diff of the file under the cursor                                    |
| `f` | The full diff: `DIFF:` for uncommitted changes and comparisons, `SHOW-COMMIT:` for a commit |
| `e` | The same diff, but only of the file under the cursor                                       |
| `o` | The file at the version you're viewing. In `FILE:`, the commit                             |
| `O` | The editable file                                                                          |

`DIFF:` shows uncommitted changes, which you can stage and commit, or compares two versions. `SHOW-COMMIT:` shows one commit with its message.

`n` and `p` go to the next and previous commit. In `DIFF:`, `p` opens the latest commit in `SHOW-COMMIT:`, and `n` on the latest commit goes back to `DIFF:`. If the view shows only one file, they skip commits which didn't change it.

In the editable file, add your own shortcuts for these commands:

| Command                  | Args                      | Opens                                    |
| ------------------------ | ------------------------- | ---------------------------------------- |
| `gs_inline_diff`         |                           | `INLINE:`                                |
| `gs_diff`                |                           | `DIFF:` of the whole repository          |
| `gs_diff`                | `{"current_file": true}`  | `DIFF:` of this file                     |
| `gs_show_file_at_commit` |                           | `FILE:` at the latest commit of the file |
| `gs_show_current_file`   |                           | `FILE:` at a commit you pick             |
| `gs_show_commit`         | `{"commit_hash": "HEAD"}` | `SHOW-COMMIT:` of the latest commit      |

`gs_inline_diff` and `gs_diff` show the unstaged changes, or the staged ones if that's all there is. `tab` switches.

## Review Comments for Coding Agents

Press `r` in `INLINE:`, `DIFF:` or `SHOW-COMMIT:` to comment on a line or selection, then ask your agent to address your comments. Its replies show up below the code. `E` edits your last comment, `x` resolves the thread and `X` reopens a resolved one. `GitSavvy: Agent Review` in the command palette, or `R` in those views or the status view, shows all open threads with the code around them. There, `[` and `]` move between threads and `o` opens the inline diff.

Comments belong to a branch, not a commit, and stay open until you resolve them. Views of the working tree always show them. Views of a commit, a comparison or the staged changes only show them if the commented lines are the same there. If a comment is about lines outside the changes shown in `DIFF:`, the top of the view says so.

Resolved comments are deleted after 30 days. They are stored in `~/.local/share/gitsavvy/comments`, outside of your repository.

Agents learn how to read and answer comments from a skill. To install it for Claude Code, run this in the root of this repository:

```
ln -s "$PWD/agent_review" ~/.claude/skills/gitsavvy-comments
```

## Changes in the Gutter

While you edit a file, the gutter marks what changed since `HEAD`, including unsaved changes: plus for added, minus on the line below removed ones, orange square for changed. This replaces the GitGutter package, so uninstall that one.

To jump between changes, add key bindings, for example:

```json
  { "keys": ["super+shift+option+j"], "command": "gs_navigate_change", "args": { "forward": true } },
  { "keys": ["super+shift+option+k"], "command": "gs_navigate_change", "args": { "forward": false } },
```

## Blame for the Current Line

The last commit that touched the current line is shown next to it and in the status bar. Click the commit hash to open the inline diff of the file at that commit. Both follow renames.

## Git Diff View

GitSavvy provides a `git diff` view that allows users to stage, unstage, and reset (discard) files, hunks, or individual lines.

All diffs, e.g. of commits and stashes, show code in its syntax colors on a green or red background. Large diffs start with what's on screen, the rest follows in the background. Files over 1 MB, or that can't be loaded, keep the plain diff colors. To limit the size, set `diff_syntax_highlighting_max_lines`. The minimap only shows red and green, which makes scrolling faster; to change that, set `hide_diff_syntax_highlighting_on_minimap` to `false`. See [how it works and what it costs](docs/diff_highlighting.md).

## GitHub-Style Blame View

GitSavvy offers a "blame" view that shows hunk metadata and allows users to view the commit that made the change, similar to GitHub's blame view.

## GitHub Integration

Open the current file on GitHub at the selected line, copy its URL, or open a commit, tag, issue or the repo.
