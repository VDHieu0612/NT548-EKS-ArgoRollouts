import subprocess
import unittest
from unittest.mock import patch

from writer_fixture import WriterFixture
import git_writer


class WriterTests(WriterFixture):
    def test_image_commit_only_changes_one_manifest_and_rerun_adds_no_commit(self):
        head = self.write()
        self.assertEqual(self.git(self.remote, "diff-tree", "--no-commit-id", "--name-only", "-r", head), "k8s-manifests/rollouts/backend-canary.yaml")
        self.assertEqual(self.write(), head)

    def test_non_fast_forward_retries_and_preserves_other_component(self):
        real_run = subprocess.run
        raced = False
        def concurrent(args, *a, **kw):
            nonlocal raced
            if args[:2] == ["git", "push"] and not raced:
                raced = True
                result, _ = self.cli("frontend", repo=self.peer)
                self.assertEqual(result.returncode, 0, result.stderr)
            return real_run(args, *a, **kw)
        with patch.object(git_writer.subprocess, "run", concurrent):
            self.write()
        for name in ("backend-canary", "frontend-bluegreen"):
            self.assertIn(self.sha, self.git(self.remote, "show", f"main:k8s-manifests/rollouts/{name}.yaml"))

    def test_new_source_during_race_blocks_stale_writer(self):
        real_run = subprocess.run
        raced = False
        def concurrent(args, *a, **kw):
            nonlocal raced
            if args[:2] == ["git", "push"] and not raced:
                raced = True
                (self.peer / "app/backend/source.js").write_text("v3")
                self.commit(self.peer)
                self.git(self.peer, "push", "origin", "main")
            return real_run(args, *a, **kw)
        with patch.object(git_writer.subprocess, "run", concurrent):
            with self.assertRaisesRegex(ValueError, "Stale"):
                self.write()
        self.assertIn(self.old, self.git(self.remote, "show", "main:k8s-manifests/rollouts/backend-canary.yaml"))

    def test_branch_protection_denial_does_not_force_push(self):
        real_run = subprocess.run
        pushes = []
        def denied(args, *a, **kw):
            if args[:2] == ["git", "push"]:
                pushes.append(args)
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="protected branch")
            return real_run(args, *a, **kw)
        with patch.object(git_writer.subprocess, "run", denied):
            with self.assertRaisesRegex(ValueError, "Push denied"):
                self.write()
        self.assertEqual(len(pushes), 1)
        self.assertNotIn("--force", pushes[0])

    def test_feature_writer_is_rejected_before_fetch_or_push(self):
        with patch.object(git_writer, "run") as command:
            with self.assertRaises(ValueError):
                git_writer.write_manifest("backend", self.sha, self.image("backend", self.sha), repo=self.repo, branch="feature/demo")
            command.assert_not_called()

    def test_feature_writer_cannot_mutate_either_branch(self):
        branch = "feat/eks-argo-rollouts-cicd"
        self.git(self.peer, "switch", "-c", branch)
        self.git(self.peer, "push", "origin", branch)
        before = self.git(self.remote, "rev-parse", branch)
        with self.assertRaises(ValueError):
            git_writer.write_manifest("backend", self.sha, self.image("backend", self.sha), repo=self.repo, branch=branch)
        self.assertEqual(self.git(self.remote, "rev-parse", branch), before)

    def test_busy_main_exhausts_bounded_retries_without_force_push(self):
        real_run = subprocess.run
        pushes = []
        def concurrent(args, *a, **kw):
            if args[:2] == ["git", "push"]:
                pushes.append(args)
                (self.peer / "unrelated.txt").write_text(str(len(pushes)), encoding="utf8")
                self.commit(self.peer)
                self.git(self.peer, "push", "origin", "main")
            return real_run(args, *a, **kw)
        with patch.object(git_writer.subprocess, "run", concurrent):
            with self.assertRaisesRegex(ValueError, "Target kept advancing"):
                self.write()
        self.assertEqual(len(pushes), 3)
        self.assertFalse(any(any(arg.startswith(("--force", "+")) for arg in command) for command in pushes))
        self.assertIn(self.old, self.git(self.remote, "show", "main:k8s-manifests/rollouts/backend-canary.yaml"))


if __name__ == "__main__":
    unittest.main()
