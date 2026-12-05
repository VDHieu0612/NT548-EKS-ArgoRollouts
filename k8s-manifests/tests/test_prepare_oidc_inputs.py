"""Exercise both input generators in disposable repositories; never touch real inputs/state."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
GENERATORS = ("k8s-manifests/scripts/prepare_dev.py", "iam-personal/prepare_personal.py")


class OidcInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-oidc-inputs-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        for name in (*GENERATORS, "terraform/environments/dev/core/iam.tf",
                     "terraform/environments/dev/core/variables.tf",
                     "k8s-manifests/access/iam-publisher.example.json",
                     "k8s-manifests/access/iam-deployer.example.json",
                     "k8s-manifests/access/eks-deployer-rbac.yaml"):
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        (self.repo / "terraform/environments/dev/addons").mkdir(parents=True)

    def generate(self, generator, *extra):
        destination = Path(self.temp.name) / "snapshot"
        args = [sys.executable, "-B", str(self.repo / generator),
                "--account-id", "123456789012", "--api-cidr", "203.0.113.10/32",
                "--provisioner-arn", "arn:aws:iam::123456789012:user/nt548-provisioner"]
        if generator == GENERATORS[1]:
            args += ["--destination", str(destination)]
            output = destination / "inputs/personal.tfvars.json"
        else:
            output = self.repo / "terraform/environments/dev/core/dev.auto.tfvars.json"
        result = subprocess.run([*args, *extra], capture_output=True, text=True)
        return result, output

    def test_defaults_emit_cloudtrail_ids_as_strings_in_both_generators(self):
        for generator in GENERATORS:
            with self.subTest(generator=generator):
                result, output = self.generate(generator)
                self.assertEqual(result.returncode, 0, result.stderr)
                values = json.loads(output.read_text())
                self.assertEqual(values["github_repository"], "VDHieu0612/NT548-EKS-ArgoRollouts")
                self.assertEqual(values["github_repository_owner_id"], "181483534")
                self.assertEqual(values["github_repository_id"], "1460299634")

    def test_explicit_repository_names_and_ids_are_preserved(self):
        for generator in GENERATORS:
            with self.subTest(generator=generator):
                result, output = self.generate(generator, "--github-repository", "another-owner/another-repo",
                                               "--github-repository-owner-id", "12345",
                                               "--github-repository-id", "67890")
                self.assertEqual(result.returncode, 0, result.stderr)
                values = json.loads(output.read_text())
                self.assertEqual(values["github_repository"], "another-owner/another-repo")
                self.assertEqual(values["github_repository_owner_id"], "12345")
                self.assertEqual(values["github_repository_id"], "67890")

    def test_invalid_ids_fail_before_writing_inputs(self):
        for generator in GENERATORS:
            for option in ("--github-repository-owner-id", "--github-repository-id"):
                for value in ("", "*", "12?", "0", "-1", "1.5", " 123", "123:environment:other"):
                    with self.subTest(generator=generator, option=option, value=value):
                        result, output = self.generate(generator, option, value)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("positive numeric IDs", result.stderr)
                        self.assertFalse(output.exists())

    def test_invalid_repository_names_fail_before_writing_inputs(self):
        for generator in GENERATORS:
            for value in ("owner/*", "owner/repo:environment:other", "owner@123/repo@456", "repo", "owner/repo/extra"):
                with self.subTest(generator=generator, value=value):
                    result, output = self.generate(generator, "--github-repository", value)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("exact OWNER/REPOSITORY", result.stderr)
                    self.assertFalse(output.exists())

    def test_existing_inputs_are_never_overwritten_implicitly(self):
        for generator in GENERATORS:
            with self.subTest(generator=generator):
                first, output = self.generate(generator)
                self.assertEqual(first.returncode, 0, first.stderr)
                original = output.read_bytes()
                second, _ = self.generate(generator, "--github-repository-id", "99999")
                self.assertNotEqual(second.returncode, 0)
                self.assertEqual(output.read_bytes(), original)
