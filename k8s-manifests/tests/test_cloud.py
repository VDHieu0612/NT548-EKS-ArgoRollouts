import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cloud
from common import FILES, documents
from render import render
from github_fixture import isolate_github
from manifest_fixture import MANIFEST_STATES, cfg, manifest_tree


class RenderTests(unittest.TestCase):
    def test_complete_environment_has_no_tokens_and_revision_matches_image(self):
        for state in MANIFEST_STATES:
            values = cfg(state)
            with self.subTest(state=state), manifest_tree(values, state=state) as root:
                rendered = render(values, root)
                self.assertEqual(len(rendered), 6)
                self.assertNotIn("__BACKEND", "".join(rendered.values()))
                self.assertNotRegex("".join(rendered.values()), r"__[A-Z_]+__")
                for component, relative in zip(("backend", "frontend"), FILES[-2:]):
                    rollout = documents(rendered[relative])[0]
                    container = next(c for c in rollout["spec"]["template"]["spec"]["containers"]
                                     if c["name"] == component)
                    self.assertEqual(container["image"], values[f"{component.upper()}_IMAGE"])
                    if component == "backend":
                        self.assertEqual(next(e["value"] for e in container["env"] if e["name"] == "APP_VERSION"), values["BACKEND_IMAGE"].rsplit(":", 1)[1])

    def test_missing_bootstrap_image_fails_before_any_output_is_written(self):
        for component in ("backend", "frontend"):
            values = cfg()
            values.pop(f"{component.upper()}_IMAGE")
            with self.subTest(component=component), manifest_tree(cfg(), state="pre-bootstrap") as root:
                with self.assertRaisesRegex(ValueError, f"{component}: expected configured ECR URI with a full Git SHA tag"):
                    render(values, root)

    def test_account_and_ecr_mismatch_is_rejected(self):
        for state in MANIFEST_STATES:
            values = {**cfg(state), "AWS_ACCOUNT_ID": "999999999999"}
            with self.subTest(state=state), manifest_tree(cfg(state), state=state) as root:
                with self.assertRaisesRegex(ValueError, "backend: expected configured ECR URI with a full Git SHA tag"):
                    render(values, root)

    def test_auth_uri_cannot_be_accidentally_rendered_into_plain_env(self):
        for state in MANIFEST_STATES:
            values = {**cfg(state), "MONGODB_URI": "mongodb://placeholder:placeholder@mongodb:27017/wanderlust"}
            with self.subTest(state=state), manifest_tree(cfg(state), state=state) as root:
                with self.assertRaisesRegex(ValueError, "Secret-based"):
                    render(values, root)

    def test_committed_images_are_authoritative_without_bootstrap_inputs(self):
        without_images = {key: value for key, value in cfg().items() if not key.endswith("_IMAGE")}
        # V1/V2 inputs are intentionally swapped: stale config cannot pin an old release.
        for state, stale in (("post-bootstrap", cfg("post-release")), ("post-release", cfg())):
            committed = cfg(state)
            for values in (without_images, stale):
                with self.subTest(state=state, values=values), manifest_tree(committed, state=state) as root:
                    rendered = render(values, root)
                    for component, relative in zip(("backend", "frontend"), FILES[-2:]):
                        rollout = documents(rendered[relative])[0]
                        container = next(c for c in rollout["spec"]["template"]["spec"]["containers"]
                                         if c["name"] == component)
                        self.assertEqual(container["image"], committed[f"{component.upper()}_IMAGE"])
                        if component == "backend":
                            self.assertEqual(next(e["value"] for e in container["env"] if e["name"] == "APP_VERSION"), committed["BACKEND_IMAGE"].rsplit(":", 1)[1])

    def test_invalid_images_are_rejected_in_all_manifest_states(self):
        for component in ("backend", "frontend"):
            valid = cfg()[f"{component.upper()}_IMAGE"]
            invalid = [valid.replace(old, new) for old, new in (
                ("123456789012", "999999999999"), ("us-east-1", "us-west-2"),
                (f"nt548/{component}", f"other/{component}"),
                (f"nt548/{component}", "nt548/another-component"),
                ("a" * 40, "a" * 7), ("a" * 40, "latest"),
                ("a" * 40, "A" * 40), ("a" * 40, "g" * 40),
            )]
            invalid += [valid.split(":")[0], valid.split(":")[0] + "@sha256:" + "a" * 64]
            for image in invalid:
                for state in MANIFEST_STATES:
                    with self.subTest(component=component, image=image, state=state):
                        bad = {**cfg(state), f"{component.upper()}_IMAGE": image}
                        with manifest_tree(bad, state=state) as root:
                            values = bad if state == "pre-bootstrap" else cfg(state)
                            with self.assertRaisesRegex(ValueError, f"{component}: expected configured ECR URI with a full Git SHA tag"):
                                render(values, root)

    def test_configured_ecr_uri_mismatch_is_rejected_in_all_states(self):
        for component in ("backend", "frontend"):
            for state in MANIFEST_STATES:
                with self.subTest(component=component, state=state), manifest_tree(cfg(state), state=state) as root:
                    values = {**cfg(state), f"ECR_{component.upper()}_URI": f"123456789012.dkr.ecr.us-east-1.amazonaws.com/other/{component}"}
                    with self.assertRaisesRegex(ValueError, "ECR URI does not match the configured account and Terraform repository"):
                        render(values, root)

    def test_fixture_handles_all_source_states_without_modifying_source(self):
        for source_state in MANIFEST_STATES:
            foreign = {key: value.replace("123456789012", "999999999999") for key, value in cfg(source_state).items()}
            with manifest_tree(foreign, state=source_state) as source:
                before = {relative: (source / "k8s-manifests" / relative).read_bytes() for relative in FILES}
                for state in MANIFEST_STATES:
                    with self.subTest(source_state=source_state, state=state):
                        with manifest_tree(cfg(state), state=state, source=source) as root:
                            self.assertNotEqual(root, source)
                            rendered = render(cfg(state), root)
                            self.assertNotIn("999999999999", "".join(rendered.values()))
                            self.assertIn(cfg(state)["BACKEND_IMAGE"], rendered[FILES[-2]])
                            self.assertIn(cfg(state)["FRONTEND_IMAGE"], rendered[FILES[-1]])
                        self.assertFalse(root.exists())
                self.assertEqual(before, {relative: (source / "k8s-manifests" / relative).read_bytes() for relative in FILES})


class CloudGuardTests(unittest.TestCase):
    def setUp(self):
        isolate_github(self)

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
