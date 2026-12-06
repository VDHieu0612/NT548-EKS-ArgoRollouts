"""Production image validation before writer entry, plus real CLI/file-remote regression."""
import unittest
from unittest.mock import patch

from writer_fixture import WriterFixture
import git_writer
from common import repository_fingerprint
from github_fixture import isolate_github
from manifest_fixture import cfg


class WriterValidationTests(unittest.TestCase):
    def setUp(self):
        isolate_github(self)

    def invoke(self, *, component="backend", image=None, explicit=False, source_sha="a" * 40, values=None, receipt=None):
        values = cfg() if values is None else values
        args = ["--component", component, "--source-sha", source_sha, "--branch", "main",
                "--repository-fingerprint", repository_fingerprint(cfg(), component) if receipt is None else receipt]
        if explicit:
            args += ["--image", image]
        with patch.object(git_writer, "config", return_value=values):
            return git_writer.main(args)

    def test_default_and_explicit_valid_images_reach_writer_unchanged(self):
        for component in ("backend", "frontend"):
            for explicit in (False, True):
                with self.subTest(component=component, explicit=explicit), patch.object(git_writer, "write_manifest") as writer:
                    image = cfg()[f"{component.upper()}_IMAGE"]
                    self.invoke(component=component, image=image, explicit=explicit)
                    writer.assert_called_once_with(component, "a" * 40, image, branch="main")

    def test_invalid_overrides_never_enter_writer(self):
        valid = cfg()["BACKEND_IMAGE"]
        images = [valid.replace(old, new) for old, new in (
            ("123456789012", "999999999999"), ("us-east-1", "us-west-2"),
            ("nt548/backend", "other/backend"), ("nt548/backend", "nt548/frontend"),
            ("a" * 40, "b" * 40), ("a" * 40, "a" * 7), ("a" * 40, "latest"),
            ("a" * 40, "A" * 40))]
        images += ["", valid + "\n", valid.rsplit(":", 1)[0] + "@sha256:" + "a" * 64]
        for image in images:
            with self.subTest(image=image), patch.object(git_writer, "write_manifest") as writer:
                with self.assertRaises(SystemExit):
                    self.invoke(image=image, explicit=True)
                writer.assert_not_called()

    def test_invalid_source_sha_never_enters_writer(self):
        for sha in ("a" * 7, "A" * 40, "g" * 40, "b" * 40, ""):
            with self.subTest(sha=sha), patch.object(git_writer, "write_manifest") as writer:
                with self.assertRaises(SystemExit):
                    self.invoke(image=cfg()["BACKEND_IMAGE"], explicit=True, source_sha=sha)
                writer.assert_not_called()

    def test_invalid_config_or_receipt_never_enters_writer(self):
        variants = ({**cfg(), "AWS_ACCOUNT_ID": "not-an-account"},
                    {**cfg(), "AWS_REGION": "us-west-2"},
                    {**cfg(), "ECR_BACKEND_URI": "123456789012.dkr.ecr.us-east-1.amazonaws.com/other/backend"})
        for values in variants:
            with self.subTest(values=values), patch.object(git_writer, "write_manifest") as writer:
                with self.assertRaises(SystemExit):
                    self.invoke(values=values)
                writer.assert_not_called()
        for receipt in ("", "0" * 64):
            with self.subTest(receipt=receipt), patch.object(git_writer, "write_manifest") as writer:
                with self.assertRaises(SystemExit):
                    self.invoke(receipt=receipt)
                writer.assert_not_called()


class WriterCliTests(WriterFixture):
    def test_cross_account_override_is_rejected_without_remote_changes(self):
        head = self.git(self.remote, "rev-parse", "main")
        wrong = self.image("backend", self.sha).replace("123456789012", "999999999999")
        result, output = self.cli(image=wrong, explicit=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected configured ECR URI", result.stderr)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), head)
        self.assertFalse(output.exists())

    def test_default_backend_then_explicit_frontend_preserve_other_component(self):
        front_before = self.git(self.remote, "show", "main:k8s-manifests/rollouts/frontend-bluegreen.yaml")
        result, output = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git(self.remote, "rev-parse", "main")
        self.assertIn(f"manifest_sha={head}", output.read_text())
        self.assertEqual(self.git(self.remote, "show", "main:k8s-manifests/rollouts/frontend-bluegreen.yaml"), front_before)
        back_before = self.git(self.remote, "show", "main:k8s-manifests/rollouts/backend-canary.yaml")
        result, _ = self.cli("frontend", image=self.image("frontend", self.sha), explicit=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.remote, "show", "main:k8s-manifests/rollouts/backend-canary.yaml"), back_before)
        self.assertIn(self.image("frontend", self.sha), self.git(self.remote, "show", "main:k8s-manifests/rollouts/frontend-bluegreen.yaml"))

    def test_mismatched_tag_and_bad_receipt_leave_remote_unchanged(self):
        head = self.git(self.remote, "rev-parse", "main")
        result, output = self.cli(image=self.image("backend", self.old), explicit=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source SHA", result.stderr)
        self.assertFalse(output.exists())
        result, _ = self.cli(receipt="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("do not match", result.stderr)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), head)

    def test_server_hook_denial_keeps_remote_unchanged(self):
        hooks = self.remote / "hooks"
        hooks.mkdir(exist_ok=True)
        hook = hooks / "pre-receive"
        hook.write_bytes(b"#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        # Configure the remote itself; the writer's real push must execute this hook.
        import subprocess
        subprocess.run(["git", "-C", str(self.remote), "config", "core.hooksPath", str(hooks)], check=True)
        head = self.git(self.remote, "rev-parse", "main")
        result, _ = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Push denied without target advancement", result.stderr)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), head)
