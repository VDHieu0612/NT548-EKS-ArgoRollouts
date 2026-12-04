"""Negative tests: validate_monitoring.py must reject broken interfaces, not only pass the good one."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_monitoring as vm  # noqa: E402

FILES = [vm.SERVICEMONITOR, vm.TEMPLATE, vm.DASHBOARD, vm.K6, vm.ROLLOUT, vm.SERVICES, vm.SERVER]


class ValidatorRejects(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="nt548-monitoring-"))
        for relative in FILES:
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(vm.ROOT / relative, self.root / relative)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def mutate(self, relative, old, new):
        path = self.root / relative
        text = path.read_text(encoding="utf8")
        self.assertIn(old, text, f"fixture text not found in {relative}")
        path.write_text(text.replace(old, new, 1), encoding="utf8")

    def assertRejected(self, fragment):
        with self.assertRaises(ValueError) as caught:
            vm.validate(self.root)
        self.assertIn(fragment, str(caught.exception))

    def test_current_repository_passes(self):
        self.assertIn("success-rate", vm.validate(self.root))

    def test_wrong_port_name(self):
        self.mutate(vm.SERVICEMONITOR, "- port: http", "- port: metrics")
        self.assertRejected("port name")

    def test_selector_misses_services(self):
        self.mutate(vm.SERVICEMONITOR, "      app: backend\n  namespaceSelector", "      app: api\n  namespaceSelector")
        self.assertRejected("app: backend")

    def test_wrong_scrape_interval(self):
        self.mutate(vm.SERVICEMONITOR, "interval: 15s", "interval: 60s")
        self.assertRejected("15s")

    def test_service_label_removed_from_canary_service(self):
        self.mutate(vm.SERVICES, "  name: backend-canary\n  namespace: app\n  labels:\n    app: backend",
                    "  name: backend-canary\n  namespace: app\n  labels:\n    app: other")
        self.assertRejected("stable and canary Services")

    def test_wrong_template_name(self):
        self.mutate(vm.TEMPLATE, "  name: success-rate\n  namespace", "  name: success\n  namespace")
        self.assertRejected("identity")

    def test_wrong_prometheus_address(self):
        self.mutate(vm.TEMPLATE, "prometheus-kube-prometheus-prometheus.monitoring", "prometheus-operated.monitoring")
        self.assertRejected("Prometheus address")

    def test_threshold_changed(self):
        self.mutate(vm.TEMPLATE, "result[0] >= 0.95", "result[0] >= 0.5")
        self.assertRejected("0.95")

    def test_missing_vector_1_fallback(self):
        self.mutate(vm.TEMPLATE, "            or on() vector(1)", "")
        self.assertRejected("vector(1)")

    def test_missing_nan_filter(self):
        self.mutate(vm.TEMPLATE, ") >= 0\n", ")\n")
        self.assertRejected("NaN")

    def test_missing_all_5xx_guard(self):
        self.mutate(vm.TEMPLATE, "                or on() vector(0)\n", "")
        self.assertRejected("All-5xx")

    def test_selector_not_scoped_to_service(self):
        self.mutate(vm.TEMPLATE, 'service="{{args.service-name}}", route!="/health", status!~"5.."', 'route!="/health", status!~"5.."')
        self.assertRejected("service-name")

    def test_health_probes_not_excluded(self):
        self.mutate(vm.TEMPLATE, 'route!="/health", status!~"5.."', 'status!~"5.."')
        self.assertRejected("/health")

    def test_unknown_metric(self):
        self.mutate(vm.TEMPLATE, 'sum(rate(http_requests_total{namespace="app", service="{{args.service-name}}", route!="/health"}',
                    'sum(rate(http_requests{namespace="app", service="{{args.service-name}}", route!="/health"}')
        self.assertRejected("not exported")

    def test_defaulted_service_name(self):
        self.mutate(vm.TEMPLATE, "    - name: service-name\n", "    - name: service-name\n      value: backend-stable\n")
        self.assertRejected("service-name")

    def test_count_breaks_background_analysis(self):
        self.mutate(vm.TEMPLATE, "      interval: 1m\n", "      interval: 1m\n      count: 3\n")
        self.assertRejected("count")

    def test_dashboard_hardcoded_datasource(self):
        self.mutate(vm.DASHBOARD, '"uid": "${datasource}"', '"uid": "abc"')
        self.assertRejected("datasource variable")

    def test_k6_rate_cap_removed(self):
        self.mutate(vm.K6, "MAX_RATE = 50", "MAX_RATE = 5000")
        self.assertRejected("MAX_RATE = 50")

    def test_rollout_must_pass_canary_service(self):
        self.mutate(vm.ROLLOUT, "value: backend-canary", "value: backend-stable")
        self.assertRejected("backend-canary")

    def test_rollout_integration_accepted(self):
        self.assertIn("referenced by Rollout", vm.validate(self.root))

    def test_duplicate_analysis_is_rejected(self):
        self.mutate(vm.ROLLOUT, "      analysis:\n", "      analysis: {}\n      analysis:\n")
        self.assertRejected("Duplicate YAML key")

    def test_missing_analysis_is_rejected(self):
        doc = vm.load_yaml(self.root, vm.ROLLOUT)
        del doc["spec"]["strategy"]["canary"]["analysis"]
        (self.root / vm.ROLLOUT).write_text(yaml.safe_dump(doc), encoding="utf8")
        self.assertRejected("background analysis")

    def test_wrong_starting_step_is_rejected(self):
        self.mutate(vm.ROLLOUT, "startingStep: 1", "startingStep: 2")
        self.assertRejected("step 1")


if __name__ == "__main__":
    unittest.main()
