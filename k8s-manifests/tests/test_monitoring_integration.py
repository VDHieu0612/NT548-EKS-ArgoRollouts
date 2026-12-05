import copy
from contextlib import ExitStack, nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ROOT, documents
from bootstrap_monitoring import bootstrap
from github_fixture import github_environment
from manifest_fixture import MANIFEST_STATES, cfg, manifest_tree
import monitoring_runtime as mon


def up_targets():
    return {"activeTargets": [{"labels": {"namespace": "app", "service": service}, "health": "up"}
                              for service in sorted(mon.SERVICES)]}


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.docs = mon.monitoring_documents()
        self.targets = up_targets()
        self.series = 2
        self.rps = 1
        self.sample_at = 100
        self.rollout = {"status": {"phase": "Healthy", "currentPodHash": "canaryhash"}}
        self.run = {"status": {"phase": "Running", "metricResults": [{"name": "success-rate", "measurements": [{
            "phase": "Successful", "finishedAt": datetime.fromtimestamp(230, timezone.utc).isoformat()}]}]}}
        self.queries = []

    def kube(self, *args, **kwargs):
        if args[:2] == ("get", "--raw"):
            self.assertEqual(len(args), 3)
            url = urlsplit(args[2])
            self.assertIn(url.path, (
                "/api/v1/namespaces/monitoring/services/http:prometheus-kube-prometheus-prometheus:9090/proxy/api/v1/targets",
                "/api/v1/namespaces/monitoring/services/http:prometheus-kube-prometheus-prometheus:9090/proxy/api/v1/query"))
            if url.path.endswith("/targets"):
                data = self.targets
            else:
                query = parse_qs(url.query)["query"][0]
                self.queries.append(query)
                value = 1 if query == "vector(1)" else self.series if query == mon.REQUEST_SERIES else self.rps
                result = [] if value is None else [{"value": [self.sample_at, str(value)]}]
                data = {"resultType": "vector", "result": result}
            return json.dumps({"status": "success", "data": data})
        if args[:2] == ("get", "servicemonitors.monitoring.coreos.com"):
            self.assertEqual(args, ("get", "servicemonitors.monitoring.coreos.com", "backend", "-n", "app", "-o", "json"))
            return json.dumps(self.docs[0])
        if args[:2] == ("get", "analysistemplates.argoproj.io"):
            self.assertEqual(args, ("get", "analysistemplates.argoproj.io", "success-rate", "-n", "app", "-o", "json"))
            return json.dumps(self.docs[1])
        if args[:2] == ("get", "rollout"):
            return json.dumps(self.rollout)
        if args[:2] == ("get", "analysisrun"):
            return json.dumps(self.run)
        raise AssertionError(f"Unexpected mocked Kubernetes command: {args[:2]}")

    def evidence(self):
        with patch.object(mon.time, "monotonic", side_effect=[0, 0, 10]), patch.object(mon.time, "sleep"):
            mon.monitoring_evidence(self.kube, timeout=1)

    def canary(self):
        self.rollout["status"].update(phase="Paused", canary={"currentBackgroundAnalysisRunStatus": {"name": "backend-analysis"}})

    def test_bootstrap_renders_only_owned_objects_and_dashboard_source(self):
        self.assertEqual([d["kind"] for d in self.docs], ["ServiceMonitor", "AnalysisTemplate", "ConfigMap"])
        self.assertEqual(self.docs[2]["data"]["backend-rollout.json"], (ROOT / mon.DASHBOARD).read_text(encoding="utf8"))
        self.assertEqual(self.docs[2]["metadata"]["labels"], {"grafana_dashboard": "1"})

    def test_bootstrap_dry_runs_everything_before_first_apply(self):
        calls = []
        bootstrap(lambda *args, **kw: calls.append(args), self.docs, apply=True)
        self.assertEqual(len(calls), 6)
        self.assertTrue(all("--dry-run=server" in args for args in calls[:3]))
        self.assertTrue(all("--dry-run=server" not in args for args in calls[3:]))

    def test_bootstrap_failed_dry_run_prevents_all_writes(self):
        calls = []
        def kube(*args, **kw):
            calls.append(args)
            if len(calls) == 2:
                raise ValueError("fixture denied")
        with self.assertRaises(ValueError):
            bootstrap(kube, self.docs, apply=True)
        self.assertTrue(all("--dry-run=server" in args for args in calls))

    def test_preflight_accepts_reviewed_live_monitoring(self):
        mon.monitoring_preflight(self.kube)

    def test_preflight_reads_exact_named_resources_and_service_proxy(self):
        calls = []
        def kube(*args):
            calls.append(args)
            return self.kube(*args)
        mon.monitoring_preflight(kube)
        self.assertEqual(calls, [
            ("get", "servicemonitors.monitoring.coreos.com", "backend", "-n", "app", "-o", "json"),
            ("get", "analysistemplates.argoproj.io", "success-rate", "-n", "app", "-o", "json"),
            ("get", "--raw", "/api/v1/namespaces/monitoring/services/http:prometheus-kube-prometheus-prometheus:9090/proxy/api/v1/query?query=vector%281%29"),
        ])

    def test_missing_monitoring_fails_with_bootstrap_instruction(self):
        with self.assertRaisesRegex(ValueError, "bootstrap_monitoring.py"):
            mon.monitoring_preflight(lambda *args, **kw: (_ for _ in ()).throw(ValueError("fixture missing")))

    def test_live_threshold_drift_is_rejected(self):
        self.docs[1]["spec"]["metrics"][0]["successCondition"] = "result[0] >= 0.5"
        with self.assertRaisesRegex(ValueError, "differs"):
            mon.monitoring_preflight(self.kube)

    def test_live_dry_run_cannot_bypass_abort(self):
        self.docs[1]["spec"]["dryRun"] = [{"metricName": "success-rate"}]
        with self.assertRaisesRegex(ValueError, "dry-run"):
            mon.monitoring_preflight(self.kube)

    def test_proxy_denial_or_error_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "named Service proxy"):
            mon.prometheus_api(lambda *args: (_ for _ in ()).throw(ValueError("denied")), "/api/v1/targets")
        with self.assertRaisesRegex(ValueError, "unavailable"):
            mon.prometheus_api(lambda *args: json.dumps({"status": "error"}), "/api/v1/targets")

    def test_initial_healthy_revision_has_scrape_and_request_evidence(self):
        self.evidence()

    def test_missing_or_down_scrape_target_is_not_a_pass(self):
        down = copy.deepcopy(self.targets)
        down["activeTargets"][0]["health"] = "down"
        for targets in ({"activeTargets": []}, {"activeTargets": [self.targets["activeTargets"][0]]}, down):
            self.targets = targets
            with self.assertRaisesRegex(ValueError, "UP scrape targets"):
                self.evidence()

    def test_missing_request_series_and_probes_only_are_not_a_pass(self):
        for value in (None, 0):
            self.series = value
            with self.assertRaisesRegex(ValueError, "health probes alone"):
                self.evidence()

    def test_no_canary_traffic_cannot_use_template_fallback_as_evidence(self):
        self.canary()
        for value in (None, 0, float("nan")):
            self.rps = value
            with self.assertRaisesRegex(ValueError, "vector\\(1\\).*not accepted"):
                self.evidence()

    def test_old_measurement_before_full_window_is_not_a_pass(self):
        self.canary()
        self.run["status"]["metricResults"][0]["measurements"][0]["finishedAt"] = "1970-01-01T00:02:00Z"
        with self.assertRaisesRegex(ValueError, "full 2m"):
            self.evidence()

    def test_fresh_success_after_full_window_and_canary_traffic_passes(self):
        self.canary()
        self.evidence()
        self.assertIn('rollouts_pod_template_hash="canaryhash"', self.queries[-1])

    def test_scrape_gap_or_new_revision_restarts_the_evidence_window(self):
        self.canary()
        for gap in ("targets", "series", "revision", "analysis"):
            self.rollout["status"]["currentPodHash"] = "canaryhash"
            self.rollout["status"]["canary"]["currentBackgroundAnalysisRunStatus"]["name"] = "backend-analysis"
            self.run["status"]["metricResults"][0]["measurements"][0]["finishedAt"] = datetime.fromtimestamp(200, timezone.utc).isoformat()
            calls = 0
            def tick(_seconds):
                nonlocal calls
                calls += 1
                self.sample_at = 100 + calls * 60
                self.run["status"]["metricResults"][0]["measurements"][0]["finishedAt"] = datetime.fromtimestamp(230, timezone.utc).isoformat()
                self.targets = up_targets()
                self.series = 2
                if calls == 1:
                    if gap == "targets":
                        self.targets = {"activeTargets": []}
                    elif gap == "series":
                        self.series = 0
                    elif gap == "revision":
                        self.rollout["status"]["currentPodHash"] = "newhash"
                    else:
                        self.rollout["status"]["canary"]["currentBackgroundAnalysisRunStatus"]["name"] = "new-analysis"
            self.sample_at = 100
            self.targets = up_targets()
            self.series = 2
            # Measurement at 230 is late enough for the first window (100+120),
            # but too early after the gap/new revision. It must never pass.
            with patch.object(mon.time, "monotonic", side_effect=[0, 0, 5, 10, 20]), patch.object(mon.time, "sleep", side_effect=tick):
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    mon.monitoring_evidence(self.kube, timeout=15)

    def test_analysis_failure_and_rollout_abort_block_deployment(self):
        self.canary()
        for phase in ("Failed", "Error", "Inconclusive"):
            self.run["status"]["phase"] = phase
            with self.assertRaisesRegex(ValueError, "AnalysisRun"):
                self.evidence()
        self.rollout["status"]["abort"] = True
        with self.assertRaisesRegex(ValueError, "aborted"):
            self.evidence()

    def test_revision_label_cannot_inject_promql(self):
        with self.assertRaises(ValueError):
            mon.canary_rate_query('bad"} or vector(1)')

    def test_read_only_rbac_is_scoped_and_has_no_monitoring_create(self):
        docs = documents((ROOT / "k8s-manifests/access/eks-deployer-rbac.yaml").read_text(encoding="utf8"))
        role = next(d for d in docs if d["kind"] == "Role" and d["metadata"]["name"] == "nt548-monitoring-preflight-reader")
        self.assertEqual(role["rules"], [{"apiGroups": [""], "resources": ["services/proxy"],
            "resourceNames": ["http:prometheus-kube-prometheus-prometheus:9090"], "verbs": ["get"]}])
        app = next(d for d in docs if d["kind"] == "Role" and d["metadata"]["namespace"] == "app")
        for rule in app["rules"]:
            if set(rule["resources"]) & {"analysistemplates", "servicemonitors"}:
                self.assertEqual(rule["verbs"], ["get"])
                self.assertTrue(rule["resourceNames"])

    def test_monitoring_changes_have_read_only_ci_coverage(self):
        workflow = documents((ROOT / ".github/workflows/ci-infrastructure.yml").read_text(encoding="utf8"))[0]
        self.assertIn("monitoring/**", workflow["on"]["push"]["paths"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        steps = str(workflow["jobs"]["validate"]["steps"])
        for check in ("validate_monitoring.py", "promql_test.py", "k6_smoke_test.py"):
            self.assertIn(check, steps)


class DeploymentSequenceTests(unittest.TestCase):
    def exercise(self, *, state, preflight_error=None, evidence_error=None):
        import cloud
        calls = []
        def command(args, **kw):
            if args[:2] == ["git", "diff"]:
                return ""
            return "a" * 40
        def kube(*args, **kw):
            calls.append(args)
            return ""
        with ExitStack() as stack:
            stack.enter_context(github_environment())
            tree = stack.enter_context(manifest_tree(cfg(state), state=state))
            stack.enter_context(patch.object(cloud, "latest_tree", return_value=nullcontext(tree)))
            stack.enter_context(patch.object(cloud, "cluster", return_value=nullcontext(kube)))
            stack.enter_context(patch.object(cloud, "run", side_effect=command))
            preflight = stack.enter_context(patch.object(cloud, "preflight", side_effect=preflight_error))
            stack.enter_context(patch.object(cloud, "current_rollout", return_value=None))
            stack.enter_context(patch.object(cloud, "seed_demo"))
            stack.enter_context(patch.object(cloud, "wait_revision"))
            smoke = stack.enter_context(patch.object(cloud, "public_smoke"))
            def evidence(_kube):
                smoke.assert_called_once_with(kube)
                self.assertTrue(any(c[0] == "apply" and "--dry-run=server" not in c for c in calls))
                if evidence_error:
                    raise evidence_error
            monitoring = stack.enter_context(patch.object(cloud, "monitoring_evidence", side_effect=evidence))
            error = preflight_error or evidence_error
            if error:
                with self.assertRaisesRegex(ValueError, str(error)):
                    cloud.deploy(cfg(state))
            else:
                cloud.deploy(cfg(state))
            preflight.assert_called_once_with(kube, tree)
            if preflight_error:
                smoke.assert_not_called()
                monitoring.assert_not_called()
            else:
                smoke.assert_called_once_with(kube)
                monitoring.assert_called_once_with(kube)
        return calls

    def test_missing_monitoring_prevents_any_application_apply(self):
        for state in MANIFEST_STATES:
            with self.subTest(state=state):
                self.assertEqual(self.exercise(state=state, preflight_error=ValueError("monitoring missing")), [])

    def test_evidence_failure_fails_job_without_promote_undo_or_monitoring_writes(self):
        for state in MANIFEST_STATES:
            with self.subTest(state=state):
                calls = self.exercise(state=state, evidence_error=ValueError("no canary traffic"))
                self.assertFalse(any("promote" in c or "undo" in c for c in calls))
                # Only existing app manifests are applied; bootstrap stays provisioner-owned.
                writes = [c for c in calls if c[0] == "apply" and "--dry-run=server" not in c]
                self.assertEqual(len(writes), 5)
                self.assertTrue(all(c[-2:] == ("-n", "app") for c in writes))

    def test_successful_deploy_dry_runs_all_objects_before_writing_in_all_states(self):
        for state in MANIFEST_STATES:
            with self.subTest(state=state):
                calls = self.exercise(state=state)
                applies = [c for c in calls if c[0] == "apply"]
                self.assertEqual(len(applies), 10)
                self.assertTrue(all("--dry-run=server" in c for c in applies[:5]))
                self.assertTrue(all("--dry-run=server" not in c for c in applies[5:]))
                self.assertFalse(any("promote" in c or "undo" in c for c in calls))
