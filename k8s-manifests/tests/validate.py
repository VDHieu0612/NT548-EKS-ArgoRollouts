"""Validate application cross-references and gated CI/CD contracts offline."""
import argparse
from pathlib import Path
import re
import sys

from yaml_utils import documents

ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(root):
    root = Path(root)
    namespace = documents((root / "k8s-manifests/base/namespace.yaml").read_text(encoding="utf8"))
    require(len(namespace) == 1, "Expected one namespace document")
    ns = namespace[0]
    require((ns.get("apiVersion"), ns.get("kind"), ns.get("metadata", {}).get("name"))
            == ("v1", "Namespace", "app"), "Namespace must be v1 Namespace app")
    services = documents((root / "k8s-manifests/services/services.yaml").read_text(encoding="utf8"))
    expected = {"backend-stable": ("backend", 5000), "backend-canary": ("backend", 5000),
                "frontend-active": ("frontend", 80), "frontend-preview": ("frontend", 80)}
    names = [s["metadata"]["name"] for s in services]
    require(len(names) == 4 and set(names) == set(expected), "Expected exactly four distinct application Services")
    for svc in services:
        name = svc["metadata"]["name"]
        app, target = expected[name]
        require((svc.get("apiVersion"), svc.get("kind"), svc["metadata"].get("namespace"))
                == ("v1", "Service", "app"), f"{name}: wrong API/kind/namespace")
        spec = svc["spec"]
        require(spec.get("type") == "ClusterIP" and "clusterIP" not in spec, f"{name}: expected a normal internal ClusterIP")
        require(spec.get("selector") == {"app": app}, f"{name}: base selector must not pin revision hash")
        require(svc["metadata"].get("labels", {}).get("app") == app, f"{name}: metadata app label missing")
        require(spec.get("ports") == [{"name": "http", "port": 80, "targetPort": target}], f"{name}: unexpected ports")
        require(not spec.get("externalIPs") and not spec.get("externalName"), f"{name}: external exposure is not allowed")
    mongo = documents((root / "k8s-manifests/base/mongodb.yaml").read_text(encoding="utf8"))
    require(len(mongo) == 2, "MongoDB must have Deployment and internal Service")
    db, dbservice = mongo
    require(db["kind"] == "Deployment" and db["metadata"]["namespace"] == "app", "MongoDB identity")
    require(db["spec"]["replicas"] == 1 and db["spec"]["strategy"]["type"] == "Recreate", "MongoDB replica/storage policy")
    require(db["spec"]["template"]["spec"]["volumes"] == [{"name": "data", "emptyDir": {}}], "MongoDB must use ephemeral storage")
    require(dbservice["spec"]["type"] == "ClusterIP" and dbservice["spec"]["ports"][0]["port"] == 27017, "MongoDB must remain internal")
    require(dbservice["spec"]["selector"] == db["spec"]["selector"]["matchLabels"] == db["spec"]["template"]["metadata"]["labels"], "MongoDB selectors")
    ingresses = documents((root / "k8s-manifests/base/ingress.yaml").read_text(encoding="utf8"))
    require(len(ingresses) == 2, "Expected two base Ingresses; Rollouts owns canary Ingress")
    for ingress, name, path, target in zip(ingresses, ("frontend-ingress", "backend-ingress"), ("/", "/api"), ("frontend-active", "backend-stable")):
        require(ingress["metadata"]["name"] == name and ingress["metadata"]["namespace"] == "app", "Ingress identity")
        require(ingress["spec"]["ingressClassName"] == "nginx", "Ingress class")
        require(not ingress["metadata"].get("annotations"), "Do not add rewrite or manual canary annotations")
        route = ingress["spec"]["rules"][0]["http"]["paths"][0]
        require(route["path"] == path and route["pathType"] == "Prefix", "Ingress path must preserve API prefix")
        require(route["backend"]["service"] == {"name": target, "port": {"number": 80}}, "Ingress must target existing Service")
    for component, file in (("backend", "backend-canary.yaml"), ("frontend", "frontend-bluegreen.yaml")):
        rollout = documents((root / "k8s-manifests/rollouts" / file).read_text(encoding="utf8"))[0]
        require(rollout["apiVersion"] == "argoproj.io/v1alpha1" and rollout["kind"] == "Rollout", "Rollout API")
        require(rollout["metadata"] == {"name": component, "namespace": "app"}, "Rollout identity")
        spec = rollout["spec"]
        require(spec["selector"]["matchLabels"] == spec["template"]["metadata"]["labels"] == {"app": component}, "Rollout/Service labels")
        container = next(c for c in spec["template"]["spec"]["containers"] if c["name"] == component)
        require(container["ports"][0]["containerPort"] == (5000 if component == "backend" else 80), "Rollout container port")
        for probe in ("readinessProbe", "livenessProbe"):
            require(container[probe]["httpGet"] == {"path": "/health", "port": "http"}, "Application probes")
        if component == "backend":
            canary = spec["strategy"]["canary"]
            require(canary["stableService"] == "backend-stable" and canary["canaryService"] == "backend-canary", "Canary Services")
            require(canary["trafficRouting"] == {"nginx": {"stableIngress": "backend-ingress"}}, "Canary router")
            require(canary["steps"] == [step for weight in (10, 30, 60, 100) for step in ({"setWeight": weight}, {"pause": {}})], "Canary manual steps")
            require(canary.get("analysis") == {"templates": [{"templateName": "success-rate"}], "startingStep": 1,
                    "args": [{"name": "service-name", "value": "backend-canary"}]},
                    "Background analysis must use monitoring/analysis-templates success-rate on backend-canary")
            require(all("analysis" not in step for step in canary["steps"]), "Manual pauses stay; analysis runs in background")
            env = {e["name"]: e["value"] for e in container["env"]}
            require(env["MONGODB_URI"] == "mongodb://mongodb:27017/wanderlust", "Internal MongoDB URI")
        else:
            bg = spec["strategy"]["blueGreen"]
            require(bg["activeService"] == "frontend-active" and bg["previewService"] == "frontend-preview" and bg["autoPromotionEnabled"] is False, "Manual Blue-Green")
    for component, job_id in (("backend", "test"), ("frontend", "build")):
        workflow = documents((root / f".github/workflows/ci-{component}.yml").read_text(encoding="utf8"))[0]
        require(workflow.get("permissions") == {"contents": "read"}, "Global CI permissions must remain read-only")
        require(set(workflow["jobs"]) == {"request", job_id, "publish", "manifest", "deploy"}, "Expected separate check/publish/manifest/deploy jobs")
        triggers = workflow["on"]
        require(set(triggers) == {"push", "pull_request", "workflow_dispatch"}, "Unexpected workflow events")
        for event in (triggers["push"], triggers["pull_request"]):
            require("branches" not in event, "Every branch and PR must receive CI checks")
            require(set(event["paths"]) == {f"app/{component}/**", f".github/workflows/ci-{component}.yml", "k8s-manifests/tests/**", "k8s-manifests/scripts/**", "k8s-manifests/config/**"}, "Path filters must avoid manifest loops")
        jobs = workflow["jobs"]
        require(jobs[job_id]["defaults"]["run"]["working-directory"] == f"app/{component}", "Wrong build directory")
        require(jobs["publish"]["needs"] == ["request", job_id] and jobs["manifest"]["needs"] == "publish", "Quality gate ordering")
        require(jobs["manifest"].get("if") == "needs.publish.result == 'success' && vars.MANIFEST_PUSH_ENABLED == 'true'", "Writer must require publish success and its own gate")
        require(jobs["manifest"].get("permissions") == {"contents": "write"}, "Only manifest job needs Git write")
        require(jobs["deploy"]["concurrency"] == {"group": "nt548-dev-app", "cancel-in-progress": False}, "Serialize deployment of latest combined state")
        publish_gate = " ".join(jobs["publish"]["if"].split())
        deploy_gate = " ".join(jobs["deploy"]["if"].split())
        require(publish_gate == "github.event_name != 'pull_request' && github.ref == 'refs/heads/main' && vars.AWS_PUBLISH_ENABLED == 'true' && contains(fromJSON('[\"bootstrap\",\"release\"]'), needs.request.outputs.operation)", "Publish must be main-only, gated and exclude PRs")
        require(deploy_gate == f"!cancelled() && needs.{job_id}.result == 'success' && github.event_name != 'pull_request' && github.ref == 'refs/heads/main' && vars.CD_ENABLED == 'true' && (needs.request.outputs.operation == 'deploy-existing' || (needs.request.outputs.operation == 'release' && needs.manifest.result == 'success'))", "Deploy must be main-only, gated and exclude PRs/bootstrap/cancelled runs")
        require("FEATURE_" not in str(workflow) and "secrets.AWS_" not in str(workflow), "Legacy feature gates or AWS secrets are forbidden")
        for name, job in jobs.items():
            if name != "manifest":
                require(job.get("permissions", {"contents": "read"}) == ({"contents": "read", "id-token": "write"} if name in ("publish", "deploy") else {"contents": "read"}), "Only cloud jobs may request OIDC; only manifest may write Git")
            for step in job["steps"]:
                require("continue-on-error" not in step, "Do not bypass CI failures")
                if "uses" in step:
                    require(re.fullmatch(r"(actions/(checkout|setup-node)|aws-actions/configure-aws-credentials)@[0-9a-f]{40}", step["uses"]), "Actions must be SHA pinned")
                if name in (job_id, "request"):
                    require("secrets." not in str(step), "Untrusted PR checks must not reference secrets")
            if name in ("publish", "manifest", "deploy"):
                require(job.get("environment") == {"publish": "dev-publish", "manifest": None, "deploy": "dev-deploy"}[name], "Only the two dev Environments may be used")
                require(job.get("env", {}).get("DEPLOY_BRANCH") == "main", "Cloud config must target main")
            if name in ("publish", "deploy"):
                auth = next(s for s in job["steps"] if s.get("uses", "").startswith("aws-actions/"))
                require(auth["with"].get("role-to-assume") == "${{ vars.AWS_ROLE_ARN }}" and auth["with"].get("allowed-account-ids") == "${{ vars.AWS_ACCOUNT_ID }}", "OIDC must use the Environment role and expected account")
                require(not any(k.startswith("aws-access") or k in ("aws-secret-access-key", "aws-session-token") for k in auth["with"]), "Static/session credentials are forbidden")
        checkout = next(s for s in jobs["deploy"]["steps"] if s.get("uses", "").startswith("actions/checkout@"))
        require(checkout["with"]["ref"] == "main", "Deploy must read latest main")
        require("--branch" in jobs["manifest"]["steps"][-1]["run"], "Writer must receive the source branch explicitly")
        require("--repository-fingerprint" in jobs["manifest"]["steps"][-1]["run"], "Writer must verify the publisher Environment receipt")
        for name in ("publish", "manifest", "deploy"):
            require("AWS_ACCOUNT_ID" not in jobs[name].get("env", {}), "Environment configuration must be evaluated at step time")
            require(any(s.get("env", {}).get("AWS_ACCOUNT_ID") == "${{ vars.AWS_ACCOUNT_ID }}" for s in jobs[name]["steps"]), "Cloud command must receive Environment account at step time")
    return 11


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        count = validate(args.repo)
        print(f"PASS: {count} objects, cross-references and two gated CI/CD workflow contracts. API schemas and E2E are separate checks.")
    except Exception as error:
        print(f"FAIL: {error}", file=sys.stderr)
        raise SystemExit(1)
