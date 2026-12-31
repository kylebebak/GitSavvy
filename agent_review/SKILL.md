---
name: gitsavvy-comments
description: Read and answer the code review comments the user left in GitSavvy (Sublime Text). Use when the user asks to address, answer, check or look at their comments, review comments, notes or feedback on local changes, or asks for a code review whose findings should show up as inline comments in Sublime. Not for comments on GitHub pull requests.
---

# GitSavvy comments

The user reviews code in Sublime Text and leaves comments on lines of it. Each comment starts a thread, scoped to the repository and branch. Use `comments.py`, next to this file, to read and answer them. Run it anywhere inside the repository.

```bash
python3 ~/.claude/skills/gitsavvy-comments/comments.py list
```

This shows the open threads that wait for you, with the current line numbers, the commented lines and all messages. `list --all` includes those that wait for the user.

## Answering

1. Run `list`, and read the code around each comment before you act.
2. Do what the comment asks. If it's a question, answer it and don't change code.
3. Reply to every thread when you're done with it. The user sees the reply next to the code within a second.

```bash
python3 ~/.claude/skills/gitsavvy-comments/comments.py reply a1b2c3 --name claude <<'EOF'
Done. `parse()` now returns an empty list.
EOF
```

- Say what you changed, or why you didn't. Keep it to a few sentences.
- If a comment is unclear or you disagree, say so in the reply. The user will answer there.
- Backticks and line breaks work, other Markdown doesn't.

## Adding comments

Only when the user asks for comments, for example for a review:

```bash
python3 ~/.claude/skills/gitsavvy-comments/comments.py add src/parser.py 12-15 --name claude <<'EOF'
This drops the last row if the file has no trailing newline.
EOF
```

Line numbers are those of the file on disk. To answer an existing thread, use `reply`.

## Rules

- Never read or edit the JSON file behind this directly.
- Only the user resolves threads. Don't look for a way to do it, and don't ask for it.
- Pass your own name with `--name`.
- If a thread says that the user commented on it in a commit, they were looking at that version. Use `git show <commit>` to see it, but make changes in the working tree, and don't rewrite the commit.
- If a thread is marked as changed since, the line number is a guess. Rely on the commented lines it shows.
