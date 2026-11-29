from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import git_writer


class WriterTests(unittest.TestCase):
    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), "-c", "commit.gpgsign=false",
            "-c", f"core.hooksPath={self.base / 'no-hooks'}", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args], text=True, stderr=subprocess.PIPE).strip()

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "--quiet", "-m", "Fixture")
        return self.git(repo, "rev-parse", "HEAD")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-writer-")
        self.base = Path(self.temp.name)
        self.repo = self.base / "source"
        self.repo.mkdir()
        self.git(self.repo, "init", "--quiet", "--template=")
        self.git(self.repo, "branch", "-M", "main")
        for component in ("backend", "frontend"):
            path = self.repo / f"app/{component}/source.js"
            path.parent.mkdir(parents=True)
            path.write_text("v1")
        self.old = self.commit(self.repo)
        for component, name in (("backend", "backend-canary"), ("frontend", "frontend-bluegreen")):
            path = self.repo / f"k8s-manifests/rollouts/{name}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"apiVersion: argoproj.io/v1alpha1\nkind: Rollout\nmetadata:\n  name: {component}\n  namespace: app\nspec:\n  template:\n    spec:\n      containers:\n        - name: {component}\n          image: {self.image(component, self.old)}\n")
        self.commit(self.repo)
        (self.repo / "app/backend/source.js").write_text("v2")
        self.sha = self.commit(self.repo)
        self.remote = self.base / "origin.git"
        self.git(self.repo, "clone", "--bare", str(self.repo), str(self.remote))
        self.git(self.repo, "remote", "add", "origin", str(self.remote))
        self.peer = self.base / "peer"
        self.git(self.repo, "clone", str(self.remote), str(self.peer))

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def image(component, sha):
        return f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/{component}:{sha}"

    def write(self):
        return git_writer.write_manifest("backend", self.sha, self.image("backend", self.sha), repo=self.repo, branch="main")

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
                path = self.peer / "k8s-manifests/rollouts/frontend-bluegreen.yaml"
                path.write_text(path.read_text().replace(self.old, self.sha))
                self.commit(self.peer)
                self.git(self.peer, "push", "origin", "main")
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

    def test_feature_writer_updates_only_feature_ref_and_lab_repository(self):
        branch = "feat/eks-argo-rollouts-cicd"
        main_before = self.git(self.remote, "rev-parse", "main")
        self.git(self.peer, "switch", "-c", branch)
        for name in ("backend-canary", "frontend-bluegreen"):
            path = self.peer / f"k8s-manifests/rollouts/{name}.yaml"
            path.write_text(path.read_text().replace("/nt548/", "/nt548-rollouts-lab/"))
        self.commit(self.peer)
        self.git(self.peer, "push", "origin", branch)
        image = self.image("backend", self.sha).replace("/nt548/", "/nt548-rollouts-lab/")
        git_writer.write_manifest("backend", self.sha, image, repo=self.repo, branch=branch)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), main_before)
        self.assertIn(image, self.git(self.remote, "show", f"{branch}:k8s-manifests/rollouts/backend-canary.yaml"))

    def test_feature_writer_refuses_main_repository_images(self):
        branch = "feat/eks-argo-rollouts-cicd"
        self.git(self.peer, "switch", "-c", branch)
        self.git(self.peer, "push", "origin", branch)
        before = self.git(self.remote, "rev-parse", branch)
        with self.assertRaises(ValueError):
            git_writer.write_manifest("backend", self.sha, self.image("backend", self.sha), repo=self.repo, branch=branch)
        self.assertEqual(self.git(self.remote, "rev-parse", branch), before)


if __name__ == "__main__":
    unittest.main()
