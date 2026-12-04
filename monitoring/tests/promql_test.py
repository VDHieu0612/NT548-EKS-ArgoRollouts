"""Run the real AnalysisTemplate / dashboard / traffic_split queries through promtool.

  python -B monitoring/tests/promql_test.py [--image quay.io/prometheus/prometheus:v2.53.1] [--keep DIR]

No cluster/AWS access; needs Docker and the Prometheus image matching kube-prometheus-stack 61.3.2.
  1. promtool check rules: the analysis query (service-name resolved as Argo Rollouts does),
     every dashboard expression and the traffic_split.py queries must parse.
  2. promtool test rules: synthetic series shaped like the ServiceMonitor output
     (15s scrapes, label service=backend-stable|backend-canary, each Pod present under both
     Services outside a rollout) check the success-rate value Argo would compare to 0.95,
     and that traffic share is de-duplicated per Pod.
Synthetic data proves PromQL semantics only, not a real AnalysisRun on EKS (E09/E10).
Exit code 0 = PASS, 1 = FAIL, 2 = Docker/image unavailable.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "load-testing"))
sys.path.insert(0, str(HERE.parents[1] / "k8s-manifests/scripts"))
from validate_monitoring import DASHBOARD, ROOT, TEMPLATE, load_yaml, resolve  # noqa: E402
import traffic_split  # noqa: E402
from monitoring_runtime import canary_rate_query  # noqa: E402

CANARY_SVC, STABLE_SVC = "backend-canary", "backend-stable"


def series(service, values, status="200", route="/api/posts", pod="backend-c-1", rev="canaryhash"):
    labels = (f'namespace="app",service="{service}",pod="{pod}",rollouts_pod_template_hash="{rev}",'
              f'method="GET",route="{route}",status="{status}"')
    return {"series": f"http_requests_total{{{labels}}}", "values": values}


def stable(values, status="200", service=STABLE_SVC):
    return series(service, values, status, pod="backend-s-1", rev="stablehash")


def scenarios(q, share):
    passes = f"({q}) >= bool 0.95"
    one = [{"labels": "{}", "value": 1}]
    zero = [{"labels": "{}", "value": 0}]
    tests = [
        ("healthy canary -> 1.0 (Successful)", [series(CANARY_SVC, "0+15x40")], [(q, "5m", one)]),
        ("canary 50% 5xx -> 0.5 (Failed)", [series(CANARY_SVC, "0+15x40"), series(CANARY_SVC, "0+15x40", "500")],
         [(q, "5m", [{"labels": "{}", "value": 0.5}]), (passes, "5m", zero)]),
        ("canary 4% 5xx -> 0.96 (Successful)", [series(CANARY_SVC, "0+24x40"), series(CANARY_SVC, "0+1x40", "500")],
         [(passes, "5m", one)]),
        ("canary 10% 5xx -> 0.90 (Failed)", [series(CANARY_SVC, "0+9x40"), series(CANARY_SVC, "0+1x40", "500")],
         [(passes, "5m", zero)]),
        ("canary only 5xx (no non-5xx series) -> 0, must NOT fall back to 1",
         [series(CANARY_SVC, "0+15x40", "500")], [(q, "5m", zero)]),
        ("only stable fails, canary healthy -> 1.0",
         [stable("0+75x40", "500"), stable("0+75x40"), series(CANARY_SVC, "0+15x40")], [(q, "5m", one)]),
        ("4xx is not an error -> 1.0", [series(CANARY_SVC, "0+15x40"), series(CANARY_SVC, "0+15x40", "404")], [(q, "5m", one)]),
        ("no canary traffic yet -> 1 via or vector(1) (no false rollback)", [stable("0+15x40")], [(q, "5m", one)]),
        ("all metrics absent (including missing ServiceMonitor) -> fallback 1, not health evidence", [], [(q, "5m", one)]),
        ("target DOWN with no request metrics -> fallback 1, CI must reject missing scrape evidence",
         [{"series": 'up{namespace="app",service="backend-canary"}', "values": "0+0x40"}], [(q, "5m", one)]),
        ("target UP but no application traffic metrics -> fallback 1, CI must require real request series",
         [{"series": 'up{namespace="app",service="backend-canary"}', "values": "1+0x40"}], [(q, "5m", one)]),
        ("request counter exists but no traffic -> fallback 1, not measured canary success",
         [series(CANARY_SVC, "100+0x40")], [(q, "5m", one)]),
        ("CI evidence must not count old stable revision traffic under the canary Service",
         [stable("0+135x40", service=CANARY_SVC), series(CANARY_SVC, "100+0x40")],
         [(canary_rate_query("canaryhash"), "5m", zero)]),
        ("only /health probes on canary -> 1", [series(CANARY_SVC, "0+60x40", route="/health")], [(q, "5m", one)]),
        ("canary traffic stopped (0/0 = NaN) -> 1, not NaN", [series(CANARY_SVC, "0+15x20 300+0x20")], [(q, "9m", one)]),
        ("traffic share de-duplicated: stable Pod scraped via both Services, canary 10%",
         [stable("0+135x40"), stable("0+135x40", service=CANARY_SVC), series(CANARY_SVC, "0+15x40")],
         [(f"round({share}, 0.001)", "5m", [{"labels": '{rollouts_pod_template_hash="canaryhash"}', "value": 0.1},
                                             {"labels": '{rollouts_pod_template_hash="stablehash"}', "value": 0.9}])]),
        ("traffic_split.py rps de-duplicated per Pod",
         [stable("0+135x40"), stable("0+135x40", service=CANARY_SVC), series(CANARY_SVC, "0+15x40")],
         [(traffic_split.queries("app", "1m")["rps"], "5m",
           [{"labels": '{rollouts_pod_template_hash="canaryhash"}', "value": 1},
            {"labels": '{rollouts_pod_template_hash="stablehash"}', "value": 9}])]),
    ]
    return [{"name": name, "interval": "15s", "input_series": s,
             "promql_expr_test": [{"expr": e, "eval_time": t, "exp_samples": x} for e, t, x in checks]}
            for name, s, checks in tests]


def build(root, workdir):
    at = load_yaml(root, TEMPLATE)
    q = resolve(at["spec"]["metrics"][0]["provider"]["prometheus"]["query"], {"service-name": CANARY_SVC}).strip()
    dash = json.loads((root / DASHBOARD).read_text(encoding="utf8"))
    rules = [{"record": "nt548:analysis_success_rate", "expr": q}]
    share = None
    for panel in dash["panels"]:
        for target in panel["targets"]:
            expr = target["expr"].replace("$namespace", "app").replace("$service", "backend-stable|backend-canary")
            rules.append({"record": f"nt548:dashboard_panel_{panel['id']}", "expr": expr})
            if panel["title"].startswith("Traffic share"):
                share = expr
    for name, expr in traffic_split.queries("app", "1m").items():
        rules.append({"record": f"nt548:traffic_split_{name}", "expr": expr})
    rules.append({"record": "nt548:ci_canary_rps", "expr": canary_rate_query("canaryhash")})
    (workdir / "syntax-rules.yaml").write_text(yaml.safe_dump({"groups": [{"name": "nt548", "rules": rules}]}, sort_keys=False), encoding="utf8")
    (workdir / "empty-rules.yaml").write_text(yaml.safe_dump({"groups": []}), encoding="utf8")
    tests = scenarios(q, share)
    (workdir / "analysis-tests.yaml").write_text(
        yaml.safe_dump({"rule_files": ["empty-rules.yaml"], "evaluation_interval": "15s", "tests": tests}, sort_keys=False, width=10000),
        encoding="utf8")
    return len(rules), len(tests)


def promtool(image, workdir, *args):
    command = ["docker", "run", "--rm", "--network", "none"]
    if os.name == "posix":
        # TemporaryDirectory is private (0700). Match its owner instead of widening
        # permissions or elevating the image's default nobody user to root.
        command += ["--user", f"{os.getuid()}:{os.getgid()}"]
    # Windows Docker Desktop handles shared paths without POSIX host UID/GID APIs.
    command += ["-v", f"{workdir.resolve().as_posix()}:/work:ro", "-w", "/work",
               "--entrypoint", "promtool", image, *args]
    result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    print((result.stdout + result.stderr).strip())
    return result.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--image", default="quay.io/prometheus/prometheus:v2.53.1")
    parser.add_argument("--keep", type=Path, help="Write generated files here instead of a temporary directory")
    args = parser.parse_args(argv)
    try:
        subprocess.run(["docker", "image", "inspect", args.image], capture_output=True, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        print(f"BLOCKED: Docker or image {args.image} unavailable (docker pull {args.image}).", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="nt548-promql-") as temp:
        workdir = args.keep or Path(temp)
        workdir.mkdir(parents=True, exist_ok=True)
        rules, tests = build(args.repo, workdir)
        if promtool(args.image, workdir, "check", "rules", "syntax-rules.yaml"):
            print(f"FAIL: PromQL syntax ({rules} expressions)", file=sys.stderr)
            return 1
        if promtool(args.image, workdir, "test", "rules", "analysis-tests.yaml"):
            print(f"FAIL: scenarios ({tests})", file=sys.stderr)
            return 1
    print(f"PASS: {rules} expressions parse; {tests} synthetic scenarios behave as documented.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
