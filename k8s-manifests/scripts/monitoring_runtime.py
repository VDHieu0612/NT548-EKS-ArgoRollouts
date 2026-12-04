"""Monitoring contracts and read-only deployment evidence; no calls on import."""
from datetime import datetime
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import urlencode

from common import ROOT, documents

PROMETHEUS_SERVICE = "prometheus-kube-prometheus-prometheus"
PROMETHEUS_PROXY = f"/api/v1/namespaces/monitoring/services/http:{PROMETHEUS_SERVICE}:9090/proxy"
TEMPLATE = "monitoring/analysis-templates/success-rate-analysis.yaml"
SERVICEMONITOR = "monitoring/prometheus/servicemonitor.yaml"
DASHBOARD = "monitoring/dashboards/backend-rollout.json"
SERVICES = {"backend-stable", "backend-canary"}
REQUEST_SERIES = 'count(http_requests_total{namespace="app",service=~"backend-stable|backend-canary",route!="/health"})'
ANALYSIS_WINDOW_SECONDS = 120


def canary_rate_query(revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[a-z0-9]{1,64}", revision):
        raise ValueError("Current backend revision is unavailable or invalid; cannot verify canary traffic.")
    return ('sum(rate(http_requests_total{namespace="app",service="backend-canary",'
            f'rollouts_pod_template_hash="{revision}",route!="/health"' + '}[2m]))')


def monitoring_documents(root=ROOT):
    root = Path(root)
    monitor = documents((root / SERVICEMONITOR).read_text(encoding="utf8"))[0]
    template = documents((root / TEMPLATE).read_text(encoding="utf8"))[0]
    dashboard = (root / DASHBOARD).read_text(encoding="utf8")
    json.loads(dashboard)
    configmap = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {
        "name": "nt548-backend-rollout-dashboard", "namespace": "monitoring",
        "labels": {"grafana_dashboard": "1"}}, "data": {"backend-rollout.json": dashboard}}
    expected = [("ServiceMonitor", "backend", "app"), ("AnalysisTemplate", "success-rate", "app")]
    for doc, identity in zip((monitor, template), expected):
        if (doc["kind"], doc["metadata"]["name"], doc["metadata"]["namespace"]) != identity:
            raise ValueError("Monitoring bootstrap resource identity changed; review ownership before applying.")
    return [monitor, template, configmap]


def contains_spec(actual, expected):
    """Allow API-defaulted fields while checking every source field and list item."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and contains_spec(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(contains_spec(a, b) for a, b in zip(actual, expected))
    return actual == expected


def prometheus_api(kube, path, params=None):
    url = PROMETHEUS_PROXY + path + ("?" + urlencode(params) if params else "")
    try:
        reply = json.loads(kube("get", "--raw", url))
    except (ValueError, KeyError, TypeError):
        raise ValueError("Cannot read Prometheus through the named Service proxy. Check monitoring readiness, scoped RBAC and API-server-to-Pod connectivity; no ports or permissions were opened.") from None
    if not isinstance(reply, dict) or reply.get("status") != "success" or not isinstance(reply.get("data"), dict):
        raise ValueError("Prometheus API did not return successful data; monitoring evidence is unavailable.")
    return reply["data"]


def instant_sample(kube, query):
    data = prometheus_api(kube, "/api/v1/query", {"query": query})
    result = data.get("result", [])
    if data.get("resultType") != "vector" or len(result) != 1:
        return None
    try:
        stamp, value = map(float, result[0]["value"])
    except (KeyError, TypeError, ValueError):
        return None
    return (stamp, value) if math.isfinite(stamp) and math.isfinite(value) else None


def monitoring_preflight(kube, root=ROOT):
    for desired, resource in zip(monitoring_documents(root)[:2],
                                 ("servicemonitors.monitoring.coreos.com", "analysistemplates.argoproj.io")):
        try:
            actual = json.loads(kube("get", resource, desired["metadata"]["name"], "-n", "app", "-o", "json"))
        except (ValueError, KeyError, TypeError):
            raise ValueError("Monitoring prerequisite missing or unreadable. Provisioner must run bootstrap_monitoring.py after Add-ons and before application deployment.") from None
        if not contains_spec(actual.get("spec"), desired["spec"]):
            raise ValueError("Live Monitoring spec differs from reviewed source; ask the provisioner to reconcile it.")
        if resource.startswith("analysistemplates"):
            spec = actual["spec"]
            if spec.get("dryRun") or spec.get("templates") or any("count" in metric for metric in spec["metrics"]):
                raise ValueError("Background analysis must not be dry-run, nested or count-limited.")
    sample = instant_sample(kube, "vector(1)")
    if sample is None or sample[1] != 1:
        raise ValueError("Prometheus query API is not ready; infrastructure Monitoring must be ready first.")
    print("Monitoring prerequisites passed: reviewed ServiceMonitor/AnalysisTemplate and reachable Prometheus API. Scrape/traffic evidence is checked after app readiness.")


def targets_ready(data):
    targets = [t for t in data.get("activeTargets", []) if t.get("labels", {}).get("namespace") == "app"
               and t.get("labels", {}).get("service") in SERVICES]
    return {t["labels"]["service"] for t in targets} == SERVICES and all(t.get("health") == "up" for t in targets)


def successful_measurement_after(run, stamp):
    if run.get("status", {}).get("phase") not in ("Running", "Successful"):
        return False
    metrics = [m for m in run.get("status", {}).get("metricResults", []) if m.get("name") == "success-rate"]
    if len(metrics) != 1 or not metrics[0].get("measurements"):
        return False
    measurement = metrics[0]["measurements"][-1]
    try:
        finished = datetime.fromisoformat(measurement["finishedAt"].replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, TypeError):
        return False
    return measurement.get("phase") == "Successful" and finished >= stamp


def monitoring_evidence(kube, timeout=300):
    """Never treat vector(1) without targets/traffic as proof of canary health."""
    deadline = time.monotonic() + timeout
    traffic_seen_at = None
    traffic_identity = None
    reason = "waiting for backend scrape targets"
    while time.monotonic() < deadline:
        targets = prometheus_api(kube, "/api/v1/targets", {"state": "active"})
        if targets_ready(targets):
            series = instant_sample(kube, REQUEST_SERIES)
            if series and series[1] > 0:
                live = json.loads(kube("get", "rollout", "backend", "-n", "app", "-o", "json"))
                status = live.get("status", {})
                if status.get("abort") or status.get("phase") == "Degraded":
                    raise ValueError("Backend aborted/degraded during monitoring verification; no undo or promotion was attempted.")
                if status.get("phase") == "Healthy":
                    print("Monitoring evidence passed: both Services have UP targets and application request series. No pending canary analysis is claimed.")
                    return
                analysis = status.get("canary", {}).get("currentBackgroundAnalysisRunStatus", {})
                if analysis.get("name"):
                    identity = (status.get("currentPodHash"), analysis["name"])
                    if identity != traffic_identity:
                        traffic_seen_at = None
                        traffic_identity = identity
                    run = json.loads(kube("get", "analysisrun", analysis["name"], "-n", "app", "-o", "json"))
                    if run.get("status", {}).get("phase") in ("Failed", "Error", "Inconclusive"):
                        raise ValueError("Backend AnalysisRun failed/errored/inconclusive; inspect it and reconcile Git before retrying.")
                    rps = instant_sample(kube, canary_rate_query(status.get("currentPodHash")))
                    if rps and rps[1] > 0:
                        traffic_seen_at = traffic_seen_at or rps[0]
                        if successful_measurement_after(run, traffic_seen_at + ANALYSIS_WINDOW_SECONDS):
                            print("Monitoring evidence passed: UP targets, actual canary request rate and a subsequent successful measurement. Background analysis remains running until manual completion and may still fail later.")
                            return
                    else:
                        traffic_seen_at = None
                    reason = "need current-revision canary traffic through a full 2m analysis window and a subsequent successful measurement"
                else:
                    traffic_seen_at = None
                    reason = "waiting for the current backend background AnalysisRun"
            else:
                traffic_seen_at = None
                reason = "backend HTTP request metric series are missing; health probes alone are insufficient"
        else:
            traffic_seen_at = None
            reason = "both backend Services must have discovered, UP scrape targets"
        time.sleep(5)
    raise ValueError(f"Monitoring evidence incomplete: {reason}. Start approved demo traffic and retry deploy-existing. The no-data vector(1) fallback is not accepted as evidence; no promotion or rollback was performed.")
