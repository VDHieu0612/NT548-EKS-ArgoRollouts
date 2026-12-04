"""Check ignore rules without creating secret files or changing the Git index."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


def ignored(paths):
    result = subprocess.run(["git", "check-ignore", "--no-index", "--stdin", "-z"],
                            input=("\0".join(paths) + "\0").encode("utf8"), cwd=ROOT, capture_output=True)
    if result.returncode not in (0, 1):
        raise AssertionError("Git ignore check failed")
    return {path for path in result.stdout.decode("utf8").split("\0") if path}


class SecretIgnoreTests(unittest.TestCase):
    def test_runtime_inputs_and_environment_variants_are_ignored(self):
        paths = ["terraform/environments/dev/core/private.tfvars", "private.tfvars.json", "private.tfplan",
                 "private.plan", "app/backend/.env.production", "app/frontend/.env.staging",
                 "terraform/environments/dev/core/dev-core.tfstate"]
        self.assertEqual(ignored(paths), set(paths))

    def test_examples_and_provider_locks_can_still_be_reviewed(self):
        paths = ["terraform/environments/dev/core/dev.tfvars.example", "dev.tfvars.json.example",
                 "app/backend/.env.example", "app/frontend/.env.sample",
                 "terraform/environments/dev/core/.terraform.lock.hcl"]
        self.assertEqual(ignored(paths), set())
