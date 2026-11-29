import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cloud
from common import documents
from render import render


def cfg():
    sha = "a" * 40
    return {"AWS_ACCOUNT_ID": "123456789012", "AWS_REGION": "us-east-1", "DEPLOY_BRANCH": "main", "EKS_CLUSTER_NAME": "fixture",
            "BACKEND_IMAGE": f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/backend:{sha}",
            "FRONTEND_IMAGE": f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/frontend:{sha}"}


class RenderTests(unittest.TestCase):
    def test_complete_environment_has_no_tokens_and_revision_matches_image(self):
        rendered = render(cfg())
        self.assertEqual(len(rendered), 6)
        self.assertNotIn("__BACKEND", "".join(rendered.values()))
        backend = documents(rendered["rollouts/backend-canary.yaml"])[0]
        env = backend["spec"]["template"]["spec"]["containers"][0]["env"]
        self.assertEqual(next(e["value"] for e in env if e["name"] == "APP_VERSION"), "a" * 40)

    def test_missing_bootstrap_image_fails_before_any_output_is_written(self):
        values = cfg()
        values.pop("FRONTEND_IMAGE")
        with self.assertRaises(ValueError):
            render(values)

    def test_account_and_ecr_mismatch_is_rejected(self):
        values = cfg()
        values["AWS_ACCOUNT_ID"] = "999999999999"
        with self.assertRaises(ValueError):
            render(values)

    def test_auth_uri_cannot_be_accidentally_rendered_into_plain_env(self):
        values = cfg()
        values["MONGODB_URI"] = "mongodb://placeholder:placeholder@mongodb:27017/wanderlust"
        with self.assertRaisesRegex(ValueError, "Secret-based"):
            render(values)


class CloudGuardTests(unittest.TestCase):
    def setUp(self):
        self.ref = patch.dict(os.environ, {"GITHUB_REF": ""})
        self.ref.start()
        self.addCleanup(self.ref.stop)

    def test_ecr_existing_tag_blocks_docker_and_push(self):
        with patch.object(cloud, "aws_identity"), patch.object(cloud, "run"), patch.object(cloud.subprocess, "run") as command:
            command.return_value = subprocess.CompletedProcess([], 0, stdout="{}", stderr="")
            with self.assertRaisesRegex(ValueError, "already exists"):
                cloud.publish("backend", "a" * 40, cfg())
            self.assertEqual(command.call_count, 1)

    def test_ecr_denied_does_not_get_treated_as_absent_image(self):
        with patch.object(cloud, "aws_identity"), patch.object(cloud, "run"), patch.object(cloud.subprocess, "run") as command:
            command.return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="AccessDeniedException")
            with self.assertRaisesRegex(ValueError, "Cannot establish"):
                cloud.publish("backend", "a" * 40, cfg())
            self.assertEqual(command.call_count, 1)

    def test_pending_manual_revision_is_not_replaced(self):
        desired = {"spec": {"template": {"spec": {"containers": [{"name": "backend", "image": "v2"}]}}}}
        live = copy.deepcopy(desired)
        live["spec"]["template"]["spec"]["containers"][0]["image"] = "v1"
        live["status"] = {"pauseConditions": [{"reason": "CanaryPauseStep"}]}
        with self.assertRaisesRegex(ValueError, "paused"):
            cloud.guard_pending(live, desired)

    def test_same_pending_revision_can_be_reconciled(self):
        desired = {"spec": {"template": {"spec": {"containers": [{"image": "v2"}]}}}}
        live = copy.deepcopy(desired)
        live["status"] = {"pauseConditions": [{"reason": "CanaryPauseStep"}]}
        cloud.guard_pending(live, desired)

    def test_preflight_rejects_wrong_node_architecture(self):
        def kube(*args, **kwargs):
            if args[:2] == ("get", "crd"):
                return json.dumps({"spec": {"versions": [{"name": "v1alpha1", "served": True}]}})
            if args[:2] == ("get", "ingressclass"):
                return json.dumps({"spec": {"controller": "k8s.io/ingress-nginx"}})
            if args[:2] == ("get", "nodes"):
                return json.dumps({"items": [{"metadata": {"labels": {"kubernetes.io/arch": "arm64"}}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}]})
            return "{}"
        with self.assertRaisesRegex(ValueError, "AMD64"):
            cloud.preflight(kube)

    def test_demo_seed_never_deletes_existing_data(self):
        calls = []
        cloud.seed_demo(lambda *args, **kw: calls.append((args, kw)), cloud.ROOT)
        script = calls[0][1]["data"]
        self.assertIn("countDocuments({}) === 0", script)
        self.assertNotIn("deleteMany", script)
        self.assertNotIn("drop(", script)


if __name__ == "__main__":
    unittest.main()
