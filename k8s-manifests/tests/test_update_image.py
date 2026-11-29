import shutil
import subprocess
import tempfile
from pathlib import Path
import unittest

from update_image import plan_update, write_update


class ImageUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory(prefix="nt548-git-base-")
        cls.template = Path(cls.base.name)
        cls.git_at(cls.template, "init", "--quiet", "--template=")
        cls.git_at(cls.template, "config", "core.autocrlf", "false")
        for part in ("backend", "frontend"):
            folder = cls.template / "app" / part
            folder.mkdir(parents=True)
            (folder / "source.js").write_text("v1\n")
        cls.old_sha = cls.commit_at(cls.template)
        for part, file in (("backend", "backend-canary.yaml"), ("frontend", "frontend-bluegreen.yaml")):
            path = cls.template / "k8s-manifests/rollouts" / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((f"# keep comment\r\napiVersion: argoproj.io/v1alpha1\r\nkind: Rollout\r\n"
                              f"metadata:\r\n  name: {part}\r\n  namespace: app\r\nspec:\r\n  template:\r\n"
                              f"    spec:\r\n      containers:\r\n        - name: helper\r\n          image: helper:fixed\r\n"
                              f"        - name: {part}\r\n          image: '{cls.image(part, cls.old_sha)}' # image comment\r\n"
                              "          ports:\r\n            - containerPort: 5000\r\n").encode())
        cls.commit_at(cls.template)
        (cls.template / "app/backend/source.js").write_text("v2\n")
        cls.source_sha = cls.commit_at(cls.template)

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    @staticmethod
    def image(part, sha):
        return f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/{part}:{sha}"

    @staticmethod
    def git_at(repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), "-c", "commit.gpgsign=false",
            "-c", f"core.hooksPath={repo / 'no-hooks'}", "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid", *args], text=True, stderr=subprocess.PIPE).strip()

    @classmethod
    def commit_at(cls, repo):
        cls.git_at(repo, "add", ".")
        cls.git_at(repo, "commit", "--quiet", "-m", "Fixture")
        return cls.git_at(repo, "rev-parse", "HEAD")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-git-case-")
        self.repo = Path(self.temp.name) / "repo"
        shutil.copytree(self.template, self.repo)
        self.path = self.repo / "k8s-manifests/rollouts/backend-canary.yaml"

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, component="backend", sha=None, image=None):
        sha = sha or self.source_sha
        return plan_update(self.repo, component, image or self.image(component, sha), sha)

    def mutate_manifest(self, transform):
        self.path.write_bytes(transform(self.path.read_bytes()))
        return self.commit_at(self.repo)

    def test_targeted_edit_preserves_sidecar_comments_quotes_and_crlf(self):
        path, before, after = self.plan()
        self.assertEqual(after, before.replace(self.old_sha.encode(), self.source_sha.encode()))
        self.assertEqual(path.read_bytes(), before, "Planning must be read-only")
        write_update(path, before, after)
        self.assertEqual(path.read_bytes(), after)

    def test_no_diff_on_rerun(self):
        path, before, after = self.plan()
        write_update(path, before, after)
        self.commit_at(self.repo)
        _, before, after = self.plan()
        self.assertEqual(before, after)

    def test_other_component_commit_does_not_make_backend_stale(self):
        (self.repo / "app/frontend/source.js").write_text("new frontend\n")
        self.commit_at(self.repo)
        self.plan()

    def test_other_workflow_manifest_update_is_preserved(self):
        other = self.repo / "k8s-manifests/rollouts/frontend-bluegreen.yaml"
        other.write_bytes(other.read_bytes().replace(b"helper:fixed", b"helper:changed"))
        self.commit_at(self.repo)
        saved = other.read_bytes()
        write_update(*self.plan())
        self.assertEqual(other.read_bytes(), saved)

    def test_new_component_source_blocks_old_run(self):
        (self.repo / "app/backend/source.js").write_text("v3\n")
        self.commit_at(self.repo)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.plan()

    def test_ci_tooling_change_blocks_old_run(self):
        tool = self.repo / "k8s-manifests/tests/tool.py"
        tool.parent.mkdir(parents=True)
        tool.write_text("changed")
        self.commit_at(self.repo)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.plan()

    def test_dirty_source_is_preserved_and_rejected(self):
        source = self.repo / "app/backend/source.js"
        source.write_text("uncommitted")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.plan()
        self.assertEqual(source.read_text(), "uncommitted")

    def test_dirty_manifest_is_preserved_and_rejected(self):
        before = self.path.read_bytes() + b"# user edit\n"
        self.path.write_bytes(before)
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.plan()
        self.assertEqual(self.path.read_bytes(), before)

    def test_conflict_between_plan_and_write_is_rejected(self):
        path, before, after = self.plan()
        path.write_bytes(before + b"# concurrent change\n")
        with self.assertRaisesRegex(ValueError, "changed since"):
            write_update(path, before, after)

    def test_incorrect_tag_repository_region_or_short_sha_is_rejected(self):
        good = self.image("backend", self.source_sha)
        for image in (good.replace("us-east-1", "us-west-2"), good.replace("/backend:", "/frontend:"),
                      good.replace(self.source_sha, "latest"), good.replace(self.source_sha, self.source_sha[:7])):
            with self.subTest(image=image), self.assertRaises(ValueError):
                self.plan(image=image)

    def test_wrong_namespace_is_rejected(self):
        self.mutate_manifest(lambda s: s.replace(b"namespace: app", b"namespace: other"))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.plan()

    def test_duplicate_image_key_is_rejected(self):
        self.mutate_manifest(lambda s: s.replace(b"          ports:", b"          image: duplicate\r\n          ports:"))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.plan()

    def test_duplicate_container_is_rejected(self):
        self.mutate_manifest(lambda s: s.replace(b"name: helper", b"name: backend"))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.plan()

    def test_unknown_bootstrap_image_is_rejected(self):
        self.mutate_manifest(lambda s: s.replace(self.image("backend", self.old_sha).encode(), b"unverified:latest"))
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.plan()

    def test_exact_bootstrap_token_requires_explicit_allowance(self):
        self.mutate_manifest(lambda s: s.replace(self.image("backend", self.old_sha).encode(), b"__BACKEND_IMAGE__"))
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.plan()
        path, before, after = plan_update(self.repo, "backend", self.image("backend", self.source_sha), self.source_sha, allow_bootstrap=True)
        self.assertIn(self.source_sha.encode(), after)
        self.assertNotIn(b"__BACKEND_IMAGE__", after)

    def test_bootstrap_allowance_does_not_accept_an_arbitrary_image(self):
        self.mutate_manifest(lambda s: s.replace(self.image("backend", self.old_sha).encode(), b"other:latest"))
        with self.assertRaisesRegex(ValueError, "provenance"):
            plan_update(self.repo, "backend", self.image("backend", self.source_sha), self.source_sha, allow_bootstrap=True)

    def test_newer_existing_image_cannot_be_downgraded(self):
        self.mutate_manifest(lambda s: s.replace(self.old_sha.encode(), self.source_sha.encode()))
        (self.repo / "unrelated.txt").write_text("new commit")
        newer = self.commit_at(self.repo)
        self.mutate_manifest(lambda s: s.replace(self.source_sha.encode(), newer.encode()))
        with self.assertRaisesRegex(ValueError, "rollback"):
            self.plan()

    def test_unknown_source_is_rejected(self):
        with self.assertRaises(ValueError):
            self.plan(sha="f" * 40)

    def test_multiple_documents_are_rejected(self):
        self.mutate_manifest(lambda s: s + b"---\r\nkind: Service\r\n")
        with self.assertRaisesRegex(ValueError, "exactly one YAML"):
            self.plan()

    def test_shared_yaml_anchors_require_review(self):
        self.mutate_manifest(lambda s: s.replace(b"image: '123", b"image: &shared '123"))
        with self.assertRaisesRegex(ValueError, "Anchors"):
            self.plan()

    def test_frontend_is_supported(self):
        path, before, after = self.plan(component="frontend")
        self.assertEqual(path.name, "frontend-bluegreen.yaml")
        self.assertEqual(after, before.replace(self.old_sha.encode(), self.source_sha.encode()))


if __name__ == "__main__":
    unittest.main()
