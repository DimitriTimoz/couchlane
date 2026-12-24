"""Which processes belong to a session."""

import unittest
from unittest.mock import patch

import helpers  # noqa: F401
from kyber_gaming import processes


class MembersTest(unittest.TestCase):
    def members(self, table, marked=()):
        with patch.object(processes, "snapshot", return_value=table), \
                patch.object(processes, "_marker", side_effect=lambda pid: "s" if pid in marked else None):
            return processes.members("s")

    def test_processes_are_remembered_until_they_end(self):
        self.addCleanup(processes._known.clear)
        with patch.object(processes, "_stat", return_value=("S", 1, 500)):
            processes.track("s", 10)
        # The first process replaces itself: its environment is empty for an instant.
        self.assertEqual(self.members({10: (1, 500), 99: (1, 1)}), {10})
        self.assertEqual(self.members({10: (1, 500), 11: (10, 510), 12: (1, 520)}, marked={12}), {10, 11, 12})
        # A child outlives its parent and has erased its environment.
        self.assertEqual(self.members({11: (1, 510), 12: (1, 520)}), {11, 12})
        # The number of a process that ended is used again.
        self.assertEqual(self.members({11: (1, 900)}), set())
        self.assertEqual(processes._known, {})


if __name__ == "__main__":
    unittest.main()
