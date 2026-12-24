"""The life of an application, without an X server."""

import importlib.util
import unittest
from unittest.mock import Mock, patch

import helpers  # noqa: F401


@unittest.skipUnless(importlib.util.find_spec("Xlib"), "needs python-xlib")
class WatchTest(unittest.TestCase):
    def test_an_application_is_not_lost_while_it_replaces_itself(self):
        from kyber_gaming import session
        manager = session.Manager.__new__(session.Manager)
        manager.app = app = session.Session("game", Mock(windowless=None))
        manager.app_windows = Mock(return_value=[])
        manager.finish = Mock()
        start = app.started
        for seconds, alive, finished in ((0, {7}, False), (1, set(), False), (1.2, {7}, False),
                                         (5, set(), False), (5.5, set(), False), (6.1, set(), True)):
            with patch.object(session.processes, "members", return_value=alive), \
                    patch.object(session.time, "monotonic", return_value=start + seconds):
                manager.watch_app([])
            self.assertEqual(manager.finish.called, finished, seconds)

    def test_steam_is_not_closed_while_it_updates(self):
        from kyber_gaming import session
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


if __name__ == "__main__":
    unittest.main()
