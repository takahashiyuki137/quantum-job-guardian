"""The quick start is an offline explanation of local decisions."""

from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

from guardian import __main__ as cli


class LocalDemo(unittest.TestCase):
    def render(self, *args):
        output = StringIO()
        with (
            patch("socket.socket", side_effect=AssertionError("Unexpected connection")),
            patch("subprocess.Popen", side_effect=AssertionError("Unexpected subprocess")),
            redirect_stdout(output),
        ):
            self.assertEqual(cli.main(list(args)), 0)
        return output.getvalue()

    def test_synthetic_decisions_and_limits(self):
        text = self.render()
        for phrase in ("LOCAL TEST", "Synthetic data", "No POST", "does not run or verify",
                       "OpenClaw", "OpenShell", "Wait for the result", "shots field"):
            self.assertIn(phrase, text)
        self.assertRegex(text, r"Q-17\s+RUNNING\s+WAIT")
        self.assertRegex(text, r"Q-42\s+FAILED\s+REVIEW")

    def test_decisions_follow_the_fixture(self):
        def swapped(now):
            stamp = now.isoformat()
            return [{"id": "Q-42", "status": "QUEUED", "observed_at": stamp}]

        with patch.object(cli.fixtures, "queue", swapped):
            text = self.render()
        self.assertRegex(text, r"Q-17\s+UNKNOWN\s+REVIEW")
        self.assertRegex(text, r"Q-42\s+QUEUED\s+WAIT")

    def test_recheck_updates_only_the_changed_row(self):
        for scenario, status, action in (
            ("changed", "COMPLETED", "CHECK_RESULT"), ("missing", "UNKNOWN", "REVIEW"),
        ):
            with self.subTest(scenario=scenario):
                text = self.render("--scenario", scenario)
                self.assertRegex(text, rf"Q-17\s+{status}\s+{action}")
                self.assertIn(f"RUNNING -> {status}", text)
                self.assertRegex(text, r"Q-42\s+FAILED\s+REVIEW")


if __name__ == "__main__":
    unittest.main()
