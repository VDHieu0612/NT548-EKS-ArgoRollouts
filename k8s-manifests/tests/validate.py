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
            require(event["branches"] == ["main", "feat/eks-argo-rollouts-cicd"], "CI must target only the two authorized source branches")
            require(set(event["paths"]) == {f"app/{component}/**", f".github/workflows/ci-{component}.yml", "k8s-manifests/tests/**", "k8s-manifests/scripts/**", "k8s-manifests/config/**"}, "Path filters must avoid manifest loops")
        jobs = workflow["jobs"]
        require(jobs[job_id]["defaults"]["run"]["working-directory"] == f"app/{component}", "Wrong build directory")
        require(jobs["publish"]["needs"] == ["request", job_id] and jobs["manifest"]["needs"] == "publish", "Quality gate ordering")
        require(jobs["manifest"].get("permissions") == {"contents": "write"}, "Only manifest job needs Git write")
        require(jobs["deploy"]["concurrency"] == {"group": "eks-app-${{ github.ref_name }}", "cancel-in-progress": False}, "Serialize deployment of latest combined state")
        require("AWS_PUBLISH_ENABLED" in jobs["publish"]["if"] and "refs/heads/main" in jobs["publish"]["if"], "Publish must be branch-scoped and opt-in")
        require("CD_ENABLED" in jobs["deploy"]["if"] and "needs.request.outputs.operation" in jobs["deploy"]["if"] and "pull_request" in jobs["deploy"]["if"], "CD must be opt-in, no bootstrap or PR deploy")
        for name, job in jobs.items():
            if name != "manifest":
                require(job.get("permissions", {"contents": "read"}) == {"contents": "read"}, "Only manifest job may write Git")
            for step in job["steps"]:
                require("continue-on-error" not in step, "Do not bypass CI failures")
                if "uses" in step:
                    require(re.fullmatch(r"(actions/(checkout|setup-node)|aws-actions/configure-aws-credentials)@[0-9a-f]{40}", step["uses"]), "Actions must be SHA pinned")
                if name in (job_id, "request"):
                    require("secrets." not in str(step), "Untrusted PR checks must not reference secrets")
            if name in ("publish", "manifest", "deploy"):
                suffix = {"publish": "aws-publish", "manifest": "manifest-write", "deploy": "eks-app"}[name]
                require(job.get("environment") == "${{ github.ref_name == 'main' && '" + suffix + "' || 'feature-" + suffix + "' }}", "Protected environments must separate branches")
                require(job.get("env", {}).get("DEPLOY_BRANCH") == "${{ github.ref_name }}", "Cloud config must identify its source branch")
            if name in ("publish", "deploy"):
                auth = next(s for s in job["steps"] if s.get("uses", "").startswith("aws-actions/"))
                require(auth["with"].get("aws-session-token") == "${{ secrets.AWS_SESSION_TOKEN }}", "Temporary credentials require session token")
        require("refs/heads/feat/eks-argo-rollouts-cicd" in jobs["publish"]["if"] and "FEATURE_AWS_PUBLISH_ENABLED" in jobs["publish"]["if"], "Feature publish flag/ref required")
        require("FEATURE_CD_ENABLED" in jobs["deploy"]["if"], "Feature CD flag required")
        checkout = next(s for s in jobs["deploy"]["steps"] if s.get("uses", "").startswith("actions/checkout@"))
        require(checkout["with"]["ref"] == "${{ github.ref_name }}", "Deploy must never checkout hardcoded main")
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
