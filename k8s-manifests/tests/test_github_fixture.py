import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import deployment_branch, output
from github_fixture import github_environment


class GithubFixtureTests(unittest.TestCase):
    def test_runner_command_file_is_never_written_and_context_is_restored(self):
        with tempfile.TemporaryDirectory() as temp:
            command_file = Path(temp) / "github-output"
            command_file.write_text("untouched\n", encoding="utf8")
            ambient = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/42/merge",
                       "GITHUB_HEAD_REF": "untrusted", "GITHUB_OUTPUT": str(command_file),
                       "GITHUB_ENV": str(command_file), "RUNNER_TEMP": temp}
            with patch.dict(os.environ, ambient):
                before = dict(os.environ)
                with github_environment():
                    self.assertEqual(deployment_branch({"DEPLOY_BRANCH": "main"}), "main")
                    for key in ("GITHUB_OUTPUT", "GITHUB_ENV", "GITHUB_HEAD_REF", "RUNNER_TEMP"):
                        self.assertNotIn(key, os.environ)
                    output("fixture_sha", "fixture")
                    self.assertEqual(os.environ.get("PATH"), before.get("PATH"))
                self.assertTrue(dict(os.environ) == before)
            self.assertEqual(command_file.read_text(encoding="utf8"), "untouched\n")

    def test_fixture_restores_ambient_context_on_error(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/42/merge"}):
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                with github_environment():
                    raise RuntimeError("fixture failure")
            self.assertEqual(os.environ["GITHUB_EVENT_NAME"], "pull_request")
            self.assertEqual(os.environ["GITHUB_REF"], "refs/pull/42/merge")

    def test_local_context_does_not_inherit_actions_fields(self):
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/42/merge"}):
            with github_environment("local"):
                self.assertFalse(any(key.startswith(("GITHUB_", "RUNNER_")) for key in os.environ))
