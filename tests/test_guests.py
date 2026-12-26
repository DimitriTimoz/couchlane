"""Invitations, and what a guest may not do."""

import os
import unittest
from unittest.mock import patch

from helpers import CREDENTIALS, SandboxTest
from couchlane import auth, config, guests


class InvitationTest(SandboxTest):
    def setUp(self):
        super().setUp()
        self.auth = auth.Authenticator(CREDENTIALS)
        patcher = patch.multiple(guests.processes, snapshot=lambda: {1: (0, 0), 2: (0, 0), 3: (0, 0)}, name={
            1: "/opt/kyber/bin/kynputserver --guest", 2: "/opt/kyber/bin/kynputserver", 3: "game --guest"}.get)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_invitation_starts_and_ends(self):
        self.assertFalse(guests.status(self.auth)["active"])
        self.assertIsNone(guests.invited())
        guests.invite()
        first = guests.status(self.auth)
        self.assertTrue(first["active"])
        self.assertEqual(first["playing"], 1)
        guests.invite()
        self.assertEqual(guests.status(self.auth)["token"], first["token"], "the link that was sent still works")
        guests.end()
        guests.end()
        self.assertFalse(guests.status(self.auth)["active"])
        guests.invite()
        self.assertNotEqual(guests.status(self.auth)["token"], first["token"])

    def test_an_invitation_is_over_after_its_time(self):
        guests.invite()
        with patch.object(guests.time, "time", lambda: 4e9):
            self.assertFalse(guests.status(self.auth)["active"])

    def test_a_link_that_nobody_opens_stops_working(self):
        path = os.path.join(config.RUN_DIR, "invitation")
        patcher = patch.object(guests, "playing", lambda: 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        start = guests.time.time()
        guests.invite()
        with patch.object(guests.time, "time", lambda: start + guests.OPEN_SECONDS - 60):
            guests.sweep()
            self.assertTrue(guests.status(self.auth)["active"])
        with patch.object(guests.time, "time", lambda: start + guests.OPEN_SECONDS + 60):
            self.assertFalse(guests.status(self.auth)["active"])
            guests.sweep()
            self.assertFalse(os.path.exists(path), "Kyber refuses the link as well")

    def test_a_link_opened_in_time_keeps_working(self):
        start = guests.time.time()
        for follow in (guests.opened, guests.sweep):
            with self.subTest(follow=follow.__name__):
                guests.end()
                guests.invite()
                if follow is guests.opened:
                    follow()
                with patch.object(guests.time, "time", lambda: start + guests.OPEN_SECONDS + 60):
                    # Without a call to opened(), the friend who is connected counts.
                    guests.sweep()
                    self.assertTrue(guests.status(self.auth)["active"])

    def test_the_login_of_a_guest_opens_nothing_else(self):
        guests.invite()
        token = guests.status(self.auth)["token"]
        claims = self.auth._verify(token, auth.AUDIENCE)
        with open(os.path.join(config.RUN_DIR, "invitation"), encoding="ascii") as f:
            self.assertEqual(claims["sub"], "guest:" + f.read().strip(), "the name that Kyber looks for")
        self.assertEqual(self.auth.authenticate("192.0.2.1", {"Authorization": f"Bearer {token}"}), (False, False))
        own = self.auth.issue_token()[0]
        self.assertEqual(self.auth.authenticate("192.0.2.1", {"Authorization": f"Bearer {own}"}), (True, False))

    def test_the_gate(self):
        path = os.path.join(config.RUN_DIR, "guest-play")
        gate = guests.Gate()
        gate.set(True)
        self.assertTrue(os.path.exists(path))
        guests.Gate().set(False)
        self.assertFalse(os.path.exists(path), "a new session manager closes what the last one left open")


if __name__ == "__main__":
    unittest.main()
