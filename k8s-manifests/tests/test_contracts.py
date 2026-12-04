from pathlib import Path
import shutil
import tempfile
import unittest

from validate import ROOT, validate


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-contract-")
        self.repo = Path(self.temp.name)
        for name in ("k8s-manifests/base/namespace.yaml", "k8s-manifests/services/services.yaml",
                     "k8s-manifests/base/mongodb.yaml", "k8s-manifests/base/ingress.yaml",
                     "k8s-manifests/rollouts/backend-canary.yaml", "k8s-manifests/rollouts/frontend-bluegreen.yaml",
                     ".github/workflows/ci-backend.yml", ".github/workflows/ci-frontend.yml"):
            dest = self.repo / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)

    def tearDown(self):
        self.temp.cleanup()

    def change(self, file, old, new):
        path = self.repo / file
        path.write_text(path.read_text().replace(old, new), encoding="utf8")

    def test_valid_contract(self):
        self.assertEqual(validate(self.repo), 11)

    def test_wrong_backend_port(self):
        self.change("k8s-manifests/services/services.yaml", "targetPort: 5000", "targetPort: 80")
        with self.assertRaisesRegex(ValueError, "ports"):
            validate(self.repo)

    def test_revision_hash_is_not_pinned(self):
        self.change("k8s-manifests/services/services.yaml", "  selector:\n", "  selector:\n    rollouts-pod-template-hash: old\n")
        with self.assertRaisesRegex(ValueError, "selector"):
            validate(self.repo)

    def test_public_database_style_service_not_allowed(self):
        self.change("k8s-manifests/services/services.yaml", "type: ClusterIP", "type: LoadBalancer")
        with self.assertRaisesRegex(ValueError, "internal"):
            validate(self.repo)

    def test_ci_write_permission_is_not_enabled(self):
        self.change(".github/workflows/ci-backend.yml", "contents: read", "contents: write")
        with self.assertRaisesRegex(ValueError, "read-only"):
            validate(self.repo)

    def test_manifest_trigger_loop_is_not_added(self):
        self.change(".github/workflows/ci-frontend.yml", "'app/frontend/**'", "'k8s-manifests/**'")
        with self.assertRaisesRegex(ValueError, "Path filters"):
            validate(self.repo)

    def test_feature_ref_cannot_replace_main_gate(self):
        self.change(".github/workflows/ci-backend.yml", "refs/heads/main", "refs/heads/feature/demo")
        with self.assertRaisesRegex(ValueError, "main-only"):
            validate(self.repo)

    def test_pr_exclusion_cannot_be_removed(self):
        self.change(".github/workflows/ci-frontend.yml", "github.event_name != 'pull_request' &&", "")
        with self.assertRaisesRegex(ValueError, "exclude PRs"):
            validate(self.repo)

    def test_wrong_environment_is_rejected(self):
        self.change(".github/workflows/ci-backend.yml", "environment: dev-publish", "environment: other")
        with self.assertRaisesRegex(ValueError, "two dev Environments"):
            validate(self.repo)

    def test_cancelled_run_must_not_force_deploy(self):
        self.change(".github/workflows/ci-backend.yml", "!cancelled()", "always()")
        with self.assertRaisesRegex(ValueError, "cancelled runs"):
            validate(self.repo)

    def test_untrusted_ci_cannot_request_oidc(self):
        self.change(".github/workflows/ci-frontend.yml", "  build:\n", "  build:\n    permissions:\n      contents: read\n      id-token: write\n")
        with self.assertRaisesRegex(ValueError, "Only cloud jobs"):
            validate(self.repo)


if __name__ == "__main__":
    unittest.main()
