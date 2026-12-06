"""Real Git archive/writer with strict AWS/Docker fakes; no cloud or image pushes."""
import subprocess
from unittest.mock import patch

from writer_fixture import WriterFixture
import cloud
from common import repository_fingerprint
from manifest_fixture import cfg


class ReleasePublishTests(WriterFixture):
    def setUp(self):
        super().setUp()
        for relative in (".env", "node_modules/fake.txt", "coverage/fake.txt", "data/db/fake.txt"):
            target = self.repo / "app/backend" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("synthetic fixture only", encoding="utf8")
        self.sha = self.commit(self.repo)
        self.git(self.repo, "push", "origin", "main")
        self.git(self.peer, "pull", "--ff-only")

    def publish(self, *, advance=None, exists=False, post_push_error=False):
        import os
        operations = []
        real_run = subprocess.run
        def command(args, **kwargs):
            operations.append(args)
            if args == ["aws", "ecr", "describe-repositories", "--repository-names", "nt548/backend", "--region", "us-east-1"]:
                return "{}"
            if args == ["aws", "ecr", "get-login-password", "--region", "us-east-1"]:
                return "synthetic-password"
            if args == ["docker", "login", "--username", "AWS", "--password-stdin", "123456789012.dkr.ecr.us-east-1.amazonaws.com"]:
                self.assertEqual(kwargs["data"], "synthetic-password\n")
                return ""
            if args == ["aws", "ecr", "describe-images", "--repository-name", "nt548/backend", "--image-ids", f"imageTag={self.sha}", "--region", "us-east-1"]:
                if post_push_error:
                    raise ValueError("fixture post-push read failure")
                return "{}"
            raise AssertionError(f"Unexpected publish command: {args}")
        def external(args, *a, **kwargs):
            operations.append(args)
            if args == ["aws", "ecr", "describe-images", "--repository-name", "nt548/backend", "--image-ids", f"imageTag={self.sha}", "--region", "us-east-1", "--output", "json"]:
                return subprocess.CompletedProcess(args, 0 if exists else 1, stdout="{}", stderr="" if exists else "ImageNotFoundException")
            if args == ["git", "archive", self.sha, "app/backend"]:
                return real_run(args, *a, **kwargs)
            if args[:3] == ["git", "-C", str(self.peer)]:
                # The race callback commits/pushes only to this fixture's file remote.
                return real_run(args, *a, **kwargs)
            if args[:2] == ["docker", "build"]:
                from pathlib import Path
                context = Path(args[-1])
                self.assertEqual((context / "source.js").read_text(), "v2")
                self.assertTrue((context / "Dockerfile").exists())
                for relative in (".env", "node_modules/fake.txt", "coverage/fake.txt", "data/db/fake.txt"):
                    self.assertFalse((context / relative).exists(), relative)
                self.assertIn("--platform=linux/amd64", args)
                self.assertEqual(args[args.index("--tag") + 1], self.image("backend", self.sha))
                self.assertIn(f"org.opencontainers.image.revision={self.sha}", args)
                if advance:
                    advance()
                return subprocess.CompletedProcess(args, 0)
            if args == ["docker", "push", self.image("backend", self.sha)]:
                return subprocess.CompletedProcess(args, 0)
            raise AssertionError(f"Unexpected publish subprocess: {args}")
        output = self.base / "publisher-output.txt"
        with patch.object(cloud, "ROOT", self.repo), patch.object(cloud, "aws_identity"), \
             patch.object(cloud, "run", side_effect=command), patch.object(cloud.subprocess, "run", external), \
             patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
            if exists or post_push_error:
                with self.assertRaisesRegex(ValueError, "already exists" if exists else "post-push"):
                    cloud.publish("backend", self.sha, cfg())
            else:
                cloud.publish("backend", self.sha, cfg())
        return operations, output

    def test_archive_publish_receipt_and_real_cli_writer(self):
        operations, output = self.publish()
        outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
        self.assertEqual(outputs["source_sha"], self.sha)
        self.assertEqual(outputs["repository_fingerprint"], repository_fingerprint(cfg(), "backend"))
        self.assertEqual(sum(args[:2] == ["docker", "push"] for args in operations), 1)
        result, _ = self.cli(receipt=outputs["repository_fingerprint"])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_post_push_failure_has_no_receipt_and_existing_tag_blocks_retry(self):
        operations, output = self.publish(post_push_error=True)
        self.assertTrue(any(args[:2] == ["docker", "push"] for args in operations))
        self.assertFalse(output.exists())
        retry, _ = self.publish(exists=True)
        self.assertFalse(any(args[0] in ("docker", "git") for args in retry))

    def test_main_source_advance_during_publish_rejects_stale_writer(self):
        def advance():
            (self.peer / "app/backend/source.js").write_text("v3", encoding="utf8")
            self.commit(self.peer)
            self.git(self.peer, "push", "origin", "main")
        self.publish(advance=advance)
        result, _ = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Stale", result.stderr)
        self.assertIn(self.old, self.git(self.remote, "show", "main:k8s-manifests/rollouts/backend-canary.yaml"))
