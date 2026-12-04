from pathlib import Path
import json
import os
import sys
import unittest
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from branch_policy import validate_branch, validate_cluster
from common import deployment_branch, ecr_prefix, repository, repository_fingerprint, verify_repository_fingerprint
from read_request import operation
from request_run import prepare
from test_cloud import cfg
import cloud


class BranchPolicyTests(unittest.TestCase):
    def test_only_main_can_access_cloud_or_write_manifests(self):
        for branch in ("feature/arbitrary", "feat/eks-argo-rollouts-cicd", "main-copy", "1/merge", ""):
            with self.subTest(branch=branch), self.assertRaises(ValueError):
                validate_branch(branch)
        self.assertEqual(validate_branch("main"), "main")

    def test_feature_publish_fails_before_any_cloud_call(self):
        with patch.object(cloud, "aws_identity") as identity:
            with self.assertRaises(ValueError):
                cloud.publish("backend", "a" * 40, {**cfg(), "DEPLOY_BRANCH": "feature/demo"})
            identity.assert_not_called()

    def test_repository_names_are_exact_and_cannot_be_overridden(self):
        for name in ("backend", "frontend"):
            self.assertEqual(repository(cfg(), name), f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/{name}")
        with self.assertRaises(ValueError):
            ecr_prefix({"DEPLOY_BRANCH": "main", "ECR_PREFIX": "other"})

    def test_mismatched_account_or_empty_publisher_receipt_is_rejected(self):
        receipt = repository_fingerprint(cfg(), "backend")
        verify_repository_fingerprint(cfg(), "backend", receipt)
        for values, proof in (({**cfg(), "AWS_ACCOUNT_ID": "999999999999"}, receipt), (cfg(), "")):
            with self.assertRaisesRegex(ValueError, "do not match"):
                verify_repository_fingerprint(values, "backend", proof)

    def test_workflow_ref_must_match_main(self):
        for ref in ("refs/heads/feature/demo", "refs/pull/1/merge", "refs/tags/main"):
            with patch.dict(os.environ, {"GITHUB_REF": ref}), self.assertRaises(ValueError):
                deployment_branch({"DEPLOY_BRANCH": "main"})

    def test_pr_event_cannot_access_cloud_even_with_a_main_ref(self):
        with patch.dict(os.environ, {"GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "pull_request"}), self.assertRaises(ValueError):
            deployment_branch({"DEPLOY_BRANCH": "main"})

    def test_cluster_must_be_shared_dev(self):
        validate_cluster("main", "nt548-dev-cluster")
        for name in ("another-cluster", "nt548-rollouts-lab-cluster", ""):
            with self.assertRaises(ValueError):
                validate_cluster("main", name)

    def test_pr_feature_and_unknown_events_always_select_checks(self):
        for event, branch in (("pull_request", "main"), ("pull_request", "1/merge"), ("push", "feature/demo"), ("workflow_dispatch", "feature/demo"), ("other", "main")):
            self.assertEqual(operation(event, branch, "backend", {}, "release"), "checks")

    def test_main_operations_are_preserved(self):
        for mode in ("bootstrap", "release", "deploy-existing", "checks"):
            self.assertEqual(operation("push", "main", "backend", {"main": {"backend": mode}}), mode)
            self.assertEqual(operation("workflow_dispatch", "main", "backend", {}, mode), mode)
        with self.assertRaises(ValueError):
            operation("workflow_dispatch", "main", "backend", {}, "invalid")

    def test_single_component_request_clears_other_component(self):
        with tempfile.TemporaryDirectory(prefix="nt548-request-") as temp:
            root = Path(temp)
            path = root / "k8s-manifests/config/ci-request.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"main": {"backend": "release", "frontend": "release"}}))
            with patch("request_run.subprocess.check_output", return_value="main"):
                prepare("deploy-existing", "backend", "main", root)
            values = json.loads(path.read_text())["main"]
            self.assertEqual(values["frontend"], "checks")
            self.assertEqual(values["backend"], "deploy-existing")
