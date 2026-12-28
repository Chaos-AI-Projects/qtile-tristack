# SPDX-License-Identifier: Apache-2.0 AND MIT
#
# The TriStack and _StackMgr classes are adapted from Qtile's Stack layout,
# libqtile/layout/stack.py:
#   Copyright (c) 2008, Aldo Cortesi. All rights reserved.
#   Copyright (c) 2008-2026, the Qtile contributors. All rights reserved.
# Those parts stay under Qtile's MIT licence, in LICENSE.qtile. The rest is Apache-2.0, in LICENSE.
"""TriStack, a Qtile layout that shows a few windows and keeps the rest behind them."""

from dataclasses import dataclass
from libqtile.layout.base import Layout, _ClientList
from libqtile.widget import TaskList
from libqtile.command.base import expose_command
from libqtile.log_utils import logger

@dataclass
class Vector:
  x: int | float
  y: int | float
  def __mul__(self, f):
    return Vector(x=self.x * f.x, y=self.y * f.y)

  def __truediv__(self, f):
    return Vector(x=self.x / f.x, y=self.y / f.y)

  def __add__(self, f):
    return Vector(x=self.x + f.x, y=self.y + f.y)

  def __sub__(self, f):
    return Vector(x=self.x - f.x, y=self.y - f.y)

  def trans(self):
    return Vector(x=self.y, y=self.x)

  def __repr__(self):
    return f"({self.x}, {self.y})"

  def floor(self):
    return Vector(x=int(self.x), y=int(self.y))

  def ceiling(self):
    return Vector(x=int(self.x)+1, y=int(self.y)+1)


def bsp_seq(n, orientation):
  if n<0:
    return Vector(x=0,y=0), Vector(x=1,y=1)
  x = 2** ( (n+1) // 2)
  y = 2** (n // 2)
  if n%2 == 0:
    start = Vector(x=0, y=(x//2))
  else:
    start = Vector(x=(x// 2), y=0)

  if orientation%2 == 1:
    return start, Vector(x=x, y=y)
  else:
    return start.trans(), Vector(x=y, y=x)

def bsp(n, m, orientation):
  idx = m-n
  maxdim = bsp_seq(m, m+orientation)[1]
  rev_current = bsp_seq(idx, m + orientation)

  return ((maxdim - rev_current[1])/maxdim,
          (maxdim - rev_current[0])/maxdim)

class _StackMgr(_ClientList):
  num_stacks: int
  last_stacks: int

  def __init__(self, num_stacks):
    _ClientList.__init__(self)
    self.num_stacks = num_stacks
    self.last_stacks = num_stacks
    self.visibles = []

  @property
  def real_num_stacks(self):
    return min(self.num_stacks, len(self.clients))

  def __str__(self):
    return "_StackMgr: %d, %s" % (self.num_stacks, str([client.name for client in self.clients]))

  def findstack(self, client):
    self.trunc()
    self.fill()
    try:
      idx = self.visibles.index(client)
      return idx
    except ValueError:
      return self.num_stacks
    # idx = self.clients.index(client)
    # if idx < self.num_stacks:
    #   return idx
    # return self.num_stacks

  def fade_current(self, s, direction):
    # make current focused window invisible
    slots = self.num_stacks
    if s >= slots:
      return
    if slots >= len(self.clients):
      return
    cur_win = self.visibles[s]
    cur_win_pos = self.clients.index(cur_win)
    while True:
      if direction > 0:
        next_win_pos = (cur_win_pos + 1)%len(self.clients)
      else:
        next_win_pos = (cur_win_pos - 1)%len(self.clients)
      next_win = self.clients[next_win_pos]
      if next_win in self.visibles:
        cur_win_pos = next_win_pos
        continue
      break
    self.visibles[s] = next_win
    # if direction>0:
    #   self.clients[s], self.clients[slots] = self.clients[slots], self.clients[s]
    #   tmp = self.clients.pop(slots)
    #   self.clients.append(tmp)
    # else:
    #   self.clients[s], self.clients[-1] = self.clients[-1], self.clients[s]
    #   tmp = self.clients.pop(-1)
    #   self.clients.insert(slots, tmp)
    self.current_index = s
    self.fill()

  def popup(self, s):
    # swap current window with the first in visible list
    slots = self.real_num_stacks
    if s >= slots:
      return
    if s <= 0:
      return
    # self.clients[0], self.clients[s] = self.clients[s], self.clients[0]
    self.visibles[0], self.visibles[s] = self.visibles[s], self.visibles[0]
    self.current_index = 0

  def fill(self):
    for c in self.clients:
      if len(self.visibles) >= self.real_num_stacks:
        break
      if c not in self.visibles:
        self.visibles.append(c)

  def remove(self, client, previous=None):
    """Remove client and return the window to focus: previous, if there is one."""
    # Qtile also calls this for a floating window that went fullscreen. That
    # window was never added here.
    if client not in self.clients:
      return previous
    if client in self.visibles:
      if previous in self.clients and previous not in self.visibles:
        self.visibles[self.visibles.index(client)] = previous
      else:
        self.visibles.remove(client)
    self.clients.remove(client)
    if previous in self.clients:
      self.current_client = previous
    else:
      # keep the index on a client when the last one goes
      self.current_index = min(self.current_index, len(self.clients) - 1)
    return previous or self.current_client

  def trunc(self):
    if len(self.visibles)>self.num_stacks:
      del self.visibles[self.num_stacks:]

  def shrink(self, slots, s):
    # keep the window in slot s on screen: it takes the last slot left
    if slots <= s < len(self.visibles):
      self.visibles[slots - 1] = self.visibles[s]
    self.num_stacks = slots
    self.trunc()

  def inc(self):
    self.num_stacks+=1
    self.fill()

  def goto(self, client):
    if len(self.visibles)>0:
      self.visibles[0] = client
    else:
      self.visibles.append(client)
    # offset = self.clients.index(client)
    # tmp =  self.clients.pop(offset)
    # self.clients.insert(0, client)

  def rotate(self):
    slots = self.real_num_stacks
    if slots < 2:
      return
    self.visibles[1:], self.visibles[0] = self.visibles[0:-1], self.visibles[-1]
    # tmp = self.clients.pop(slots-1)
    # self.clients.insert(0, tmp)

  def current(self, s):
    if s >= self.real_num_stacks:
      return self.current_client
    else:
      return self.visibles[s]

  def next_stack(self, s):
    return (s + 1) % self.real_num_stacks

  def prev_stack(self, s):
    return (s - 1) % self.real_num_stacks

  def info(self):
    info = _ClientList.info(self)
    info["size"] = self.num_stacks
    return info

  def toggle_max(self, s):
    if self.num_stacks == 1:
      self.num_stacks = self.last_stacks
    else:
      self.last_stacks = self.num_stacks
      self.shrink(1, s)

class TriStack(Layout):
  defaults = [
      ("border_focus", "#0000ff", "Border colour(s) for the focused window."),
      ("border_normal", "#000000", "Border colour(s) for un-focused windows."),
      ("border_width", 1, "Border width."),
      ("autosplit", False, "Auto split all new stacks."),
      ("num_stacks", 2, "Number of stacks."),
      ("fair", False, "Add new windows to the stacks in a round robin way."),
      ("margin", 0, "Margin of the layout (int or list of ints [N E S W])"),
  ]

  def __init__(self, **config):
    Layout.__init__(self, **config)
    self.add_defaults(TriStack.defaults)
    if self.num_stacks <= 0:
      # Catch stupid mistakes early and generate a useful message
      raise ValueError("num_stacks must be at least 1")
    self.stacks = _StackMgr(self.num_stacks)

  @property
  def current_stack(self):
    return self.current_stack_offset

  @property
  def current_stack_offset(self):
    return self.stacks.findstack(self.group.current_window)

  @property
  def clients(self):
    client_list = []
    for client in self.stacks.clients:
      client_list.append(client)
    return client_list

  def clone(self, group):
    c = Layout.clone(self, group)
    # These are mutable
    c.stacks = _StackMgr(self.num_stacks)
    return c

  def focus_visible(self, s):
    # s is not a visible slot when the focused window is floating or missing
    visibles = self.stacks.visibles
    if not visibles:
      return
    if s >= len(visibles):
      s = 0
    self.group.focus(visibles[s], False)

  def next_stack(self):
    if not self.clients:
      return
    c = self.current_stack_offset
    n = self.stacks.next_stack(c)
    self.group.focus(self.stacks.visibles[n], True)
    self.group.layout_all()


  def previous_stack(self):
    if not self.clients:
      return
    n = self.stacks.prev_stack(self.current_stack_offset)
    self.group.focus(self.stacks.visibles[n], True)
    self.group.layout_all()

  def focus(self, client):
    s = self.stacks.findstack(client)
    if s == self.stacks.num_stacks:
      self.stacks.goto(client)

  def focus_first(self):
    self.stacks.focus_first()

  def focus_last(self):
    self.stacks.focus_last()

  def focus_next(self):
    self.next_stack()

  def focus_previous(self):
    self.previous_stack()

  def add_client(self, client):
    self.stacks.add_client(client)

  def previous_window(self):
    # Qtile takes a closed window out of the history before it calls remove
    for win in reversed(self.group.focus_history):
      if not win.minimized:
        return win
    return None

  def remove(self, client):
    return self.stacks.remove(client, self.previous_window())

  def find_stack_pos(self, client):
    # ◻ ◧ ◨ ◳ ◲
    # ▝ ▗ ▐ ▌
    symbs = "▝▗▐▌"
    delim = "│"
    idx = self.stacks.findstack(client)
    real_num_stacks = self.stacks.real_num_stacks
    if idx == 0:
      if real_num_stacks > 1:
        return "◧"
      else:
        return " "
    if real_num_stacks == 1:
      return ""
    if idx == 1:
      if real_num_stacks == 2:
        return "◨"
      else:
        return "◳"
    if idx >= real_num_stacks:
      return ""
    return "◲"

  def configure(self, client, screen_rect):

    i = self.stacks.findstack(client)

    if i >= self.stacks.real_num_stacks:
      client.hide()
      return

    if client.has_focus:
        px = self.border_focus
    else:
        px = self.border_normal

    orientation = 0 if screen_rect.width>=screen_rect.height else 1
    c_abs_start, c_abs_end = bsp(i, self.stacks.real_num_stacks - 1, orientation)

    s_start = Vector(x=screen_rect.x, y=screen_rect.y)
    s_geom = Vector(x=screen_rect.width, y=screen_rect.height)
    bdr_geom = Vector(x=self.border_width, y=self.border_width)
    double = Vector(x=2, y=2)

    c_start = (s_start + c_abs_start * s_geom + bdr_geom).ceiling()
    c_geom = ((c_abs_end - c_abs_start) * s_geom - double*bdr_geom).floor() - Vector(x=2, y=4)

    logger.debug("%dx%d+%d+%d: slot %d of %d at %s, size %s",
                 screen_rect.width, screen_rect.height, screen_rect.x, screen_rect.y,
                 i, self.stacks.real_num_stacks, c_start, c_geom)

    client.place(
            c_start.x,
            c_start.y,
            c_geom.x,
            c_geom.y,
            self.border_width,
            px,
            margin=self.margin,
        )
    client.unhide()

  def get_windows(self):
    return self.clients

  @expose_command
  def down(self):
    """Switch to the next window in this stack"""
    s = self.current_stack_offset
    self.stacks.fade_current(s, -1)
    self.focus_visible(s)

  @expose_command
  def up(self):
    """Switch to the next window in this stack"""
    s = self.current_stack_offset
    self.stacks.fade_current(s, 1)
    self.focus_visible(s)

  @expose_command
  def delete(self):
    if self.stacks.num_stacks > 1:
      self.stacks.shrink(self.stacks.num_stacks - 1, self.current_stack_offset)
      self.group.layout_all()

  @expose_command
  def add(self):
    self.stacks.inc()
    self.group.layout_all()

  @expose_command
  def toggle_max(self):
    self.stacks.toggle_max(self.current_stack_offset)
    self.group.layout_all()

  @expose_command
  def next(self):
    """Focus next stack"""
    if self.stacks.num_stacks > 1:
      return self.next_stack()
    else:
      return self.up()

  @expose_command
  def previous(self):
    """Focus previous stack"""
    if self.stacks.num_stacks > 1:
      return self.previous_stack()
    else:
      return self.down()

  @expose_command
  def client_to_next(self):
    """Send the current client to the next stack"""
    if not self.clients:
      return
    s = self.current_stack_offset
    if s >0:
      self.stacks.popup(s)
      self.focus_visible(0)
    else:
      self.stacks.rotate()
      self.focus_visible(1)

  @expose_command
  def info(self):
    d = Layout.info(self)
    d["stacks"] = self.stacks.info()
    d["current_stack"] = self.current_stack_offset
    d["clients"] = [c.name for c in self.clients]
    return d

class StackTaskList(TaskList):
  def __init__(self, **config):
    TaskList.__init__(self, **config)
    self.icon_size = 0

  def get_taskname(self, window):
    taskname = super().get_taskname(window)
    wm_classes = window.get_wm_class()
    icon = get_icon(wm_classes)
    prefix = self.bar.screen.group.layout.find_stack_pos(window)
    if prefix:
      return f"""<span bgcolor="#585858">{prefix} {icon} {taskname}</span>"""
    else:
      return f"{icon} {taskname}"

def get_icon(wm_classes):
  """
  Maps a WM_CLASS string (e.g., 'google-chrome', 'code') to a Unicode icon.
  Returns a default icon if no match is found.
  """
  if not wm_classes:
    return "🧩"

  # Define the mapping
  ICON_MAP = {
    # --- Browsers ---
      "google-chrome": "🌐",
      "chromium": "🌐",
      "firefox": "🦊",

      # --- Terminals ---
      "gnome-terminal": "💻",
      "alacritty": "💻",
      "kitty": "💻",
      "xterm": "💻",
      "urxvt": "💻",

      # --- Editors / IDEs ---
      "code": "📝",          # VS Code
      "vscode": "📝",
      "cursor": "📝",
      "vim": "📝",
      "nvim": "📝",         # Neovim
      "neovim": "📝",
      "emacs": "📝",
      "sublime_text": "📄",
      "pycharm": "📝",
      "intellij": "📝",
      "eclipse": "📝",
      "atom": "📝",
  }

  for wm_class in wm_classes:
    name = wm_class.lower()
    if name in ICON_MAP:
      return ICON_MAP[name]

    for key, icon in ICON_MAP.items():
      if key in name:
        return icon

  return "🧩"
