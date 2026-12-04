"""Offline checks for monitoring/: cross-references with the app, Services and Rollout, plus CRD schemas.

  python -B monitoring/tests/validate_monitoring.py               # cross-references only
  python -B monitoring/tests/validate_monitoring.py --schemas      # + pinned CRD schemas (downloads once)

Needs PyYAML (and jsonschema for --schemas), see k8s-manifests/tests/requirements.txt.
No cluster, AWS or Prometheus access. A PASS here does not prove that Prometheus
scrapes the Pods or that an AnalysisRun behaves correctly on EKS.
Exit code 0 = PASS, 1 = FAIL.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "k8s-manifests/tests"))
from yaml_utils import documents  # noqa: E402
MON = Path("monitoring")
SERVICEMONITOR = MON / "prometheus/servicemonitor.yaml"
TEMPLATE = MON / "analysis-templates/success-rate-analysis.yaml"
DASHBOARD = MON / "dashboards/backend-rollout.json"
K6 = MON / "load-testing/k6-load-test.js"
ROLLOUT = Path("k8s-manifests/rollouts/backend-canary.yaml")
SERVICES = Path("k8s-manifests/services/services.yaml")
SERVER = Path("app/backend/server.js")
PROMETHEUS = "http://prometheus-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090"
TARGET_LABELS = {"namespace", "service", "pod", "container", "endpoint", "job", "instance",
                 "rollouts_pod_template_hash", "le", "__name__"}
STANDARD_METRICS = {"up"}

# Versions deployed by terraform/environments/*: argo-rollouts chart 2.37.7 (app v1.7.2),
# kube-prometheus-stack 61.3.2 (prometheus-operator v0.75.1).
CRDS = {
    "AnalysisTemplate": ("https://raw.githubusercontent.com/argoproj/argo-rollouts/v1.7.2/manifests/crds/analysis-template-crd.yaml",
                         "1a0a3f3d03fda256a56cd71d8bd188d0b2227e3b50ae98cf34815277b8e0b369", "v1alpha1"),
    "ServiceMonitor": ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/v0.75.1/example/prometheus-operator-crd/monitoring.coreos.com_servicemonitors.yaml",
                       "2c6defeccf25318416c2965d4fb20bdbcd45c9cfa893bfe87ede738a436d9135", "v1"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_docs(root, relative):
    return [d for d in documents((root / relative).read_text(encoding="utf8")) if d is not None]


def load_yaml(root, relative):
    docs = load_docs(root, relative)
    require(len(docs) == 1, f"{relative}: expected exactly one YAML document")
    return docs[0]


def app_metrics(root):
    """Metric names and label names that app/backend/server.js actually registers."""
    source = (root / SERVER).read_text(encoding="utf8")
    metrics, labels = set(), set()
    for block in re.finditer(r"new client\.(Counter|Histogram|Gauge|Summary)\(\{(.*?)\}\);", source, re.S):
        kind, body = block.groups()
        name = re.search(r"name:\s*'([a-zA-Z_:][a-zA-Z0-9_:]*)'", body).group(1)
        metrics |= {name} if kind in ("Counter", "Gauge") else {f"{name}_bucket", f"{name}_sum", f"{name}_count"}
        found = re.search(r"labelNames:\s*\[([^\]]*)\]", body)
        if found:
            labels |= set(re.findall(r"'([a-zA-Z_][a-zA-Z0-9_]*)'", found.group(1)))
    prefix = re.search(r"collectDefaultMetrics\(\{[^}]*prefix:\s*'([a-z_]+)'", source)
    require(metrics, f"{SERVER}: no prom-client metrics found")
    require("app.get('/metrics'" in source, f"{SERVER}: /metrics route missing")
    require("app.get('/error'" in source, f"{SERVER}: /error route used by the auto-rollback demo is missing")
    return metrics, labels, prefix.group(1) if prefix else None


def selectors_in(expr):
    """Yield (metric, {label: (op, value)}) for each vector selector in a PromQL expression."""
    for match in re.finditer(r"\b([a-zA-Z_:][a-zA-Z0-9_:]*)\{([^{}]*)\}", expr):
        matchers = {}
        for m in re.finditer(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*(=~|!~|!=|=)\s*"([^"]*)"', match.group(2)):
            matchers[m.group(1)] = (m.group(2), m.group(3))
        yield match.group(1), matchers


def check_expr(expr, where, metrics, labels, prefix):
    found = list(selectors_in(expr))
    require(found, f"{where}: no metric selector found")
    for metric, matchers in found:
        known = metric in metrics or metric in STANDARD_METRICS or (prefix and metric.startswith(prefix))
        require(known, f"{where}: metric {metric} is not exported by {SERVER}")
        require("namespace" in matchers, f"{where}: {metric} must be namespace-scoped")
        for label in matchers:
            require(label in labels or label in TARGET_LABELS, f"{where}: label {label} is not emitted for {metric}")
        if metric.startswith("http_request") and "topk" not in expr:
            # Probes hit /health every few seconds; counting them would hide canary errors.
            require(matchers.get("route") == ("!=", "/health"), f"{where}: {metric} must exclude route /health")


def resolve(text, values):
    """Resolve {{args.x}} the way Argo Rollouts does (plain substitution over the metric)."""
    def one(match):
        require(match.group(1) in values, f"arg {match.group(1)} has no value")
        return values[match.group(1)]
    return re.sub(r"\{\{args\.([a-z0-9-]+)\}\}", one, text)


def validate(root=ROOT):
    root = Path(root)
    rollout = load_yaml(root, ROLLOUT)
    namespace = rollout["metadata"]["namespace"]
    pod_labels = rollout["spec"]["template"]["metadata"]["labels"]
    container = next(c for c in rollout["spec"]["template"]["spec"]["containers"] if c["name"] == "backend")
    ports = {p["name"]: p["containerPort"] for p in container["ports"]}
    canary = rollout["spec"]["strategy"]["canary"]
    services = {s["metadata"]["name"]: s for s in load_docs(root, SERVICES)}
    metrics, labels, prefix = app_metrics(root)

    sm = load_yaml(root, SERVICEMONITOR)
    require((sm["apiVersion"], sm["kind"]) == ("monitoring.coreos.com/v1", "ServiceMonitor"), "ServiceMonitor API/kind")
    require(sm["metadata"]["namespace"] == namespace, "ServiceMonitor must live in the Rollout namespace")
    require(sm["metadata"].get("labels", {}).get("release") == "prometheus", "ServiceMonitor needs release: prometheus")
    selector = sm["spec"]["selector"]["matchLabels"]
    require(selector == {"app": "backend"}, "ServiceMonitor must select Services labelled app: backend")
    selected = [n for n, s in services.items() if all(s["metadata"].get("labels", {}).get(k) == v for k, v in selector.items())]
    require(sorted(selected) == sorted([canary["stableService"], canary["canaryService"]]),
            f"ServiceMonitor must select exactly the stable and canary Services, got {selected}")
    require(sm["spec"]["namespaceSelector"] == {"matchNames": [namespace]}, "ServiceMonitor namespaceSelector")
    endpoints = sm["spec"]["endpoints"]
    require(len(endpoints) == 1, "One metrics endpoint expected")
    ep = endpoints[0]
    for name in selected:
        svc_ports = {p["name"]: p for p in services[name]["spec"]["ports"]}
        require(ep["port"] in svc_ports, f"ServiceMonitor port name {ep['port']} not on Service {name}")
        require(svc_ports[ep["port"]]["targetPort"] in (ports.get("http"), "http"), f"Service {name} must target backend port 5000")
        require(all(pod_labels.get(k) == v for k, v in services[name]["spec"]["selector"].items()), f"Service {name} selector")
    require(ep["path"] == "/metrics" and ep["interval"] == "15s", "Scrape /metrics every 15s")
    require("rollouts-pod-template-hash" in sm["spec"].get("podTargetLabels", []), "Copy revision hash for dashboards")

    at = load_yaml(root, TEMPLATE)
    require((at["apiVersion"], at["kind"]) == ("argoproj.io/v1alpha1", "AnalysisTemplate"), "AnalysisTemplate API/kind")
    require(at["metadata"] == {"name": "success-rate", "namespace": namespace, "labels": {"app": "backend"}}, "AnalysisTemplate identity")
    args = {a["name"]: a for a in at["spec"]["args"]}
    require(list(args) == ["service-name"] and set(args["service-name"]) == {"name"},
            "Only arg service-name, supplied by the Rollout (no default)")
    require(len(at["spec"]["metrics"]) == 1, "One success-rate metric")
    metric = at["spec"]["metrics"][0]
    require(metric["name"] == "success-rate" and metric["successCondition"] == "result[0] >= 0.95", "Success condition >= 0.95")
    require("count" not in metric, "Background analysis metric must not set count")
    require(metric["interval"] == "1m" and int(metric["failureLimit"]) >= 1, "interval/failureLimit")
    prom = metric["provider"]["prometheus"]
    require(prom["address"] == PROMETHEUS, f"Prometheus address must be {PROMETHEUS}")
    query = prom["query"]
    require(query.count("{{args.service-name}}") == query.count("{namespace="), "Every selector must be scoped to service-name")
    require(re.search(r"or on\(\) vector\(1\)\s*$", query), "No traffic must yield 1 (or on() vector(1))")
    require(">= 0" in query, "NaN (traffic stopped) must be filtered before the vector(1) fallback")
    require("or on() vector(0)" in query, "All-5xx canary must give 0, not fall back to 1")
    require('status!~"5.."' in query, "Success = non-5xx")
    used = set(re.findall(r"\{\{args\.([a-z0-9-]+)\}\}", json.dumps(metric)))
    require(used == set(args), f"Args used {sorted(used)} must equal args declared {sorted(args)}")
    check_expr(resolve(query, {"service-name": canary["canaryService"]}), f"{TEMPLATE}", metrics, labels, prefix)

    dash = json.loads((root / DASHBOARD).read_text(encoding="utf8"))
    require(dash.get("uid") and len(dash["uid"]) <= 40, "Dashboard uid")
    ids = [p["id"] for p in dash["panels"]]
    require(len(ids) == len(set(ids)), "Dashboard panel ids must be unique")
    exprs = " ".join(t["expr"] for p in dash["panels"] for t in p["targets"])
    for needed in ("http_requests_total", 'status!~"5.."', "http_request_duration_seconds_bucket", "histogram_quantile(0.95"):
        require(needed in exprs, f"Dashboard must show request rate, success rate and P95 ({needed})")
    for panel in dash["panels"]:
        require(panel["datasource"] == {"type": "prometheus", "uid": "${datasource}"}, f"panel {panel['id']}: use the datasource variable")
        for target in panel["targets"]:
            expr = target["expr"].replace("$namespace", namespace).replace("$service", "backend-stable|backend-canary")
            check_expr(expr, f"{DASHBOARD}:panel {panel['id']}", metrics, labels, prefix)

    k6 = (root / K6).read_text(encoding="utf8")
    for needed in ("constant-arrival-rate", "MAX_RATE = 50;", "/api/posts", "__ENV.BASE_URL", "timeout: '5s'"):
        require(needed in k6, f"{K6}: expected {needed}")

    require("analysis" in canary, "Rollout must reference success-rate background analysis")
    require(canary["analysis"]["templates"] == [{"templateName": "success-rate"}], "Rollout must reference success-rate")
    passed = {a["name"]: a for a in canary["analysis"].get("args", [])}
    require(passed.get("service-name", {}).get("value") == canary["canaryService"],
            "Rollout must pass service-name: backend-canary")
    require(canary["analysis"].get("startingStep") == 1, "Background analysis must start at step 1")
    integration = "referenced by Rollout as background analysis"
    return f"ServiceMonitor, AnalysisTemplate success-rate ({integration}), dashboard ({len(ids)} panels), k6 script"


def strict_schema(node):
    if isinstance(node, dict):
        if node.get("type") == "object" and node.get("properties") and not node.get("x-kubernetes-preserve-unknown-fields"):
            node.setdefault("additionalProperties", False)
        if node.get("x-kubernetes-int-or-string"):
            node.pop("type", None)
            node["anyOf"] = [{"type": "integer"}, {"type": "string"}]
        for value in list(node.values()):
            strict_schema(value)
    elif isinstance(node, list):
        for value in node:
            strict_schema(value)
    return node


def check_schemas(root, cache):
    import jsonschema
    cache.mkdir(parents=True, exist_ok=True)
    for kind, relative in (("AnalysisTemplate", TEMPLATE), ("ServiceMonitor", SERVICEMONITOR)):
        url, digest, version = CRDS[kind]
        path = cache / Path(url).name
        if not path.exists():
            with urllib.request.urlopen(url, timeout=30) as response:
                path.write_bytes(response.read())
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"{kind} CRD bytes differ from the pinned version")
        crd = yaml.safe_load(data)
        schema = next(v["schema"]["openAPIV3Schema"] for v in crd["spec"]["versions"] if v["name"] == version)
        jsonschema.Draft7Validator(strict_schema(copy.deepcopy(schema))).validate(load_yaml(root, relative))
    return "AnalysisTemplate vs Argo Rollouts v1.7.2 CRD, ServiceMonitor vs prometheus-operator v0.75.1 CRD (unknown fields rejected)"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--schemas", action="store_true", help="Also validate against pinned upstream CRD schemas")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/nt548-crds")
    args = parser.parse_args(argv)
    try:
        print("PASS:", validate(args.repo))
        if args.schemas:
            print("PASS:", check_schemas(args.repo, args.cache))
    except Exception as error:  # noqa: BLE001 - report any failure as FAIL with exit 1
        print(f"FAIL: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
