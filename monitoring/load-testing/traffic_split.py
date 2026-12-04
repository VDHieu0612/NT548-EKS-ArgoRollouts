"""Print backend traffic share, 5xx rate and p95 latency per Argo Rollouts revision.

Reads Prometheus over its HTTP API (stdlib only, read-only queries). Use it while
k6-load-test.js runs to record the traffic split actually observed at each Canary step
(evidence E08). The ServiceMonitor scrapes each Pod once per backend Service, so series
are de-duplicated per Pod before summing by revision.

  kubectl port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 -n monitoring
  python -B monitoring/load-testing/traffic_split.py --prometheus http://127.0.0.1:9090 --watch 30

Exit codes: 0 data printed, 1 Prometheus unreachable/query error or no backend traffic, 2 bad arguments.
"""
import argparse
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HASH = "rollouts_pod_template_hash"


def queries(namespace, window):
    base = f'namespace="{namespace}", route!="/health"'
    dedup = f"max by (pod, {HASH}, method, route, status"  # one series per Pod, not per Service
    total = f"sum by ({HASH}) ({dedup}) (rate(http_requests_total{{{base}}}[{window}])))"
    errors = f'sum by ({HASH}) ({dedup}) (rate(http_requests_total{{{base}, status=~"5.."}}[{window}])))'
    p95 = (f"histogram_quantile(0.95, sum by ({HASH}, le) ({dedup}, le) "
           f"(rate(http_request_duration_seconds_bucket{{{base}}}[{window}]))))")
    return {"rps": total, "errors": errors, "p95": p95}


def query(prometheus, expr, timeout=10):
    url = f"{prometheus}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    with urllib.request.urlopen(url, timeout=timeout) as response:
        body = json.load(response)
    if body.get("status") != "success" or body["data"]["resultType"] != "vector":
        raise ValueError(f"Unexpected Prometheus response: {body.get('error', body.get('status'))}")
    values = {}
    for sample in body["data"]["result"]:
        value = float(sample["value"][1])
        values[sample["metric"].get(HASH, "<none>")] = value
    return values


def snapshot(prometheus, namespace, window):
    q = queries(namespace, window)
    rps, errors, p95 = (query(prometheus, q[k]) for k in ("rps", "errors", "p95"))
    total = sum(v for v in rps.values() if math.isfinite(v))
    rows = []
    for revision in sorted(rps):
        rate = rps[revision]
        rows.append({
            "revision": revision,
            "rps": rate,
            "share": rate / total if total > 0 else None,
            "error_rate": errors.get(revision, 0.0) / rate if rate > 0 else None,
            "p95_seconds": p95.get(revision),
        })
    return {"window": window, "total_rps": total, "revisions": rows}


def fmt(value, kind):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return {"pct": f"{value * 100:6.2f}%", "rps": f"{value:8.3f}", "s": f"{value:7.3f}s"}[kind]


def render(snap, out=sys.stdout):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), f"window={snap['window']} total={snap['total_rps']:.3f} req/s", file=out)
    print(f"  {'revision':<14}{'req/s':>9}{'share':>9}{'5xx':>9}{'p95':>9}", file=out)
    for row in snap["revisions"]:
        print(f"  {row['revision']:<14}{fmt(row['rps'], 'rps')}{fmt(row['share'], 'pct'):>9}"
              f"{fmt(row['error_rate'], 'pct'):>9}{fmt(row['p95_seconds'], 's'):>9}", file=out)
    out.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prometheus", default="http://127.0.0.1:9090", help="Prometheus base URL (port-forward)")
    parser.add_argument("--namespace", default="app")
    parser.add_argument("--window", default="1m", help="PromQL range, e.g. 1m or 2m (default 1m)")
    parser.add_argument("--watch", type=float, help="Repeat every N seconds until Ctrl+C")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a table")
    args = parser.parse_args(argv)
    url = urllib.parse.urlsplit(args.prometheus)
    if url.scheme not in ("http", "https") or not url.netloc:
        parser.error("--prometheus must be an http(s) URL")
    if not args.window[:-1].isdigit() or args.window[-1] not in "smh":
        parser.error("--window must look like 30s, 1m or 2m")
    if not args.namespace.replace("-", "").isalnum():
        parser.error("--namespace must be a Kubernetes namespace name")
    if args.watch is not None and args.watch < 5:
        parser.error("--watch must be at least 5 seconds")
    prometheus = args.prometheus.rstrip("/")
    try:
        while True:
            try:
                snap = snapshot(prometheus, args.namespace, args.window)
            except (urllib.error.URLError, OSError, ValueError, KeyError) as error:
                print(f"FAIL: cannot query Prometheus at {prometheus}: {error}", file=sys.stderr)
                return 1
            if args.json:
                print(json.dumps(snap))
            else:
                render(snap)
            if not snap["revisions"]:
                print("No backend request series yet: check ServiceMonitor target in Prometheus and that traffic is flowing.", file=sys.stderr)
            if args.watch is None:
                return 0 if snap["revisions"] else 1
            time.sleep(args.watch)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
