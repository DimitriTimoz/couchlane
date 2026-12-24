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


if __name__ == "__main__":
    unittest.main()
