"""The life of an application, without an X server."""

import importlib.util
import unittest
from unittest.mock import Mock, patch

import helpers  # noqa: F401


@unittest.skipUnless(importlib.util.find_spec("Xlib"), "needs python-xlib")
class WatchTest(unittest.TestCase):
    def test_an_application_is_not_lost_while_it_replaces_itself(self):
        from couchlane import session
        manager = session.Manager.__new__(session.Manager)
        manager.app = app = session.Session("game", Mock(windowless=None, start_seconds=None))
        manager.app_windows = Mock(return_value=[])
        manager.finish = Mock()
        manager.desktop = Mock(size=Mock(return_value=(1920, 1080)))
        manager.view, manager.screen, manager.placed = "hub", None, set()
        start = app.started
        for seconds, alive, finished in ((0, {7}, False), (1, set(), False), (1.2, {7}, False),
                                         (5, set(), False), (5.5, set(), False), (6.1, set(), True)):
            with patch.object(session.processes, "members", return_value=alive), \
                    patch.object(session.time, "monotonic", return_value=start + seconds):
                manager.watch_app([])
            self.assertEqual(manager.finish.called, finished, seconds)

    def test_steam_is_not_closed_while_it_updates(self):
        from couchlane import session
        steam, app = session.Steam(), Mock(settled=False)
        self.assertGreater(steam.patience(app, ["steam"]), 60)
        manager = Mock(app=app)

        def window(title, wm_class="steamwebhelper steam"):
            return Mock(title=title, wm_class=wm_class, is_steam=True, is_placeholder=False, kind="NORMAL",
                        viewable=True)
        steam.adjust(manager, [window("Sign in to Steam")])
        steam.adjust(manager, [window("Steam", "steam steam")])
        self.assertFalse(app.settled)
        steam.adjust(manager, [window("Steam")])
        self.assertTrue(app.settled)
        self.assertEqual(steam.patience(app, ["steam", "/x/steamwebhelper -lang=en"]), 10)
        self.assertGreater(steam.patience(app, ["steam"]), 60)
        self.assertFalse(steam.game.search("/x/steam-runtime/pressure-vessel/bin/pv-adverb -- steam"))
        self.assertTrue(steam.game.search("/x/reaper SteamLaunch AppId=70 -- hl.sh"))

    def test_the_launch_window_of_steam_is_shown_only_when_it_stays(self):
        from couchlane import session
        game = session.SteamGame()
        launching = Mock(title="Launching...", wm_class="steamwebhelper steam", is_steam=True, is_placeholder=False,
                         kind="NORMAL", viewable=True)
        for now, shown in ((100, False), (107, False), (109, True)):
            with patch.object(session.time, "monotonic", return_value=now):
                self.assertEqual(game.accept(launching), shown, now)
        self.assertTrue(session.SteamGame().accept(Mock(title="Game", wm_class="game game", is_steam=False,
                                                        is_placeholder=False, kind="NORMAL", viewable=True)))


SCREEN = (1920, 1080)


def window(wid, title="Game", wm_class="game game", **values):
    from couchlane.windows import Window
    return Window(**{
        "id": wid, "title": title, "wm_class": wm_class, "viewable": True, "iconic": False, "kind": "NORMAL",
        "transient": False, "x": 100, "y": 100, "width": 800, "height": 600, "pid": 7, "fixed": False,
        "bare": False, "fullscreen": False, **values})


class FakeDesktop:
    """Windows in a list, from the bottom to the top. Requests take effect at once."""

    def __init__(self):
        self.windows, self.active, self.calls = [window(1, "Hub", "hub kyberhub")], 1, []

    def list(self):
        return list(self.windows)

    def size(self):
        return SCREEN

    def active_id(self):
        return self.active

    def activate(self, w):
        w.iconic, w.viewable, self.active = False, True, w.id
        self.windows.remove(w)
        self.windows.append(w)

    def minimize(self, w):
        w.iconic, w.viewable = True, False
        if self.active == w.id:
            left = [o for o in self.windows if o.shown]
            self.active = left[-1].id if left else None

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


@unittest.skipUnless(importlib.util.find_spec("Xlib"), "needs python-xlib")
class WindowsTest(helpers.SandboxTest):
    def setUp(self):
        super().setUp()
        from couchlane import session
        patcher = patch.multiple(session.processes, members=Mock(return_value={7}), reap=Mock(),
                                 name=Mock(return_value="game"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.players = patch.object(session.guests, "players", return_value=(1, 0)).start()
        self.addCleanup(patch.stopall)
        self.now = 1000.0
        clock = patch.object(session.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        with patch.object(session, "Desktop", lambda _: FakeDesktop()), patch.object(session.os, "makedirs"):
            self.manager = session.Manager()
        self.desktop = self.manager.desktop
        self.manager.home = Mock(triggered=Mock(return_value=False))
        self.manager.app = session.Session("game", session.Profile())
        self.manager.spawn = Mock()

    def open(self, *args, **values):
        self.desktop.windows.append(window(*args, **values))
        self.desktop.active = args[0]
        return self.desktop.windows[-1]

    def wait(self, seconds):
        for _ in range(int(seconds * 4)):
            self.now += 0.25
            self.manager.tick()

    def test_the_hub_replaces_an_empty_screen(self):
        game = self.open(2)
        self.wait(1)
        self.assertEqual((self.manager.view, self.desktop.active), ("app", 2))
        self.desktop.minimize(game)
        self.wait(1)
        self.assertEqual(self.manager.view, "app")
        self.wait(2)
        self.assertEqual((self.manager.view, self.desktop.active), ("hub", 1))
        status = self.manager.status()
        self.assertTrue(status["background"] and status["windows"][0]["minimized"])
        # The application is not closed: it can be downloading.
        self.wait(60)
        self.assertEqual(self.manager.status()["state"], "running")
        self.assertEqual(self.manager.handle({"action": "resume"})["view"], "app")
        self.assertEqual(self.desktop.active, 2)
        self.assertFalse(self.manager.status()["background"])

    def test_a_friend_does_not_keep_the_server(self):
        from couchlane import session
        for playing, seconds in ((1, 3600), (0, 30)):
            # The page of the friend stays open in both cases, and is connected to the same port.
            with self.subTest(playing=playing), patch.object(session.clients, "connected", return_value=1), \
                    patch.object(session.guests, "players", return_value=(0, playing)), \
                    patch.object(session.guests, "end") as end, patch.object(session.processes, "terminate"):
                self.manager.app = app = session.Session("moment-0123456789abcdef", session.Moment())
                app.friend = True
                self.wait(seconds - 5)
                self.assertFalse(app.stopping)
                self.assertEqual(self.manager.handle({"action": "save-moment"})["status"], "error")
                self.wait(10)
                self.assertTrue(app.stopping)
                self.manager.finish()
                end.assert_called_once()

    def test_a_friend_waits_while_somebody_plays(self):
        from couchlane import session
        with patch.object(session.moments, "command", return_value=["retroarch"]) as command:
            reply = self.manager.handle({"action": "play-moment", "id": "0123456789abcdef", "friend": True})
        command.assert_not_called()
        self.assertEqual(reply["error"], "Somebody is using the server. Try again later")
        self.assertEqual(self.manager.app.app, "game")

    def test_a_friend_does_not_take_the_screen_of_somebody_in_the_hub(self):
        from couchlane import session
        self.manager.app = None
        request = {"action": "play-moment", "id": "0123456789abcdef", "friend": True}
        with patch.object(session.moments, "command", return_value=["retroarch"]), patch.object(self.manager, "launch") as launch:
            with patch.object(session.guests, "players", return_value=(1, 0)):
                self.assertEqual(self.manager.handle(request)["status"], "error")
            launch.assert_not_called()
            with patch.object(session.guests, "players", return_value=(0, 0)):
                self.manager.handle(request)
            launch.assert_called_once()

    def test_the_next_window_of_a_launcher_comes_to_the_front(self):
        launcher = self.open(2)
        self.wait(1)
        self.desktop.windows.remove(launcher)
        self.desktop.active = None
        self.wait(3)
        self.assertEqual(self.manager.view, "hub")
        self.open(3)
        self.wait(0.5)
        self.assertEqual((self.manager.view, self.desktop.active), ("app", 3))

    def test_a_visit_to_the_hub_is_not_interrupted(self):
        self.open(2)
        self.wait(1)
        self.manager.handle({"action": "hub"})
        self.open(3)
        self.desktop.active = 1
        self.wait(5)
        self.assertEqual(self.manager.view, "hub")

    def test_choosing_a_window(self):
        self.open(2)
        self.open(3, "Editor")
        self.wait(1)
        self.assertEqual(self.desktop.active, 3)
        self.manager.handle({"action": "next-window"})
        self.assertEqual(self.desktop.active, 2)
        self.wait(1)
        self.manager.handle({"action": "hub"})
        self.assertEqual([(w["title"], w["active"]) for w in self.manager.status()["windows"]],
                         [("Editor", False), ("Game", True)])
        self.manager.handle({"action": "resume", "window": 3})
        self.assertEqual(self.desktop.active, 3)

    def test_an_active_window_is_always_there(self):
        self.open(2)
        self.wait(1)
        self.desktop.active = None
        self.wait(0.5)
        self.assertEqual(self.desktop.active, 2)

    def test_a_game_uses_the_steam_that_is_open(self):
        from couchlane import session
        app = self.manager.app = session.Session("steam", session.Steam())
        steam = self.open(2, "Steam", "steamwebhelper steam")
        self.wait(1)
        self.assertEqual(self.manager.view, "app")
        with patch.object(session.launchers, "command", return_value=["/usr/games/steam", "steam://rungameid/70"]):
            self.manager.handle({"action": "launch", "app": "steam-70"})
            self.assertIs(self.manager.app, app)
            self.assertIn("steam://rungameid/70", self.manager.spawn.call_args[0][0])
            self.wait(5)
            self.assertEqual(self.manager.status()["state"], "starting")
            game = self.open(3, "Half-Life", "steam_app_70 steam_app_70")
            self.wait(1)
            self.assertEqual((self.manager.view, self.desktop.active), ("app", 3))
            self.desktop.windows.remove(game)
            self.desktop.active = steam.id
            self.wait(10)
        self.assertEqual((self.manager.status()["app"], self.manager.view), ("steam", "hub"))
        self.assertIn("steam-70", session.records.activity())

    def test_nobody_is_connected(self):
        from couchlane import session
        self.open(2)
        self.manager.home.triggered.return_value = False
        with patch.object(session.clients, "connected", return_value=1) as connected, \
                patch.object(session.processes, "freeze") as freeze, patch.object(session.processes, "thaw") as thaw, \
                patch.object(session.records, "settings", return_value={"idle_minutes": 5, "pause": True, "replay": False}):
            self.wait(5)
            connected.return_value = 0
            self.wait(30)
            freeze.assert_not_called()
            self.wait(30)
            freeze.assert_called_once_with({7})
            # The health check must not wake the game up.
            connected.side_effect = [1, 0, 0, 0]
            self.wait(3)
            thaw.assert_not_called()
            connected.side_effect = None
            connected.return_value = 1
            self.wait(4)
            thaw.assert_called_once_with({7})
            connected.return_value = 0
            self.wait(400)
            self.assertEqual(self.manager.status()["state"], "stopping")

    def test_an_open_page_is_not_a_player(self):
        from couchlane import session
        self.open(2)
        with patch.object(session.clients, "connected", return_value=1):
            self.wait(300)
            self.assertTrue(self.manager.status()["connected"])
            self.players.return_value = (0, 0)
            self.wait(50)
            self.assertTrue(self.manager.status()["connected"], "the page opens before the game")
            self.wait(20)
            self.assertFalse(self.manager.status()["connected"])
            self.players.return_value = (0, 1)
            self.wait(4)
            self.assertTrue(self.manager.status()["connected"])

    def test_the_controller_is_a_mouse_where_it_is_needed(self):
        from couchlane import session
        mouse = self.manager.pad_mouse = Mock()

        def used():
            self.wait(1)
            return mouse.enable.call_args[0][0]
        self.manager.app.profile = session.SteamGame()
        self.manager.app.app = "steam-1"
        question = self.open(2, "Launch options", "steamwebhelper steam", user_time=5, transient=True)
        self.assertTrue(used())
        self.manager.handle({"action": "menu"})
        self.assertFalse(used(), "The hub is made for controllers")
        self.assertTrue(self.manager.status()["mouse"])
        self.manager.handle({"action": "resume"})
        self.desktop.windows.remove(question)
        self.open(3)
        self.assertFalse(used(), "A game reads the controller itself")
        self.assertEqual(self.manager.handle({"action": "mouse", "enabled": True})["mouse"], True)
        self.assertTrue(used())
        self.manager.handle({"action": "mouse", "enabled": False})
        self.assertFalse(used())

    def test_a_game_is_still_starting_after_the_questions_of_steam(self):
        from couchlane import session
        app = self.manager.app
        app.profile, app.app = session.SteamGame(), "steam-1"
        for ending in ("window", "crash"):
            session.processes.name.return_value = "steam"
            question = self.open(2, "Launch options", "steamwebhelper steam", user_time=5, transient=True)
            self.wait(1)
            self.assertEqual((self.manager.status()["state"], self.manager.view), ("running", "app"))
            session.processes.name.return_value = "reaper SteamLaunch AppId=1"
            self.desktop.windows.remove(question)
            self.wait(20)
            self.assertEqual((self.manager.status()["state"], self.manager.view), ("starting", "hub"))
            if ending == "crash":
                session.processes.name.return_value = "steam"
                self.wait(10)
                self.assertEqual(self.manager.status()["state"], "stopping")
                return
            game = self.open(3)
            self.wait(1)
            self.assertEqual((self.manager.status()["state"], self.manager.view), ("running", "app"))
            self.desktop.windows.remove(game)
            self.wait(4)
            self.assertEqual(self.manager.status()["state"], "running", "It has been shown before")
            app.own_window = app.answered = False

    def test_quick_menu(self):
        self.open(2)
        self.wait(1)
        self.manager.home.triggered.side_effect = [True, False, False, False, True, False, False, False]
        self.wait(1)
        self.assertEqual((self.manager.view, self.manager.status()["menu"]), ("hub", True))
        self.wait(1)
        self.assertEqual((self.manager.view, self.manager.status()["menu"]), ("app", False))

    def test_arrangement(self):
        from couchlane.windows import CENTER, FILL, KEEP, arrange, inside
        main = window(2, width=1920, height=1080)
        for expected, values, others in (
                (FILL, {}, []),
                (FILL, {"bare": True}, []),
                (CENTER, {"fixed": True}, []),
                (FILL, {"fixed": True, "width": 1920, "height": 1080}, []),
                (CENTER, {}, [main]),
                (KEEP, {"bare": True}, [main]),
                (KEEP, {"transient": True}, [main]),
                (KEEP, {"kind": "DIALOG"}, []),
                (FILL, {"width": 1920, "height": 1080}, [main]),
                # A launcher that is about to close does not make the game small.
                (FILL, {"width": 1280, "height": 720}, [window(2, width=640, height=480)])):
            self.assertEqual(arrange(window(9, **values), others, SCREEN), expected, (values, others))
        self.assertIsNone(inside(window(9), SCREEN))
        self.assertEqual(inside(window(9, x=3000, y=-50), SCREEN), (1120, 0))

    def test_a_panel_stays_above_a_game_in_full_screen(self):
        self.open(2, width=1920, height=1080, fullscreen=True)
        self.wait(0.5)
        self.desktop.calls.clear()
        self.open(3, "Panel", bare=True)
        self.open(4, "Other program", bare=True, pid=8)
        self.wait(0.5)
        self.assertEqual([(c[0], c[1].id, c[2].id) for c in self.desktop.calls if c[0] == "attach"], [("attach", 3, 2)])
        self.assertFalse([c for c in self.desktop.calls if c[0] == "set_state" and c[1].id == 3])


class GuestsTest(helpers.SandboxTest):
    def test_guests_play_only_while_a_game_is_in_front(self):
        from couchlane import session

        def welcome(app, view="app", **shown):
            manager = session.Manager.__new__(session.Manager)
            manager.view = view
            manager.app = Mock(profile=session.profile_of(app), stopping=None, window_seen=True, blank_since=None,
                               mouse=None, focus=1, windows=[window(1, **shown)])
            manager.desktop = Mock(active_id=lambda: 1)
            return manager.welcomes_guests()

        steam = {"title": "Steam Big Picture Mode", "wm_class": "steamwebhelper steam"}
        self.assertTrue(welcome("steam-620"))
        self.assertFalse(welcome("steam-620", view="hub"))
        self.assertTrue(welcome("steam-bigpicture"), "a game that was started in Big Picture")
        self.assertFalse(welcome("steam-bigpicture", **steam))
        self.assertTrue(welcome("epic-abc"))
        self.assertFalse(welcome("heroic", wm_class="heroic heroic"))
        self.assertTrue(welcome("rom-nes-1"))
        self.assertFalse(welcome("browser"))
        self.assertFalse(welcome("desktop"))


class PictureTest(unittest.TestCase):
    def test_png(self):
        import struct
        import zlib
        from couchlane import pictures
        data = pictures.png(2, 1, [b"\xff\0\0\0\xff\0"])
        self.assertEqual(struct.unpack(">II", data[16:24]), (2, 1))
        length = struct.unpack(">I", data[33:37])[0]
        self.assertEqual(zlib.decompress(data[41:41 + length]), b"\0\xff\0\0\0\xff\0")


if __name__ == "__main__":
    unittest.main()
