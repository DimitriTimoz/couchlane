"""Settings that are read from the environment."""

import unittest

from couchlane import config


class OldNames(unittest.TestCase):
    def test_a_setting_with_its_old_name_still_counts(self):
        env = {"KYBER_PORT": "9000", "KYBER_GPU": "amd", "COUCHLANE_GPU": "intel"}
        config.accept_old_names(env)
        self.assertEqual(env["COUCHLANE_PORT"], "9000")
        self.assertEqual(env["COUCHLANE_GPU"], "intel")

    def test_nothing_is_added_without_old_names(self):
        env = {"KYBER_SESSION_ID": "1"}
        config.accept_old_names(env)
        self.assertEqual(env, {"KYBER_SESSION_ID": "1"})


if __name__ == "__main__":
    unittest.main()
