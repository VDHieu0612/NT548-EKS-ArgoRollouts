"""Regression guards for private fixture mounts; real Linux Docker coverage is separate."""
import contextlib
import io
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import promql_test


class PromtoolPermissions(unittest.TestCase):
    def invoke(self, host, code=0):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            fixture = directory / "syntax-rules.yaml"
            fixture.write_text("groups: []\n", encoding="utf8")
            before = (directory.stat().st_mode, fixture.stat().st_mode)
            result = SimpleNamespace(returncode=code, stdout="", stderr="fixture denied" if code else "")
            with patch.object(promql_test, "os", host), patch.object(promql_test.subprocess, "run", return_value=result) as run:
                with contextlib.redirect_stdout(io.StringIO()):
                    status = promql_test.promtool("fixture/prometheus", directory, "check", "rules", fixture.name)
            self.assertEqual(status, code)
            self.assertEqual(run.call_count, 1)  # No privileged/root retry on failure.
            self.assertEqual((directory.stat().st_mode, fixture.stat().st_mode), before)
            command = run.call_args.args[0]
            self.assertIn(f"{directory.resolve().as_posix()}:/work:ro", command)
            self.assertEqual(command[command.index("--network") + 1], "none")
            self.assertNotIn("--privileged", command)
            return command

    def test_private_posix_fixture_uses_its_host_owner(self):
        command = self.invoke(SimpleNamespace(name="posix", getuid=lambda: 10001, getgid=lambda: 10002))
        self.assertEqual(command[command.index("--user") + 1], "10001:10002")

    def test_windows_does_not_require_posix_identity_apis(self):
        # No getuid/getgid attributes: these APIs are absent on Windows Python.
        command = self.invoke(SimpleNamespace(name="nt"))
        self.assertNotIn("--user", command)

    def test_permission_failure_is_propagated_without_relaxing_access(self):
        command = self.invoke(SimpleNamespace(name="posix", getuid=lambda: 10001, getgid=lambda: 10002), code=1)
        self.assertEqual(command[command.index("--user") + 1], "10001:10002")


if __name__ == "__main__":
    unittest.main()
