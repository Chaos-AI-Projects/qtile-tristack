"""Real Qtile on Xvfb, x11 backend, with a config that has only TriStack in it.

Optional, because it needs Qtile, Xvfb and xcffib installed. unittest discovery skips it.
Run from the project directory:
    python3 tests/e2e_xvfb.py
It exits 0 when every check passes, 1 when one fails, and 2 when Qtile does not start.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import xcffib
import xcffib.xproto as xp
from libqtile.command.client import InteractiveCommandClient
from libqtile.command.interface import IPCCommandInterface
from libqtile.ipc import Client

PROJECT = Path(__file__).resolve().parent.parent
DISPLAY = os.environ.get("TRISTACK_TEST_DISPLAY", ":77")
CONFIG = """
from libqtile import bar
from libqtile.config import Group, Screen
from tristack import StackTaskList, TriStack

groups = [Group("1")]
layouts = [TriStack(num_stacks=2, border_width=2)]
screens = [Screen(top=bar.Bar([StackTaskList(markup_normal="{}")], 24))]
keys = []
"""

failures = []


def check(name, ok, detail=""):
    print("ok  " if ok else "FAIL", name, detail)
    if not ok:
        failures.append(name)


def start_qtile(home, sock, out):
    config = home / ".config" / "qtile"
    config.mkdir(parents=True)
    (home / "run").mkdir()
    (config / "config.py").write_text(CONFIG)
    shutil.copy(PROJECT / "tristack.py", config)
    env = dict(
        os.environ, HOME=str(home), DISPLAY=DISPLAY, XDG_SESSION_TYPE="x11",
        XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / "data"),
        XDG_CACHE_HOME=str(home / "cache"), XDG_RUNTIME_DIR=str(home / "run"))
    env.pop("WAYLAND_DISPLAY", None)
    return subprocess.Popen(["qtile", "start", "-b", "x11", "-s", str(sock)], env=env,
                            stdout=out, stderr=subprocess.STDOUT)


def connect(sock):
    for _ in range(40):
        time.sleep(0.5)
        try:
            c = InteractiveCommandClient(IPCCommandInterface(Client(str(sock))))
            c.status()
            return c
        except Exception as e:
            error = e
    print("Qtile did not start:", error)
    return None


class Windows:
    def __init__(self):
        self.conn = xcffib.connect(display=DISPLAY)
        self.root = self.conn.get_setup().roots[0]

    def atom(self, name):
        return self.conn.core.InternAtom(False, len(name), name).reply().atom

    def open(self, dialog=False):
        w = self.conn.generate_id()
        self.conn.core.CreateWindow(
            self.root.root_depth, w, self.root.root, 10, 10, 300, 200, 0,
            xp.WindowClass.InputOutput, self.root.root_visual, 0, [])
        if dialog:
            self.conn.core.ChangeProperty(
                xp.PropMode.Replace, w, self.atom("_NET_WM_WINDOW_TYPE"), xp.Atom.ATOM, 32, 1,
                [self.atom("_NET_WM_WINDOW_TYPE_DIALOG")])
        self.conn.core.MapWindow(w)
        self.conn.flush()
        time.sleep(0.5)
        return w

    def close(self, w):
        self.conn.core.DestroyWindow(w)
        self.conn.flush()
        time.sleep(0.7)


def scenario(c):
    x = Windows()
    a, b = x.open(), x.open()
    left, right = c.window[a].info(), c.window[b].info()
    check("two windows share the screen side by side",
          left["x"] < right["x"] and left["y"] == right["y"], (left["x"], right["x"]))

    dialog = x.open(dialog=True)
    check("the dialog floats", c.window[dialog].info()["floating"])
    try:
        c.layout.up()
        error = ""
    except Exception as e:
        error = str(e).strip().splitlines()[-1]
    check("up with a floating window focused", not error, error)

    c.window[dialog].focus()
    c.window[dialog].enable_fullscreen()
    time.sleep(0.3)
    check("the dialog goes fullscreen", c.window[dialog].info()["fullscreen"])
    x.close(dialog)
    ids = [w["id"] for w in c.windows()]
    check("the closed dialog is gone", dialog not in ids and a in ids and b in ids, ids)

    x.open()
    c.layout.up()
    for key in ("client_to_next", "client_to_next", "next", "toggle_max", "toggle_max", "next",
                "delete"):
        before = c.window.info()["id"]
        getattr(c.layout, key)()
        time.sleep(0.2)
        after = c.window.info()["id"]
        check(f"{key}: the focused window is on screen", c.window[after].is_visible())
        if key != "next":
            check(f"{key}: the focus stays on its window", after == before, (before, after))

    while c.windows():
        x.close(c.windows()[0]["id"])
    while c.layout.info()["stacks"]["size"] < 3:
        c.layout.add()
    first, second, third = x.open(), x.open(), x.open()
    for w in (first, third):
        c.window[w].focus()
        check("the window takes the focus", c.window.info()["id"] == w)
    x.close(third)
    now = c.window.info()["id"]
    check("closing a window gives the focus back to the one before it",
          now == first, (now, [first, second, third]))


def main():
    home = Path(tempfile.mkdtemp(prefix="tristack-e2e-"))
    log = home / "out.log"
    xvfb = subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", "1000x800x24"],
                            stderr=subprocess.DEVNULL)
    qtile = None
    try:
        time.sleep(2)
        with open(log, "w") as out:
            qtile = start_qtile(home, home / "sock", out)
        c = connect(home / "sock")
        if c is None:
            print(log.read_text())
            return 2
        scenario(c)
        qtile_log = home / "data" / "qtile" / "qtile.log"
        text = log.read_text() + (qtile_log.read_text() if qtile_log.exists() else "")
        errors = sorted(set(re.findall(r"^\w+Error.*", text, re.M)))
        check("Qtile logged no error", not errors, errors)
    finally:
        for process in (qtile, xvfb):
            if process:
                process.terminate()
                process.wait()
        shutil.rmtree(home, ignore_errors=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
