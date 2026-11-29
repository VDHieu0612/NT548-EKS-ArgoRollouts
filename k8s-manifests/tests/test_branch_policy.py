from pathlib import Path
import json
import os
import sys
import unittest
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from branch_policy import FEATURE, validate_branch, validate_cluster
from common import deployment_branch, ecr_prefix, repository, repository_fingerprint, verify_repository_fingerprint
from read_request import operation
from request_run import prepare
from render import render
from test_cloud import cfg


class BranchPolicyTests(unittest.TestCase):
    def test_feature_profile_has_separate_ecr_namespace(self):
        values = {**cfg(), "DEPLOY_BRANCH": FEATURE}
        self.assertEqual(repository(values, "backend"), "123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548-rollouts-lab/backend")
        with self.assertRaises(ValueError):
            render(values)  # Main image refs may not enter the lab cluster.

    def test_feature_cannot_override_prefix_to_shared_repository(self):
        with self.assertRaises(ValueError):
            ecr_prefix({"DEPLOY_BRANCH": FEATURE, "ECR_PREFIX": "nt548"})

    def test_mismatched_environment_account_cannot_write_unpublished_image_uri(self):
        publisher = {**cfg(), "DEPLOY_BRANCH": FEATURE}
        writer = {**publisher, "AWS_ACCOUNT_ID": "999999999999"}
        receipt = repository_fingerprint(publisher, "backend")
        verify_repository_fingerprint(publisher, "backend", receipt)
        with self.assertRaisesRegex(ValueError, "do not match"):
            verify_repository_fingerprint(writer, "backend", receipt)
        with self.assertRaises(ValueError):
            verify_repository_fingerprint(publisher, "backend", "")

    def test_workflow_ref_must_match_target_branch(self):
        with patch.dict(os.environ, {"GITHUB_REF": f"refs/heads/{FEATURE}"}):
            with self.assertRaises(ValueError):
                deployment_branch({"DEPLOY_BRANCH": "main"})

    def test_unknown_branch_cannot_run_cloud_operations(self):
        with self.assertRaises(ValueError):
            validate_branch("feature/arbitrary")

    def test_cluster_isolation_is_enforced_in_both_directions(self):
        validate_cluster(FEATURE, "nt548-rollouts-lab-cluster")
        with self.assertRaises(ValueError):
            validate_cluster(FEATURE, "nt548-dev-cluster")
        with self.assertRaises(ValueError):
            validate_cluster("main", "nt548-rollouts-lab-cluster")

    def test_push_control_file_enables_deploy_existing_without_default_workflow(self):
        values = {FEATURE: {"backend": "deploy-existing"}}
        self.assertEqual(operation("push", FEATURE, "backend", values), "deploy-existing")
        self.assertEqual(operation("pull_request", "1/merge", "backend", values, "release"), "checks")

    def test_single_component_request_clears_previous_other_component_operation(self):
        with tempfile.TemporaryDirectory(prefix="nt548-request-") as temp:
            root = Path(temp)
            path = root / "k8s-manifests/config/ci-request.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"main": {"backend": "release"}, FEATURE: {"backend": "bootstrap", "frontend": "bootstrap"}}))
            with patch("request_run.subprocess.check_output", return_value=FEATURE):
                prepare("deploy-existing", "backend", FEATURE, root)
            values = json.loads(path.read_text())
            self.assertEqual(values[FEATURE]["frontend"], "checks")
            self.assertEqual(values[FEATURE]["backend"], "deploy-existing")
            self.assertEqual(values["main"]["backend"], "release")
