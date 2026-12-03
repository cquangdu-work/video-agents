"""Việc nặng do bot duyệt kích hoạt chạy ngoài giới hạn RAM của bot (src/isolate.py) — 03/12/2026.

    python -m unittest tests.test_isolate -v
"""
import subprocess
import sys
import unittest
from unittest import mock

from src import isolate


class IsolateTest(unittest.TestCase):
    def test_command_wraps_in_a_scope_with_its_own_memory_cap(self):
        cmd = isolate.command(["src.yt_craft", "--queue"], "2G", systemd=True)
        self.assertEqual(cmd[:3], ["systemd-run", "--user", "--scope"])
        self.assertIn("MemoryMax=2G", cmd)
        self.assertEqual(cmd[-4:], [sys.executable, "-m", "src.yt_craft", "--queue"])
        self.assertEqual(isolate.command(["src.x"], systemd=False), [sys.executable, "-m", "src.x"])

    def test_falls_back_when_no_user_systemd(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            if cmd[0] == "systemd-run":
                return subprocess.CompletedProcess(cmd, 1, "", "Failed to connect to bus: No medium found")
            return subprocess.CompletedProcess(cmd, 0, "ok", "")
        with mock.patch.object(isolate, "command", side_effect=lambda a, m="2G", systemd=None:
                               (["systemd-run", "--"] if systemd is None else []) + [sys.executable, "-m", *a]), \
                mock.patch.object(isolate.subprocess, "run", fake_run):
            r = isolate.run(["src.x"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(calls), 2)

    def test_a_failing_job_is_not_mistaken_for_missing_systemd(self):
        r = subprocess.CompletedProcess([], 1, "", "Traceback (most recent call last):\n  ... bus error in job")
        self.assertFalse(isolate._scope_failed(r))


if __name__ == "__main__":
    unittest.main()
