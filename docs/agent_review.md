# Agent review: comments in the inline diff

The design of the agent review feature. Everything in the build order is implemented.

## Goal

Comment on lines in the inline diff view, have a coding agent read and answer the comments, and see the answers appear in Sublime. The idea comes from [hunk](https://github.com/modem-dev/hunk) and its `hunk-review` skill.

## Decisions

| Question | Decision |
| --- | --- |
| Where do comments live? | One JSON file per repo in `~/.local/share/gitsavvy/comments/` |
| What is a comment scoped to? | Repo and branch. The commit is recorded for reference only |
| How does the agent read and write? | Through a script that ships with the skill, never by editing the JSON |
| Who can resolve a thread? | Only the user. The agent replies |
| How does Sublime notice changes? | It checks the file's timestamp every second while a view with comments is visible |
| Where do the skill and script live? | In `agent_review/`, symlinked into `~/.claude/skills` |

What we do differently from hunk: comments survive closing the window, there is no daemon, there is a "resolved" state, and threads are flat.

## Files

```
agent_review/
  SKILL.md        the skill
  comments.py     storage, line matching and the agent's CLI (standard library only)
core/commands/
  comments.py            cards, editor panel, polling
  comments_placement.py  finds the rows that show a comment
  comments_in_diff.py    the same for `DIFF:` and `SHOW-COMMIT:`, which show only parts of files
  comments_view.py       the view of all open threads
tests/
  test_comments_store.py
  test_comments.py
  test_comments_in_diff.py
  test_comments_view.py
  test_inline_diff_untracked.py
```

GitSavvy imports `agent_review/comments.py`, so the plugin and the agent run the same code. The agent runs it with whatever `python3` is on its PATH, so this one file has to avoid syntax that needs Python 3.14, and ruff has to be told so.

## 1. Storage: `agent_review/comments.py`

```json
{
  "version": 1,
  "repo": "/path/to/repo/.git",
  "threads": [
    {
      "id": "a1b2c3",
      "branch": "agent-review",
      "commit": "32cc58a0...",
      "seen_in": null,
      "path": "core/commands/gutter.py",
      "side": "new",
      "start": 41,
      "end": 43,
      "text": ["the commented lines"],
      "before": ["up to 3 lines above"],
      "after": ["up to 3 lines below"],
      "resolved_at": null,
      "messages": [
        { "from": "user", "name": "You", "at": "2026-12-25T22:56:00Z", "body": "..." }
      ]
    }
  ]
}
```

- The file is named after the repo's common git directory (its folder name plus a short hash), so all worktrees share it. Moving the repo on disk loses the link to its comments.
- `commit` is HEAD at the time. `seen_in` is the commit the user looked at, if it wasn't the working tree or the index, and `list` tells the agent about it.
- During a rebase, use the branch being rebased. Comments made on a detached HEAD are filed together.
- Each write takes a lock, reads the file again, changes it, and replaces it atomically. An unreadable file is reported and never overwritten.
- Resolved threads are dropped 30 days after they were resolved. Open threads are never deleted automatically.

**Finding the lines again.** Done on every read, never written back, so errors can't add up:

1. The same text, choosing the match whose surrounding lines agree best, then the nearest one.
2. If the text is gone, the place between the surrounding lines, marked "outdated".
3. If those are gone too, the old line number, limited to the length of the file, marked "outdated".

Comments on removed lines (`side: old`) are matched against the removed lines of the diff first.

**The agent's commands**

```
comments.py list [--all]             threads waiting for the agent on this branch
comments.py reply <thread-id>        body from stdin
comments.py add <path> <start>[-<end>]    body from stdin
```

`list` shows open threads whose last message is from the user, each with its current line numbers, code and messages. `--all` includes open threads that are waiting for the user. The script always writes as the agent and has no command to resolve, edit or delete.

Tests: moved, edited, deleted and duplicated lines, two writers at once, worktrees, branches, a broken file.

## 2. Inline diff

**Cards.** Phantoms below the last commented line, one bordered box per message. The header shows the author, the age, "outdated" when it applies, and links to reply, edit and resolve.

- Working tree diffs show every open thread for the file.
- Staged and historical diffs show a thread only if its text is found in that version.

**Keys**, all unused in the inline diff today:

| Key | Action |
| --- | --- |
| `r` | Comment on the line or selection, or reply if the cursor is on a thread |
| `E` | Edit your last message in the thread |
| `x` / `X` | Resolve the thread / reopen a resolved one, from a list if there are several |
| `[` / `]` | Previous / next thread |
| `R` | Open the comments view |

**Editor.** A small panel at the bottom with Markdown highlighting. `cmd+enter` (`ctrl+enter` elsewhere) saves and `esc` closes. A closed draft is kept until it is saved or Sublime quits.

**Updates.** When the comments file changes, redraw the cards in visible views and refresh working tree diffs, since the agent probably edited the code too. Keep the scroll position, and never touch an open draft.

## 3. Untracked files in the inline diff

Show the file as all added. `git diff --no-index` gives us that without touching the index, which matters because refreshes can happen while the agent is running git.

Staging a line or hunk runs `git add --intent-to-add` first, and then the normal patch applies. Undoing back to nothing makes the file untracked again. Discarding (`L`, `H`) is refused, because it would delete work git has no copy of.

## 4. Comments view

A view of every open thread on the branch, with the code around it, written in diff format:

```
  AGENT REVIEW: GitSavvy, agent-review
  3 open, 1 waiting for you

--
diff --git a/core/commands/gutter.py b/core/commands/gutter.py
--- a/core/commands/gutter.py
+++ b/core/commands/gutter.py

@@ -38,7 +38,8 @@
 def draw(view, rows):
-    regions = [region(row) for row in rows]
+    regions = []
+    for row in rows:
 [card]
```

- Each thread gets a hunk covering its lines plus 5 lines on each side. It is cut from a diff of the whole file against HEAD, so nearby changes show as `-` and `+`. Lines that were never edited show as plain context. Threads close together share a hunk.
- Because the text is a real diff, the existing diff parsing works on it, including the jump to the same line in the inline diff.
- Like in the other diff views, there is an empty line between files and before each hunk.
- Threads are ordered by file and line. Those waiting for the user are marked with a dot.
- `[` and `]` move between threads, `o` opens the inline diff at the thread, and `r`, `E` and `x` work as in the inline diff. New threads can only be started in the other views.
- It opens with `R` in the inline diff or the status view, or with `GitSavvy: Agent Review` in the command palette, and updates the same way as the inline diff.
- It has no staging.

## 5. Skill: `SKILL.md`

- The description is what triggers it: "Read and answer the user's code review comments left in GitSavvy (Sublime Text). Use when the user asks to address, answer or check their comments or review feedback".
- The body stays short: run `list`, do the work, reply to each thread with what changed or why not, don't read or edit the JSON, don't ask for threads to be resolved. Use `add` only when asked to review code.
- Install: `ln -s "$PWD/agent_review" ~/.claude/skills/gitsavvy-comments`

## Build order

One commit each, with its tests and a short README entry when the user can see the change:

1. Storage and CLI
2. Untracked files in the inline diff
3. Cards, editor, keys and polling
4. Comments view
5. Skill, and a full round trip with a real agent
6. Comments in `DIFF:` views
7. Comments in `SHOW-COMMIT:` and in diffs between commits

## Known limits

- Renaming a file leaves its comments at the old path. They stay in the comments view, but the inline diff of the renamed file doesn't show them.
- Renaming a branch hides its comments.

## 6. Diff and commit views

`DIFF:` and `SHOW-COMMIT:` tabs show and take comments too, whatever they compare. The commit panel below the graph doesn't. Comments on a commit belong to the current branch, even if the commit is on another one.

- **Keys:** the same as in the inline diff: `r`, `E`, `x` / `X`, `[` / `]` and `R`.
- **Cards:** phantoms below the commented lines, as in the inline diff. They don't change the text of the view, from which the patches for staging are built. They're redrawn whenever the diff is.
- **Finding the lines:** a diff only has parts of each file, but threads are located using the whole file. `comments_in_diff.py` reads the whole file of each side, locates the thread in it, and maps its line numbers to rows of the diff with `recount_lines`. New comments go the other way.
- **Threads outside the hunks:** the top of the view says how many there are, for the file in a diff of one file, otherwise for the whole branch. `R` lists them all. `SHOW-COMMIT:` doesn't say it, as most comments aren't about that commit.
- **Staged changes and commits:** show a thread only if its text is found in that version, as in the inline diff.
