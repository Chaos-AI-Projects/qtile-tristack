"""Drive TriStack through libqtile's own Group, with fake windows.

Run from the project directory with a python3 that can import libqtile:
    python3 -m unittest discover -s tests
"""
import contextlib
import itertools
import signal
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from libqtile import layout
from libqtile.config import ScreenRect
from libqtile.group import _Group

from tristack import StackTaskList, TriStack, bsp_seq, get_icon


class FakeWindow:
    """The float/fullscreen part of libqtile.backend.x11.window.Window."""
    can_steal_focus = True
    wants_to_fullscreen = False
    minimized = False

    def __init__(self, name):
        self.name = self.wid = name
        self.group = None
        self.state = "tiled"
        self.visible = False

    def __repr__(self):
        return self.name

    @property
    def floating(self):
        return self.state != "tiled"

    @property
    def fullscreen(self):
        return self.state == "fullscreen"

    def to(self, state):
        # Same order as x11: the new state is set, then the group is told.
        self.state = state
        self.group.mark_floating(self, self.floating)

    @property
    def has_focus(self):
        return self.group is not None and self.group.current_window is self

    def focus(self, warp=False):
        pass

    def hide(self):
        self.visible = False

    def unhide(self):
        self.visible = True

    def place(self, x, y, width, height, border_width, border_colour, margin=None):
        self.placed = (x, y, width, height)
        self.border = (border_width, border_colour)
        self.margin = margin


class NoFloatRules(layout.Floating):
    def match(self, win):
        return False

    def layout(self, windows, screen_rect):
        pass


class LayoutTest(unittest.TestCase):
    def make(self, tiled, num_stacks=2, rect=(0, 0, 1000, 800), **config):
        screen = types.SimpleNamespace(get_rect=lambda: ScreenRect(*rect), index=0)
        qtile = types.SimpleNamespace(
            core=types.SimpleNamespace(masked=contextlib.nullcontext, clear_focus=lambda: None),
            config=types.SimpleNamespace(auto_fullscreen=True, focus_previous_on_window_remove=False,
                                         cursor_warp=False),
            current_screen=screen, _drag=None, widget_has_keyboard=lambda: False)
        g = _Group("1")
        g._configure([TriStack(num_stacks=num_stacks, **config)], NoFloatRules(), qtile)
        g.screen = screen
        wins = [FakeWindow(n) for n in tiled]
        for w in wins:
            g.add(w)
        return g, wins

    def slots(self, g):
        """The names in the slots, first slot first."""
        return "".join(w.name for w in g.layout.stacks.visibles)

    def add_floating(self, g, name="dialog"):
        w = FakeWindow(name)
        w.state = "floating"
        g.add(w)
        self.assertIs(g.current_window, w)
        return w


class ErrorsTest(LayoutTest):
    # ValueError: list.remove(x): x not in list

    def test_close_window_that_went_from_floating_to_fullscreen(self):
        g, (a, b) = self.make("ab")
        w = self.add_floating(g)
        w.to("fullscreen")
        g.remove(w)
        self.assertEqual(g.windows, [a, b])
        self.assertIsNone(w.group)
        self.assertIs(g.current_window, b)
        self.assertEqual(set(g.layout.clients), {a, b})

    def test_remove_of_a_window_never_added_returns_none(self):
        g, _ = self.make("ab")
        g.focus_history = []
        self.assertIsNone(g.layout.remove(FakeWindow("stranger")))
        self.assertEqual(len(g.layout.clients), 2)

    def test_close_tiled_window_that_went_fullscreen(self):
        g, (a, b) = self.make("ab")
        b.to("fullscreen")
        g.remove(b)
        self.assertEqual(g.layout.clients, [a])
        self.assertIs(g.current_window, a)

    # IndexError on togroup: the current index outlives the last window

    def test_remove_last_window_while_it_is_current(self):
        g, (a, b, c) = self.make("abc")
        g.layout.stacks.current_index = 2
        last = g.layout.stacks.clients[2]
        g.remove(last)
        self.assertNotIn(last, g.layout.clients)
        self.assertIn(g.current_window, g.layout.clients)

    def test_with_no_focus_history_a_middle_window_hands_focus_to_the_one_after_it(self):
        g, _ = self.make("abc")
        g.focus_history = []
        s = g.layout.stacks
        s.current_index = 1
        after = s.clients[2]
        self.assertIs(g.layout.remove(s.clients[1]), after)

    def test_every_window_can_be_moved_away_after_up_and_next(self):
        for presses in (["up"], ["next"], ["next", "up"], ["next", "up", "up"], ["next", "down"]):
            with self.subTest(presses=presses):
                g, wins = self.make("abcd")
                for p in presses:
                    getattr(g.layout, p)()
                while g.windows:
                    g.remove(g.current_window)
                self.assertEqual(g.layout.clients, [])
                self.assertIsNone(g.current_window)

    # IndexError on up and next: the focused window is not in the stacks

    def test_keys_with_a_floating_window_focused_go_back_to_the_stacks(self):
        for num_stacks in (1, 2):
            for count in (1, 2, 3):
                for key in ("up", "down", "next", "previous", "client_to_next"):
                    with self.subTest(key=key, num_stacks=num_stacks, count=count):
                        g, wins = self.make("abc"[:count], num_stacks)
                        self.add_floating(g)
                        getattr(g.layout, key)()
                        self.assertIn(g.current_window, wins)
                        self.assertTrue(g.current_window.visible)

    def test_keys_on_an_empty_group_do_nothing(self):
        for num_stacks in (1, 2):
            for key in ("up", "down", "next", "previous", "client_to_next"):
                with self.subTest(key=key, num_stacks=num_stacks):
                    g, _ = self.make("", num_stacks)
                    getattr(g.layout, key)()
                    self.assertIsNone(g.current_window)

    def test_with_no_focus_history_the_last_window_hands_focus_to_the_one_before_it(self):
        g, _ = self.make("abc")
        g.focus_history = []
        s = g.layout.stacks
        s.current_index = 2
        before = s.clients[1]
        self.assertIs(g.layout.remove(s.clients[2]), before)

    def test_focus_on_a_layout_with_no_windows(self):
        g, _ = self.make("")
        w = FakeWindow("w")
        g.layout.focus(w)
        self.assertEqual(g.layout.stacks.visibles, [w])

    # Behaviour that must not change

    def test_up_still_swaps_the_focused_slot(self):
        g, (a, b, c) = self.make("abc")
        shown = [w for w in (a, b, c) if w.visible]
        self.assertEqual(len(shown), 2)
        hidden = next(w for w in (a, b, c) if not w.visible)
        g.layout.up()
        self.assertIs(g.current_window, hidden)

    def test_next_still_cycles_the_visible_slots(self):
        g, (a, b) = self.make("ab")
        self.assertIs(g.current_window, b)
        g.layout.next()
        self.assertIs(g.current_window, a)
        g.layout.next()
        self.assertIs(g.current_window, b)


class CloseTest(LayoutTest):
    """Closing the focused window gives the focus back to the window that had it before."""

    def focus(self, g, *wins):
        for w in wins:
            g.focus(w)
            self.assertIs(g.current_window, w)

    def test_focus_goes_back_to_a_visible_window(self):
        for order in itertools.permutations(range(3)):
            with self.subTest(order=order):
                g, wins = self.make("abc", 3)
                other, before, closed = (wins[i] for i in order)
                self.focus(g, other, before, closed)
                g.remove(closed)
                self.assertIs(g.current_window, before)
                self.assertTrue(before.visible)

    def test_a_hidden_window_comes_back_in_the_slot_of_the_closed_one(self):
        g, (a, b, c, d) = self.make("abcd")
        self.assertEqual(self.slots(g), "db")
        g.focus_history = [b, c, a, d]
        g.remove(d)
        self.assertEqual(self.slots(g), "ab")
        self.assertIs(g.current_window, a)

        g, (a, b, c, d) = self.make("abcd")
        g.focus_history = [c, d, a, b]
        g.remove(b)
        self.assertEqual(self.slots(g), "da")
        self.assertIs(g.current_window, a)
        self.assertTrue(a.visible)
        self.assertFalse(c.visible)

    def test_closing_one_after_another_walks_back_through_the_history(self):
        for num_stacks in (1, 2, 3):
            with self.subTest(num_stacks=num_stacks):
                g, (a, b, c, d) = self.make("abcd", num_stacks)
                self.focus(g, c, a, d, b)
                seen = []
                while g.windows:
                    seen.append(g.current_window)
                    self.assertTrue(g.current_window.visible)
                    g.remove(g.current_window)
                self.assertEqual(seen, [b, d, a, c])
                self.assertIsNone(g.current_window)
                self.assertEqual(self.slots(g), "")

    def test_closing_a_window_without_the_focus_leaves_the_focus(self):
        g, (a, b, c) = self.make("abc")
        self.assertEqual(self.slots(g), "cb")
        g.remove(b)
        self.assertIs(g.current_window, c)
        self.assertEqual(self.slots(g), "ca")

    def test_the_list_position_follows_the_focus(self):
        g, (a, b, c) = self.make("abc")
        self.focus(g, a, c)
        g.remove(c)
        self.assertIs(g.layout.stacks.current_client, a)

    def test_closing_a_floating_window_gives_the_focus_back(self):
        g, (a, b, c) = self.make("abc", 3)
        self.focus(g, a)
        g.remove(self.add_floating(g))
        self.assertIs(g.current_window, a)

    def test_focus_goes_back_to_a_floating_window(self):
        g, (a, b) = self.make("ab")
        first, second = self.add_floating(g, "first"), self.add_floating(g, "second")
        self.focus(g, second, b)
        g.remove(b)
        self.assertIs(g.current_window, second)

    def test_a_fullscreen_window_that_was_floating_gives_the_focus_back(self):
        g, (a, b) = self.make("ab")
        self.add_floating(g, "other")
        self.focus(g, a)
        w = self.add_floating(g)
        w.to("fullscreen")
        g.remove(w)
        self.assertIs(g.current_window, a)

    def test_a_minimized_window_does_not_get_the_focus(self):
        g, (a, b, c) = self.make("abc")
        self.focus(g, b, a)
        a.minimized = True
        a.to("minimized")
        self.focus(g, c)
        g.remove(c)
        self.assertIs(g.current_window, b)

    def test_a_window_that_starts_to_float_keeps_the_focus(self):
        g, (a, b, c) = self.make("abc")
        c.to("floating")
        self.assertIs(g.current_window, c)
        self.assertEqual(self.slots(g), "ba")


class AllFullscreenTest(LayoutTest):
    """Qtile lays out no fullscreen window, so nothing trims the slots before the next key."""

    def press(self, g, key):
        """Press a key, and fail instead of waiting for ever if the layout loops."""
        def stop(signum, frame):
            raise AssertionError(f"{key} did not return")
        old = signal.signal(signal.SIGALRM, stop)
        signal.setitimer(signal.ITIMER_REAL, 0.2)
        try:
            getattr(g.layout, key)()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def check_keys(self, make_group, num_stacks, keys):
        for key in keys:
            with self.subTest(key=key, num_stacks=num_stacks):
                g = make_group(num_stacks)
                before = g.current_window
                self.press(g, key)
                self.assertEqual(len(self.slots(g)), num_stacks)
                self.assertIsNot(g.current_window, before)
                self.assertIn(g.current_window, g.layout.stacks.visibles)

    def after_closing_the_focused_window(self, num_stacks):
        g, wins = self.make("abcde"[:num_stacks + 2], num_stacks)
        for w in wins:
            w.to("fullscreen")
        g.remove(g.current_window)
        return g

    def opened_fullscreen(self, num_stacks):
        g, _ = self.make("", num_stacks)
        for name in "abcde"[:num_stacks + 1]:
            w = FakeWindow(name)
            w.state = "fullscreen"
            g.add(w)
        self.assertLess(len(self.slots(g)), num_stacks)
        return g

    def test_keys_after_closing_the_focused_window(self):
        for num_stacks in (1, 2, 3):
            self.check_keys(self.after_closing_the_focused_window, num_stacks, ("up", "down"))
        self.check_keys(self.after_closing_the_focused_window, 1, ("next", "previous"))

    def test_keys_when_the_windows_open_fullscreen(self):
        for num_stacks in (1, 2, 3):
            self.check_keys(self.opened_fullscreen, num_stacks, ("up", "down"))
        self.check_keys(self.opened_fullscreen, 1, ("next", "previous"))

    def test_fill_keeps_the_slots_in_use_and_adds_only_what_is_missing(self):
        g, (a, b, c, d) = self.make("abcd", 3)
        s = g.layout.stacks
        s.visibles = [b]
        s.fill()
        self.assertEqual(s.visibles, [b, d, c])


class GeometryTest(LayoutTest):
    """Each window's x, y, width and height, with an offset screen and a 2 pixel border."""

    def placed(self, count, width, height):
        g, wins = self.make("abcde"[:count], count, rect=(10, 20, width, height), border_width=2)
        return [w.placed for w in g.layout.stacks.visibles]

    def test_wide_screen(self):
        self.assertEqual(self.placed(1, 1000, 800), [(13, 23, 994, 792)])
        self.assertEqual(self.placed(2, 1000, 800), [(13, 23, 494, 792), (513, 23, 494, 792)])
        self.assertEqual(self.placed(3, 1000, 800),
                         [(13, 23, 494, 792), (513, 23, 494, 392), (513, 423, 494, 392)])
        self.assertEqual(self.placed(4, 1000, 800),
                         [(13, 23, 494, 792), (513, 23, 494, 392),
                          (513, 423, 244, 392), (763, 423, 244, 392)])
        self.assertEqual(self.placed(5, 1000, 800),
                         [(13, 23, 494, 792), (513, 23, 494, 392), (513, 423, 244, 392),
                          (763, 423, 244, 192), (763, 623, 244, 192)])

    def test_tall_screen(self):
        self.assertEqual(self.placed(2, 800, 1000), [(13, 23, 794, 492), (13, 523, 794, 492)])
        self.assertEqual(self.placed(4, 800, 1000),
                         [(13, 23, 794, 492), (13, 523, 394, 492),
                          (413, 523, 394, 242), (413, 773, 394, 242)])

    def test_a_square_screen_splits_left_and_right(self):
        self.assertEqual(self.placed(2, 800, 800), [(13, 23, 394, 792), (413, 23, 394, 792)])

    def test_a_negative_step_is_the_whole_area(self):
        start, size = bsp_seq(-1, 0)
        self.assertEqual((start.x, start.y, size.x, size.y), (0, 0, 1, 1))

    def test_borders_and_margin(self):
        g, (a, b) = self.make("ab", border_width=3, border_focus="#111111",
                              border_normal="#222222", margin=5)
        self.assertIs(g.current_window, b)
        self.assertEqual((a.border, b.border), ((3, "#222222"), (3, "#111111")))
        self.assertEqual(a.margin, 5)


class CommandsTest(LayoutTest):
    def test_up_and_down_walk_the_hidden_windows_and_wrap(self):
        g, _ = self.make("abcd")
        self.assertEqual(self.slots(g), "db")
        for key, slots in [("up", "cb"), ("up", "ab"), ("up", "db"),
                           ("down", "ab"), ("down", "cb"), ("down", "db")]:
            getattr(g.layout, key)()
            self.assertEqual(self.slots(g), slots)
            self.assertEqual(g.current_window.name, slots[0])

    def test_up_with_nothing_hidden_changes_nothing(self):
        g, (a, b) = self.make("ab")
        g.layout.up()
        self.assertEqual(self.slots(g), "ab")
        self.assertIs(g.current_window, b)

    def test_next_and_previous_go_round_the_slots(self):
        g, _ = self.make("abcd", 3)
        self.assertEqual(self.slots(g), "dbc")
        for key, order in (("next", "bcd"), ("previous", "cbd")):
            for name in order:
                getattr(g.layout, key)()
                self.assertEqual(g.current_window.name, name)
        self.assertEqual(self.slots(g), "dbc")

    def test_next_and_previous_with_one_slot_change_the_window(self):
        g, _ = self.make("abc", 1)
        self.assertEqual(self.slots(g), "c")
        for key, slots in [("next", "b"), ("next", "a"), ("previous", "b"), ("previous", "c")]:
            getattr(g.layout, key)()
            self.assertEqual(self.slots(g), slots)

    def test_add_and_delete(self):
        g, _ = self.make("abcd", 1)
        for key, count in [("add", 2), ("add", 3), ("delete", 2), ("delete", 1), ("delete", 1)]:
            getattr(g.layout, key)()
            self.assertEqual(g.layout.stacks.num_stacks, count)
            self.assertEqual(sum(w.visible for w in g.windows), count)

    def test_toggle_max_and_back(self):
        for num_stacks in (2, 3):
            with self.subTest(num_stacks=num_stacks):
                g, _ = self.make("abcd", num_stacks)
                first = self.slots(g)[0]
                g.layout.toggle_max()
                self.assertEqual(self.slots(g), first)
                g.layout.toggle_max()
                self.assertEqual(len(self.slots(g)), num_stacks)

    def test_client_to_next_from_the_first_slot_rotates(self):
        g, _ = self.make("ab")
        g.focus(g.layout.stacks.visibles[0])
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "ba")
        g, _ = self.make("abcd", 3)
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "cdb")

    def test_rotate_moves_every_slot_by_one(self):
        g, _ = self.make("abcd", 3)
        g.layout.stacks.rotate()
        self.assertEqual(self.slots(g), "cdb")

    def test_client_to_next_from_a_later_slot_swaps_with_the_first(self):
        g, _ = self.make("abcd", 3)
        g.layout.next()
        g.layout.stacks.current_index = 2
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "bdc")
        self.assertEqual(g.layout.stacks.current_index, 0)

    def test_popup_of_the_first_slot_does_nothing(self):
        g, _ = self.make("abc")
        s = g.layout.stacks
        s.current_index = 1
        s.popup(0)
        self.assertEqual(s.current_index, 1)

    def test_only_next_and_previous_warp_the_cursor(self):
        g, _ = self.make("abcd")
        for key, warp in [("next", True), ("previous", True), ("up", False), ("down", False),
                          ("client_to_next", False)]:
            with self.subTest(key=key), mock.patch.object(g, "focus", wraps=g.focus) as focus:
                getattr(g.layout, key)()
                self.assertEqual([c.args[1] for c in focus.call_args_list], [warp])

    def test_current_window_of_a_slot(self):
        g, (a, b, c) = self.make("abc")
        s = g.layout.stacks
        self.assertIs(s.current(1), s.visibles[1])
        self.assertIs(s.current(2), s.current_client)

    def test_info(self):
        g, _ = self.make("abc")
        info = g.layout.info()
        self.assertEqual(info["clients"], ["c", "b", "a"])
        self.assertEqual(info["stacks"]["size"], 2)
        self.assertEqual(info["current_stack"], 0)


class KeepFocusTest(LayoutTest):
    """The commands that move windows or change the slots leave the focus where it was."""

    def check_kept(self, g, win):
        self.assertIs(g.current_window, win)
        self.assertTrue(win.visible)
        self.assertEqual({w for w in g.windows if w.visible}, set(g.layout.stacks.visibles))

    def test_client_to_next_from_the_first_slot_follows_the_window(self):
        g, (a, b, c, d) = self.make("abcd")
        g.layout.up()
        self.assertEqual(self.slots(g), "cb")
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "bc")
        self.check_kept(g, c)

    def test_client_to_next_from_a_later_slot_follows_the_window(self):
        g, (a, b, c, d) = self.make("abcd", 3)
        g.layout.previous()
        self.assertEqual(self.slots(g), "dbc")
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "cbd")
        self.check_kept(g, c)

    def test_client_to_next_with_a_floating_window_focused_moves_nothing(self):
        g, _ = self.make("abcd")
        g.layout.up()
        self.assertEqual(self.slots(g), "cb")
        self.add_floating(g)
        g.layout.client_to_next()
        self.assertEqual(self.slots(g), "cb")
        self.assertEqual(g.current_window.name, "c")

    def test_toggle_max_shows_the_focused_window(self):
        g, (a, b, c) = self.make("abc")
        g.layout.next()
        self.assertEqual(self.slots(g), "cb")
        g.layout.toggle_max()
        self.assertEqual(self.slots(g), "b")
        self.check_kept(g, b)
        g.layout.toggle_max()
        self.assertEqual(self.slots(g), "bc")
        self.check_kept(g, b)

    def test_toggle_max_goes_back_to_the_number_of_slots_it_left(self):
        g, _ = self.make("abcd")
        g.layout.add()
        g.layout.toggle_max()
        g.layout.toggle_max()
        self.assertEqual(len(self.slots(g)), 3)

    def test_delete_moves_the_focused_window_to_the_new_last_slot(self):
        g, (a, b, c, d) = self.make("abcd", 3)
        g.layout.previous()
        self.assertEqual(self.slots(g), "dbc")
        g.layout.delete()
        self.assertEqual(self.slots(g), "dc")
        self.check_kept(g, c)
        g.layout.delete()
        self.assertEqual(self.slots(g), "c")
        self.check_kept(g, c)

    def test_delete_leaves_the_other_slots_alone(self):
        g, (a, b, c, d) = self.make("abcd", 3)
        g.layout.next()
        g.layout.delete()
        self.assertEqual(self.slots(g), "db")
        self.check_kept(g, b)

    def test_fewer_slots_with_a_floating_window_focused(self):
        for key in ("toggle_max", "delete"):
            with self.subTest(key=key):
                g, _ = self.make("abc")
                dialog = self.add_floating(g)
                getattr(g.layout, key)()
                self.assertEqual(self.slots(g), "c")
                self.assertIs(g.current_window, dialog)

    def test_after_any_three_keys(self):
        moves = ("up", "next", "previous")
        keeps = ("client_to_next", "toggle_max", "delete", "add")
        for count, num_stacks in itertools.product((1, 2, 4), (1, 2, 3)):
            for keys in itertools.product(moves + keeps, repeat=3):
                g, _ = self.make("abcd"[:count], num_stacks)
                for key in keys:
                    before = g.current_window
                    getattr(g.layout, key)()
                    if key in keeps:
                        self.assertIs(g.current_window, before, (count, num_stacks, keys, key))
                    self.assertTrue(g.current_window.visible, (count, num_stacks, keys, key))


class OptionsTest(unittest.TestCase):
    def test_defaults(self):
        t = TriStack()
        self.assertEqual((t.num_stacks, t.border_width, t.margin), (2, 1, 0))
        self.assertEqual((t.border_focus, t.border_normal), ("#0000ff", "#000000"))
        self.assertIs(t.autosplit, False)
        self.assertIs(t.fair, False)

    def test_num_stacks_must_be_positive(self):
        with self.assertRaises(ValueError):
            TriStack(num_stacks=0)
        self.assertEqual(TriStack(num_stacks=1).num_stacks, 1)


class TaskListTest(LayoutTest):
    def test_slot_marks(self):
        for num_stacks, marks in [(1, [" ", ""]), (2, ["\u25e7", "\u25e8", ""]),
                                  (3, ["\u25e7", "\u25f3", "\u25f2", ""]),
                                  (4, ["\u25e7", "\u25f3", "\u25f2", "\u25f2", ""])]:
            with self.subTest(num_stacks=num_stacks):
                g, wins = self.make("abcde"[:num_stacks + 1], num_stacks)
                shown = list(g.layout.stacks.visibles)
                hidden = [w for w in wins if w not in shown]
                self.assertEqual([g.layout.find_stack_pos(w) for w in shown + hidden], marks)

    def test_names_get_an_icon_and_a_mark(self):
        g, wins = self.make("abc")
        for w in wins:
            w.maximized = False
            w.get_wm_class = lambda: ["Navigator", "firefox"]
        t = StackTaskList(markup_normal="{}")
        self.assertEqual(t.icon_size, 0)
        t.markup = True
        t.bar = types.SimpleNamespace(screen=types.SimpleNamespace(group=g))
        shown = g.layout.stacks.visibles[0]
        hidden = next(w for w in wins if w not in g.layout.stacks.visibles)
        self.assertEqual(t.get_taskname(shown),
                         f'<span bgcolor="#585858">\u25e7 \U0001f98a {shown.name}</span>')
        self.assertEqual(t.get_taskname(hidden), f"\U0001f98a {hidden.name}")

    def test_icons(self):
        for wm_classes, icon in [
            (None, "\U0001f9e9"),
            ([], "\U0001f9e9"),
            (["something-else"], "\U0001f9e9"),
            (["Kitty"], "\U0001f4bb"),
            (["org.example.Emacs-gtk"], "\U0001f4dd"),
            (["something-else", "firefox"], "\U0001f98a"),
        ]:
            with self.subTest(wm_classes=wm_classes):
                self.assertEqual(get_icon(wm_classes), icon)


class DebugLogTest(LayoutTest):
    def test_each_placed_window_is_logged_to_qtiles_logger_at_debug_level(self):
        g, _ = self.make("abc", rect=(10, 20, 1000, 800))
        with self.assertLogs("libqtile", "DEBUG") as logs:
            g.layout_all()
        self.assertEqual([r.levelname for r in logs.records], ["DEBUG", "DEBUG"])
        self.assertEqual(sorted(r.getMessage() for r in logs.records),
                         ["1000x800+10+20: slot 0 of 2 at (12, 22), size (496, 794)",
                          "1000x800+10+20: slot 1 of 2 at (512, 22), size (496, 794)"])

    def test_the_layout_opens_no_file(self):
        with mock.patch("builtins.open") as opened:
            g, _ = self.make("abc")
            g.layout.up()
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
