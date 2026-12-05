from contextlib import ExitStack
from pathlib import Path
import json
import sys
import unittest
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from branch_policy import validate_branch, validate_cluster
from common import deployment_branch, ecr_prefix, repository, repository_fingerprint, verify_repository_fingerprint
from read_request import operation
from request_run import prepare
from manifest_fixture import cfg
import cloud
from github_fixture import github_environment, isolate_github


class BranchPolicyTests(unittest.TestCase):
    def setUp(self):
        isolate_github(self)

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
            with github_environment(GITHUB_REF=ref), self.assertRaisesRegex(ValueError, "Workflow ref"):
                deployment_branch({"DEPLOY_BRANCH": "main"})

    def test_pr_event_cannot_access_cloud_even_with_a_main_ref(self):
        with github_environment("pull_request", GITHUB_REF="refs/heads/main"), self.assertRaisesRegex(ValueError, "Only main push"):
            deployment_branch({"DEPLOY_BRANCH": "main"})

    def test_allowed_main_contexts_reach_the_real_guard(self):
        for context in ("local", "main_push", "workflow_dispatch"):
            with self.subTest(context=context), github_environment(context):
                self.assertEqual(deployment_branch(cfg()), "main")

    def assert_cloud_blocked(self, context, message, **overrides):
        # Keep deployment_branch real. Every side-effect boundary is mocked and
        # must remain untouched even if config explicitly asks for main.
        with github_environment(context, **overrides), ExitStack() as stack:
            boundaries = [stack.enter_context(patch.object(cloud, name, side_effect=AssertionError("Unexpected cloud boundary")))
                          for name in ("aws_identity", "run", "latest_tree", "endpoint_probe")]
            boundaries.append(stack.enter_context(patch.object(cloud.subprocess, "run", side_effect=AssertionError("Unexpected external process"))))
            operations = {
                "publish": lambda: cloud.publish("backend", "a" * 40, cfg()),
                "deploy": lambda: cloud.deploy(cfg()),
                "cluster": lambda: self.enter_cluster(),
            }
            for name, operation in operations.items():
                with self.subTest(operation=name), self.assertRaisesRegex(ValueError, message):
                    operation()
            for boundary in boundaries:
                boundary.assert_not_called()

    @staticmethod
    def enter_cluster():
        with cloud.cluster({**cfg(), "EKS_CLUSTER_NAME": "nt548-dev-cluster"}):
            raise AssertionError("Cloud cluster must not be entered")

    def test_pr_blocks_all_cloud_entrypoints_even_with_main_ref(self):
        self.assert_cloud_blocked("pull_request", "Only main push", GITHUB_REF="refs/heads/main")

    def test_feature_push_blocks_all_cloud_entrypoints_with_main_config(self):
        self.assert_cloud_blocked("feature_push", "Workflow ref")

    def test_feature_dispatch_blocks_all_cloud_entrypoints(self):
        self.assert_cloud_blocked("workflow_dispatch", "Workflow ref", GITHUB_REF="refs/heads/feat/fixture")

    def test_untrusted_events_block_all_cloud_entrypoints(self):
        for event in ("pull_request_target", "schedule", "unknown"):
            with self.subTest(event=event):
                self.assert_cloud_blocked("main_push", "Only main push", GITHUB_EVENT_NAME=event)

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
