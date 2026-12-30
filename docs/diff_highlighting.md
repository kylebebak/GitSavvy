# Syntax highlighting in diffs

All diff views color code like a normal file. The code is in `core/commands/diff_highlighter.py` and `core/commands/diff_files.py`. Of everything GitSavvy does, this has the biggest performance cost.

## How it works

1. Load both versions of each file whole, from git or from disk if unstaged. A hunk alone isn't enough: it may start within a docstring or comment.
2. Put them into two hidden views with the syntax of the file, so Sublime parses them.
3. Read the colors of the lines that are in the diff, and draw them as regions on the diff.

The part on screen is done first, while Sublime waits, so the colors don't flicker in. The rest runs on a background thread and pauses the UI only briefly to draw. The commit info panel does everything in the background, so moving through a list of commits stays fast.

A hunk keeps the plain diff colors if its file is over 1 MB, can't be loaded, or doesn't match the diff.

Sublime can only draw a region in a color that the color scheme defines. So we add a rule for each pair of text and background color to `Packages/User/GitSavvy/<name of the color scheme>`. You can delete these files, they are written again when needed.

`DIFF` views refresh each time they get focus. If neither the diff nor the colors have changed, we leave them alone, as otherwise the colors on the minimap would visibly disappear and come back. This check takes under 4 ms for a diff of 26,000 lines, where drawing everything again takes over 4 seconds.

Sublime doesn't restore regions after a restart, so diffs are colored again when you switch to their tab.

The inline diff view shows a whole file already, so it does all this on its own, in `core/commands/inline_diff.py`.

## Performance

Measured on an Apple M5 Max in December 2026, with commits of this repo:

| Commit | Diff | On-screen part ready | Everything done |
| --- | --- | --- | --- |
| `7b782a81` | 140 lines | 77 ms | 106 ms |
| `59a59a22` | 1,145 lines | 61 ms | 243 ms |
| `ae00752a` | 22,025 lines, 1,092 hunks | 15 ms | 2.2 s |

For small diffs, about half of the wait for the on-screen part is starting git. For the large one, almost everything is CPU work. In a separate run that took 2.1 s, the plugin host used 1.6 s of CPU, Sublime itself 1.5 s (they overlap), and git 0.1 s. By step:

| Step | Time |
| --- | --- |
| Parse and read the colors | 1.0 s |
| Fill the hidden views | 0.26 s |
| Find the changed characters | 0.17 s |
| Load files from git (8 calls) | 0.14 s |
| Draw | 0.03 s |

The remaining 0.4 s or so is our own Python code around these steps. While this ran, the UI was never blocked for more than about 10 ms after the first draw.

The time grows with the number of lines in the diff and the size of the changed files. If it gets too slow, set `diff_syntax_highlighting_max_lines`. Diffs with more lines than that get only the plain diff colors, and `0` turns syntax highlighting off.

## Scrolling

Scrolling in a highlighted diff costs more than in a normal tab, also after everything is drawn. Sublime draws the text of each colored region again, on every frame. This is the CPU time Sublime used per scroll step, on the same machine, in a small window with 25 lines on screen:

| Regions in the view | `59a59a22`, 1,145 lines | `98d17d9b`, 3,821 lines |
| --- | --- | --- |
| All | 14.5 ms | 9.7 ms |
| All, but none on the minimap | 12.5 ms | 7.9 ms |
| Only the red and green lines | 2.8 ms | 3.2 ms |
| None | 2.3 ms | 2.2 ms |

A normal Python tab with the text of `98d17d9b` took 2.3 ms. For smooth scrolling, a step must take less than 16.7 ms on a 60 Hz display, and less than 8.3 ms at 120 Hz.

- **The syntax colors on screen are what costs time.** The red and green backgrounds are almost free, and so are regions that aren't on screen. So the size of the diff matters little: the smaller diff above is slower, as its code has more colors per line.
- **Jumping to the top or bottom** costs about the same as a scroll step, 12 to 16 ms instead of 3 to 4 ms. The regions on the minimap are up to a third of that, if shown.
- **Merging regions doesn't help.** We add a new set of regions each time we draw, 224 of them for `98d17d9b`. With one set per color, 35, scrolling took as long.

So by default we hide the syntax colors on the minimap, and only show red and green there. This saves as much as hiding everything, at least 2 ms per step. To show them, set `hide_diff_syntax_highlighting_on_minimap` to `false` and switch to the tab of the diff again.

The inline diff view doesn't need this. It only draws regions on the changed lines, as Sublime itself colors the rest of the file. In the other diff views, unchanged lines need regions too.

If it's still too slow, `diff_syntax_highlighting_max_lines` makes scrolling fast again, but only for the diffs over the limit. Coloring fewer tokens would help too, but then the code has fewer colors.
