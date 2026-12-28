# qtile-tristack

TriStack is a tiling layout for [Qtile](https://qtile.org). It shows a fixed number of windows and
keeps the others hidden behind them. One key swaps the focused window for a hidden one, and the
other windows on screen stay where they are.

It is one file, `tristack.py`, tested with Qtile 0.37.1 on X11.

## How it arranges windows

Each visible window sits in a slot. The first slot takes half of the screen, and each later slot
takes half of what is left. The last slot takes the remainder. `num_stacks` sets how many slots
there are:

```
num_stacks=2          num_stacks=3          num_stacks=4
+-------+-------+     +-------+-------+     +-------+-------+
|       |       |     |       |   2   |     |       |   2   |
|   1   |   2   |     |   1   +-------+     |   1   +---+---+
|       |       |     |       |   3   |     |       | 3 | 4 |
+-------+-------+     +-------+-------+     +-------+---+---+
```

On a screen that is taller than it is wide, the first split is top and bottom instead.

A new window takes a free slot if there is one. Otherwise it takes the first slot, and the window
that was there is hidden.

When you close the focused window, the focus goes back to the window that had it before. If that
window is hidden, it takes the slot of the closed one.

## Install

Copy `tristack.py` next to your `config.py`:

```bash
git clone https://github.com/Chaos-AI-Projects/qtile-tristack.git
cp qtile-tristack/tristack.py ~/.config/qtile/
```

Then add the layout and some keys to `~/.config/qtile/config.py`:

```python
from libqtile.config import Key
from libqtile.lazy import lazy
from tristack import TriStack

mod = "mod4"

layouts = [
    TriStack(num_stacks=2, border_width=2, border_focus="#d75f5f", border_normal="#aaaaaa"),
]

# Add these to the keys you already have.
keys = [
    Key([mod], "j", lazy.layout.next(), desc="Focus the next slot"),
    Key([mod], "k", lazy.layout.previous(), desc="Focus the previous slot"),
    Key([mod, "shift"], "j", lazy.layout.up(), desc="Show the next hidden window in this slot"),
    Key([mod, "shift"], "k", lazy.layout.down(), desc="Show the previous hidden window in this slot"),
    Key([mod], "s", lazy.layout.client_to_next(), desc="Move the focused window between slots"),
    Key([mod], "equal", lazy.layout.add(), desc="One more slot"),
    Key([mod], "minus", lazy.layout.delete(), desc="One slot fewer"),
    Key([mod], "m", lazy.layout.toggle_max(), desc="One slot, or back to all of them"),
]
```

Reload the config with `qtile cmd-obj -o root -f reload_config`.

## Commands

TriStack binds no keys itself. These are its commands:

| Command | What it does |
| --- | --- |
| `next`, `previous` | Focus the next or previous slot. With one slot, they do what `up` and `down` do. |
| `up`, `down` | Replace the focused window with the next or previous hidden one. |
| `client_to_next` | Swap the focused window into the first slot. From the first slot, rotate all the visible windows by one slot. The focus stays on the window. |
| `add`, `delete` | Add a slot, or remove the last one. If the focused window was in it, that window moves to the slot before. One slot always stays. |
| `toggle_max` | Show the focused window alone, or go back to the earlier number of slots. The window is then in the first slot. |

A floating window is not in a slot. With one focused, `next`, `previous`, `up`, `down` and
`client_to_next` only move the focus back to a slot, and `toggle_max` shows the first slot alone.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `num_stacks` | `2` | Number of slots at the start. |
| `border_width` | `1` | Border width. |
| `border_focus` | `"#0000ff"` | Border colour of the focused window. |
| `border_normal` | `"#000000"` | Border colour of the other windows. |
| `margin` | `0` | Margin, as an int or a list of ints `[N E S W]`. |

`autosplit` and `fair` are accepted, because Qtile's Stack layout has them, but they do nothing here.

## StackTaskList

`tristack.py` also holds `StackTaskList`, a version of Qtile's `TaskList` widget. It puts an icon
before each window's name and marks which slot a visible window is in. It replaces the program's own
icon with an emoji, so the bar needs an emoji font.

```python
from tristack import StackTaskList

StackTaskList(markup_normal="{}")
```

Keep `markup_normal`, or set another `markup_` option, because the slot marks are Pango markup. The widget works only on
groups whose layout is TriStack.

## Debug log

The layout logs where it places each window to Qtile's own log, at debug level. Turn that on with
`qtile cmd-obj -o root -f debug`, and off again with `qtile cmd-obj -o root -f warning`.

## Tests

The unit tests drive the layout through Qtile's own group code with fake windows, so they need a
`python3` that can import `libqtile` but no display:

```bash
python3 -m unittest discover -s tests
```

`tests/e2e_xvfb.py` starts a real Qtile on Xvfb and opens real windows. It is optional, and it needs
`qtile` and `Xvfb` on the path:

```bash
python3 tests/e2e_xvfb.py
```

## Licence

Apache-2.0, in `LICENSE`, except for the parts taken from Qtile. The `TriStack` and `_StackMgr`
classes are adapted from Qtile's Stack layout, `libqtile/layout/stack.py`. Those parts keep Qtile's
MIT licence, in `LICENSE.qtile`.
