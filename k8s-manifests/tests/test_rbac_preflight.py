"""Exact kubectl argument contracts; no AWS, kubeconfig or live Kubernetes access."""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cloud
from github_fixture import github_environment
from manifest_fixture import MANIFEST_STATES, cfg, manifest_tree


# Independent expected argv: do not build these from the production permission list.
AUTH_COMMANDS = (
    ("auth", "can-i", "get", "deployments.apps", "-n", "app"),
    ("auth", "can-i", "create", "deployments.apps", "-n", "app"),
    ("auth", "can-i", "patch", "deployments.apps", "-n", "app"),
    ("auth", "can-i", "get", "services", "-n", "app"),
    ("auth", "can-i", "create", "services", "-n", "app"),
    ("auth", "can-i", "patch", "services", "-n", "app"),
    ("auth", "can-i", "get", "ingresses.networking.k8s.io", "-n", "app"),
    ("auth", "can-i", "create", "ingresses.networking.k8s.io", "-n", "app"),
    ("auth", "can-i", "patch", "ingresses.networking.k8s.io", "-n", "app"),
    ("auth", "can-i", "get", "rollouts.argoproj.io", "-n", "app"),
    ("auth", "can-i", "create", "rollouts.argoproj.io", "-n", "app"),
    ("auth", "can-i", "patch", "rollouts.argoproj.io", "-n", "app"),
    ("auth", "can-i", "list", "pods", "-n", "app"),
    ("auth", "can-i", "get", "pods", "-n", "app"),
    ("auth", "can-i", "create", "pods", "--subresource=exec", "-n", "app"),
)


class PreflightKube:
    """Healthy infrastructure, with no catch-all success for unknown commands."""
    def __init__(self, denied=None, error=None):
        self.calls = []
        self.denied = denied
        self.error = error
        controller = {"items": [{"status": {"availableReplicas": 1}, "spec": {
            "template": {"spec": {"containers": [{"image": "registry.k8s.io/ingress-nginx/controller:v1.15.1"}]}}}}]}
        self.reads = {
            ("get", "namespace", "app"): {},
            ("get", "crd", "rollouts.argoproj.io", "-o", "json"): {"spec": {"versions": [{"name": "v1alpha1", "served": True}]}},
            ("get", "ingressclass", "nginx", "-o", "json"): {"spec": {"controller": "k8s.io/ingress-nginx"}},
            ("get", "nodes", "-o", "json"): {"items": [{"metadata": {"labels": {"kubernetes.io/arch": "amd64"}},
                "status": {"conditions": [{"type": "Ready", "status": "True"}]}}]},
            ("get", "deployments", "-n", "argo-rollouts", "-o", "json"): controller,
            ("get", "deployments", "-n", "ingress-nginx", "-o", "json"): controller,
            ("get", "services", "-n", "ingress-nginx", "-o", "json"): {"items": [{"spec": {"type": "LoadBalancer"},
                "status": {"loadBalancer": {"ingress": [{"hostname": "fixture.example.invalid"}]}}}]},
        }

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        if kwargs:
            raise AssertionError(f"Unexpected Kubernetes keyword arguments: {kwargs}")
        if args in self.reads:
            return json.dumps(self.reads[args])
        if args in AUTH_COMMANDS:
            if args == self.denied:
                if self.error:
                    raise self.error
                return "no\n"
            return "yes\n"
        raise AssertionError(f"Unexpected Kubernetes arguments: {args}")


class PermissionCommandTests(unittest.TestCase):
    def test_regular_resources_preserve_api_group(self):
        for resource in ("pods", "deployments.apps", "ingresses.networking.k8s.io", "rollouts.argoproj.io"):
            with self.subTest(resource=resource):
                kube = Mock(return_value="yes\n")
                cloud.require_kubernetes_permission(kube, "patch", resource)
                kube.assert_called_once_with("auth", "can-i", "patch", resource, "-n", "app")

    def test_subresources_use_separate_flag(self):
        for verb, subresource in (("create", "exec"), ("get", "log")):
            with self.subTest(subresource=subresource):
                kube = Mock(return_value="yes")
                cloud.require_kubernetes_permission(kube, verb, "pods", subresource=subresource)
                kube.assert_called_once_with("auth", "can-i", verb, "pods", f"--subresource={subresource}", "-n", "app")

    def test_named_resources_preserve_name_and_api_group(self):
        for resource, name in (("servicemonitors.monitoring.coreos.com", "backend"),
                               ("analysistemplates.argoproj.io", "success-rate"), ("pods", "exec")):
            with self.subTest(resource=resource, name=name):
                kube = Mock(return_value="yes")
                cloud.require_kubernetes_permission(kube, "get", resource, resource_name=name)
                kube.assert_called_once_with("auth", "can-i", "get", f"{resource}/{name}", "-n", "app")

    def test_named_service_proxy_preserves_colons_and_namespace(self):
        kube = Mock(return_value="yes")
        cloud.require_kubernetes_permission(kube, "get", "services", subresource="proxy",
                                            resource_name="http:prometheus-kube-prometheus-prometheus:9090", namespace="monitoring")
        kube.assert_called_once_with("auth", "can-i", "get", "services/http:prometheus-kube-prometheus-prometheus:9090",
                                     "--subresource=proxy", "-n", "monitoring")

    def test_named_pod_logs_preserve_both_name_and_subresource(self):
        kube = Mock(return_value="yes")
        cloud.require_kubernetes_permission(kube, "get", "pods", resource_name="backend-pod", subresource="log")
        kube.assert_called_once_with("auth", "can-i", "get", "pods/backend-pod", "--subresource=log", "-n", "app")

    def test_cluster_scoped_named_resource_omits_namespace(self):
        kube = Mock(return_value="yes")
        cloud.require_kubernetes_permission(kube, "get", "customresourcedefinitions.apiextensions.k8s.io",
                                            resource_name="rollouts.argoproj.io", namespace=None)
        kube.assert_called_once_with("auth", "can-i", "get", "customresourcedefinitions.apiextensions.k8s.io/rollouts.argoproj.io")

    def test_ambiguous_slash_in_resource_is_rejected_before_kubectl(self):
        for resource in ("pods/exec", "pods/log", "services/proxy", "pods/backend-pod"):
            with self.subTest(resource=resource):
                kube = Mock(return_value="yes")
                with self.assertRaisesRegex(ValueError, "separate"):
                    cloud.require_kubernetes_permission(kube, "get", resource)
                kube.assert_not_called()

    def test_denied_or_unexpected_answers_fail_closed_without_retry(self):
        for answer in ("no", "", "true", "YES", "yes\nno", "yes (allowed)"):
            with self.subTest(answer=answer):
                kube = Mock(return_value=answer)
                with self.assertRaisesRegex(ValueError, "Missing Kubernetes authorization: create pods/exec in app"):
                    cloud.require_kubernetes_permission(kube, "create", "pods", subresource="exec")
                kube.assert_called_once_with("auth", "can-i", "create", "pods", "--subresource=exec", "-n", "app")

    def test_kubectl_error_fails_closed_without_retry(self):
        kube = Mock(side_effect=ValueError("fixture command failed"))
        with self.assertRaisesRegex(ValueError, "Missing Kubernetes authorization"):
            cloud.require_kubernetes_permission(kube, "get", "services", subresource="proxy",
                                                resource_name="http:prometheus-kube-prometheus-prometheus:9090", namespace="monitoring")
        self.assertEqual(kube.call_count, 1)


class PreflightAuthorizationTests(unittest.TestCase):
    def test_real_preflight_uses_exact_authorization_arguments(self):
        kube = PreflightKube()
        with patch.object(cloud, "monitoring_preflight") as monitoring:
            cloud.preflight(kube)
        self.assertEqual([call for call in kube.calls if call[:2] == ("auth", "can-i")], list(AUTH_COMMANDS))
        monitoring.assert_called_once_with(kube, cloud.ROOT)

    def test_real_preflight_denial_stops_before_monitoring(self):
        for command in AUTH_COMMANDS:
            with self.subTest(command=command):
                kube = PreflightKube(denied=command)
                with patch.object(cloud, "monitoring_preflight") as monitoring:
                    with self.assertRaisesRegex(ValueError, "Missing Kubernetes authorization"):
                        cloud.preflight(kube)
                self.assertEqual(kube.calls[-1], command)
                self.assertEqual([call for call in kube.calls if call[:2] == ("auth", "can-i")],
                                 list(AUTH_COMMANDS[:AUTH_COMMANDS.index(command) + 1]))
                monitoring.assert_not_called()

    def test_real_preflight_command_error_stops_before_monitoring(self):
        kube = PreflightKube(denied=AUTH_COMMANDS[-1], error=ValueError("fixture denied"))
        with patch.object(cloud, "monitoring_preflight") as monitoring:
            with self.assertRaisesRegex(ValueError, "Missing Kubernetes authorization: create pods/exec in app"):
                cloud.preflight(kube)
        monitoring.assert_not_called()

    def test_deploy_denied_exec_never_dry_runs_or_applies(self):
        for state in MANIFEST_STATES:
            with self.subTest(state=state), github_environment(), manifest_tree(cfg(state), state=state) as tree:
                kube = PreflightKube(denied=AUTH_COMMANDS[-1])
                with patch.object(cloud, "latest_tree", return_value=nullcontext(tree)), \
                     patch.object(cloud, "cluster", return_value=nullcontext(kube)), \
                     patch.object(cloud, "run", side_effect=["", "a" * 40]) as command, \
                     patch.object(cloud, "monitoring_preflight") as monitoring:
                    with self.assertRaisesRegex(ValueError, "Missing Kubernetes authorization: create pods/exec in app"):
                        cloud.deploy(cfg(state))
                self.assertEqual(command.call_count, 2)
                self.assertTrue(all(call.args[0][0] == "git" for call in command.call_args_list))
                self.assertTrue(all(call[0] in ("get", "auth") for call in kube.calls))
                monitoring.assert_not_called()
