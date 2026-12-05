"""Explicit AWS operations for approved Actions jobs. Never run automatically on import."""
import argparse
import base64
from contextlib import contextmanager
import io
import json
import os
import re
import socket
import ssl
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from urllib.parse import urlsplit

from common import ROOT, SHA, FILES, aws_identity, config, documents, image_sha, output, registry, repository, run, deployment_branch, ecr_prefix, repository_fingerprint
from branch_policy import profile, validate_cluster
from git_writer import latest_tree
from render import render
from monitoring_runtime import monitoring_preflight, monitoring_evidence


def endpoint_probe(state):
    """Read-only DNS/TCP/TLS check before kubectl; never edits endpoint CIDRs."""
    endpoint = urlsplit(state.get("endpoint", ""))
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.port not in (None, 443):
        raise ValueError("EKS DescribeCluster did not return an expected HTTPS API endpoint.")
    try:
        ca = base64.b64decode(state["certificateAuthority"]["data"], validate=True).decode("ascii")
        context = ssl.create_default_context(cadata=ca)
    except (KeyError, ValueError, ssl.SSLError, UnicodeError):
        raise ValueError("Cannot load the EKS API certificate authority; check the selected cluster configuration.") from None
    try:
        addresses = list(dict.fromkeys(item[4][0] for item in socket.getaddrinfo(endpoint.hostname, 443, type=socket.SOCK_STREAM)))
    except OSError:
        raise ValueError("EKS API DNS lookup failed. Check runner DNS/VPN and the public endpoint configuration; no CIDR was changed.") from None
    if not addresses:
        raise ValueError("EKS API DNS returned no addresses; check runner DNS and endpoint configuration.")
    tls_failed = False
    for address in addresses[:4]:
        connected = False
        try:
            with socket.create_connection((address, 443), timeout=8) as transport:
                connected = True
                with context.wrap_socket(transport, server_hostname=endpoint.hostname):
                    print("EKS API network probe passed: DNS, TCP 443 and verified cluster TLS.")
                    return
        except ssl.SSLError:
            tls_failed = True
        except OSError:
            tls_failed = tls_failed or connected
            continue
    if tls_failed:
        raise ValueError("EKS API TLS handshake/verification failed after TCP connection. Check the cluster CA, endpoint and any intercepting proxy; do not disable TLS verification.")
    raise ValueError("EKS API TCP 443 is unreachable from this runner. Check publicAccessCidrs against runner egress, public endpoint access, outbound firewall/VPN and routing. OIDC/IAM success does not establish network reachability; no CIDR was changed.")


def publish(component, sha, cfg):
    deployment_branch(cfg)
    if not SHA.fullmatch(sha):
        raise ValueError("Full source SHA required.")
    aws_identity(cfg)
    if cfg.get("IMAGE_PLATFORM", "linux/amd64") != "linux/amd64":
        raise ValueError("Current Terraform c7i-flex nodes require linux/amd64; review platform before changing it.")
    repo = f"{ecr_prefix(cfg)}/{component}"
    uri = repository(cfg, component)
    image = f"{uri}:{sha}"
    run(["aws", "ecr", "describe-repositories", "--repository-names", repo, "--region", "us-east-1"])
    existing = subprocess.run(["aws", "ecr", "describe-images", "--repository-name", repo, "--image-ids", f"imageTag={sha}",
                               "--region", "us-east-1", "--output", "json"], capture_output=True, text=True, timeout=60)
    if existing.returncode == 0:
        raise ValueError("SHA tag already exists; refusing overwrite. Use deploy-existing for a published V1 or build a new source commit.")
    if "ImageNotFoundException" not in existing.stderr:
        raise ValueError("Cannot establish that the ECR tag is absent. Check ECR read permissions/credentials.")
    # Build from committed source only: backend COPY . . must never pick up env,
    # node_modules or a local MongoDB directory from the test job.
    archive = subprocess.run(["git", "archive", sha, f"app/{component}"], cwd=ROOT, capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory(prefix="nt548-build-") as temp:
        context = Path(temp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for entry in tar.getmembers():
                path = Path(entry.name)
                if not entry.isfile():
                    if entry.isdir():
                        continue
                    raise ValueError("Build source may not contain symlinks or special files.")
                relative = path.relative_to(Path("app") / component)
                if any(p.startswith(".env") or p in ("node_modules", "coverage") for p in relative.parts) or relative.parts[:2] in (("data", "db"), ("data", "configdb")):
                    continue
                target = context / relative
                if not target.resolve().is_relative_to(context.resolve()):
                    raise ValueError("Unsafe build archive path")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(entry).read())
        args = ["docker", "build", "--platform=linux/amd64", "--label", f"org.opencontainers.image.revision={sha}", "--tag", image,
                "--file", str(context / "Dockerfile")]
        if component == "frontend":
            base = cfg.get("VITE_API_PATH", "")
            if base and not base.startswith(("http://", "https://")):
                raise ValueError("VITE_API_PATH must be empty or an absolute http(s) API origin, without /api suffix.")
            if base.rstrip("/").endswith("/api"):
                raise ValueError("Frontend source already appends /api.")
            args.extend(["--build-arg", f"VITE_API_PATH={base}"])
        # Docker output is live; it contains no AWS credential arguments.
        subprocess.run([*args, str(context)], check=True, timeout=1200)
    password = run(["aws", "ecr", "get-login-password", "--region", "us-east-1"])
    run(["docker", "login", "--username", "AWS", "--password-stdin", registry(cfg)], data=password + "\n")
    subprocess.run(["docker", "push", image], check=True, timeout=1200)
    run(["aws", "ecr", "describe-images", "--repository-name", repo, "--image-ids", f"imageTag={sha}", "--region", "us-east-1"])
    # Do not propagate a masked account ID through cross-job outputs: GitHub can
    # suppress an image URI containing it. The writer reconstructs URI from vars.
    output("source_sha", sha)
    output("repository_fingerprint", repository_fingerprint(cfg, component))
    print("Published source SHA image; manifest update is a separate job.")


@contextmanager
def cluster(cfg):
    branch = deployment_branch(cfg)
    name = cfg.get("EKS_CLUSTER_NAME", "")
    if not name or not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Set EKS_CLUSTER_NAME to the actual Terraform output.")
    expected_cluster = profile(branch)["cluster"]
    validate_cluster(branch, name)
    aws_identity(cfg)
    state = json.loads(run(["aws", "eks", "describe-cluster", "--name", name, "--region", "us-east-1", "--output", "json"]))["cluster"]
    if expected_cluster and (state.get("tags", {}).get("DeploymentBranch") != branch or state.get("tags", {}).get("Environment") != "dev" or state.get("tags", {}).get("IsolationScope") != "nt548-dev"):
        raise ValueError("Cluster ownership tags do not match the shared dev environment.")
    if state["status"] != "ACTIVE" or state["version"] != "1.34":
        raise ValueError("EKS must be ACTIVE on the configured Kubernetes 1.34 baseline.")
    if not state["resourcesVpcConfig"].get("endpointPublicAccess"):
        raise ValueError("GitHub-hosted runner cannot reach a private-only endpoint; arrange an approved runner/network. Do not open the endpoint automatically.")
    endpoint_probe(state)
    with tempfile.TemporaryDirectory(prefix="nt548-kube-") as temp:
        kubeconfig = str(Path(temp) / "config")
        run(["aws", "eks", "update-kubeconfig", "--name", name, "--region", "us-east-1", "--kubeconfig", kubeconfig, "--alias", "nt548-actions"])
        def kube(*args, data=None):
            return run(["kubectl", "--kubeconfig", kubeconfig, "--context", "nt548-actions", "--request-timeout=30s", *args], data=data)
        yield kube


def require_kubernetes_permission(kube, verb, resource, *, subresource=None, resource_name=None, namespace="app"):
    """Check TYPE[/NAME] with a distinct --subresource; only an explicit yes allows."""
    if not resource or "/" in resource or any(value is not None and (not value or "/" in value)
                                            for value in (subresource, resource_name)):
        raise ValueError("Pass resource, subresource and resource_name as separate nonempty fields.")
    target = resource if resource_name is None else f"{resource}/{resource_name}"
    args = ["auth", "can-i", verb, target]
    if subresource is not None:
        args.append(f"--subresource={subresource}")
    if namespace is not None:
        args += ["-n", namespace]
    try:
        allowed = kube(*args).strip() == "yes"
    except ValueError:
        allowed = False
    if not allowed:
        permission = resource + (f"/{subresource}" if subresource is not None else "")
        if resource_name is not None:
            permission += f" named {resource_name}"
        scope = f"in {namespace}" if namespace is not None else "at cluster scope"
        raise ValueError(f"Missing Kubernetes authorization: {verb} {permission} {scope}.")


def preflight(kube, root=ROOT):
    # Namespace/controller installation remains owned by infrastructure admins.
    kube("get", "namespace", "app")
    crd = json.loads(kube("get", "crd", "rollouts.argoproj.io", "-o", "json"))
    if not any(v["name"] == "v1alpha1" and v.get("served") for v in crd["spec"]["versions"]):
        raise ValueError("Expected Rollout v1alpha1 CRD is not served.")
    ingress = json.loads(kube("get", "ingressclass", "nginx", "-o", "json"))
    if ingress["spec"]["controller"] != "k8s.io/ingress-nginx":
        raise ValueError("nginx IngressClass is not the expected community ingress-nginx controller.")
    nodes = json.loads(kube("get", "nodes", "-o", "json"))["items"]
    ready = [n for n in nodes if n["metadata"]["labels"].get("kubernetes.io/arch") == "amd64"
             and any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"].get("conditions", []))]
    if not ready:
        raise ValueError("No Ready AMD64 node for current Docker platform.")
    for namespace in ("argo-rollouts", "ingress-nginx"):
        deployments = json.loads(kube("get", "deployments", "-n", namespace, "-o", "json"))["items"]
        if not deployments or not all(d.get("status", {}).get("availableReplicas", 0) > 0 for d in deployments):
            raise ValueError(f"No available controller Deployment in {namespace}; ask infrastructure owner, do not reinstall.")
        if namespace == "ingress-nginx":
            images = [c["image"] for d in deployments for c in d["spec"]["template"]["spec"]["containers"]]
            if not any(re.search(r"/controller:v1\.(14|15)\.[0-9]+(?:@|$)", image) for image in images):
                raise ValueError("Ingress controller is outside the verified 1.14/1.15 compatibility baseline for Kubernetes 1.34. Ask Hiếu to review TERRAFORM_PROPOSAL.md; no controller was installed or changed.")
    services = json.loads(kube("get", "services", "-n", "ingress-nginx", "-o", "json"))["items"]
    if not any(s["spec"].get("type") == "LoadBalancer" and s.get("status", {}).get("loadBalancer", {}).get("ingress") for s in services):
        raise ValueError("Terraform-managed ingress-nginx LoadBalancer has no address yet; check infrastructure events/IAM/network.")
    permissions = [(verb, resource) for resource in ("deployments.apps", "services", "ingresses.networking.k8s.io", "rollouts.argoproj.io")
                   for verb in ("get", "create", "patch")]
    permissions += [("list", "pods"), ("get", "pods")]
    for verb, resource in permissions:
        require_kubernetes_permission(kube, verb, resource)
    require_kubernetes_permission(kube, "create", "pods", subresource="exec")
    monitoring_preflight(kube, root)
    print("Preflight passed: AWS account, endpoint/API, authorization, node architecture, controllers and Monitoring prerequisites.")


def current_rollout(kube, component):
    text = kube("get", "rollout", component, "-n", "app", "--ignore-not-found", "-o", "json")
    return json.loads(text) if text else None


def guard_pending(live, desired):
    if not live:
        return
    status = live.get("status", {})
    old = live["spec"]["template"]["spec"]["containers"]
    new = desired["spec"]["template"]["spec"]["containers"]
    if (status.get("pauseConditions") or live["spec"].get("paused") or status.get("abort")) and old != new:
        raise ValueError("Existing rollout is paused/aborted. Finish or explicitly revert it before applying a different revision.")


def seed_demo(kube, root):
    posts = json.loads((root / "app/backend/data/sample_posts.json").read_text(encoding="utf8"))
    # mongosh EJSON understands Extended JSON ObjectIds and Dates from the fixture.
    script = "const posts = EJSON.parse(" + json.dumps(json.dumps(posts)) + ");\n"
    script += "const demo = db.getSiblingDB('wanderlust'); if (demo.posts.countDocuments({}) === 0) { demo.posts.insertMany(posts); print('Demo posts seeded'); } else { print('Demo posts already present; left unchanged'); }\n"
    kube("exec", "-i", "deployment/mongodb", "-n", "app", "--", "mongosh", "--quiet", data=script)


def wait_revision(kube, component, timeout=480):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        live = current_rollout(kube, component)
        if live:
            status = live.get("status", {})
            if status.get("phase") == "Degraded" or status.get("abort"):
                raise ValueError(f"{component} is degraded/aborted; no automatic undo or promotion was attempted.")
            observed = str(status.get("observedGeneration")) == str(live["metadata"]["generation"])
            revision = status.get("currentPodHash")
            if observed and revision and (status.get("pauseConditions") or status.get("phase") == "Healthy"):
                pods = json.loads(kube("get", "pods", "-n", "app", "-l", f"app={component},rollouts-pod-template-hash={revision}", "-o", "json"))["items"]
                if pods and all(any(c["type"] == "Ready" and c["status"] == "True" for c in p.get("status", {}).get("conditions", [])) for p in pods):
                    print(f"{component}: desired revision Ready; phase={status.get('phase')}. Manual promotion remains manual.")
                    return
        time.sleep(5)
    raise ValueError(f"Timed out waiting for {component} Ready revision/intentional pause. Inspect events, probes, logs and controller status.")


def public_smoke(kube, timeout=90):
    services = json.loads(kube("get", "services", "-n", "ingress-nginx", "-o", "json"))["items"]
    service = next(s for s in services if s["spec"].get("type") == "LoadBalancer" and s.get("status", {}).get("loadBalancer", {}).get("ingress"))
    address = service["status"]["loadBalancer"]["ingress"][0]
    host = address.get("hostname") or address.get("ip")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://{host}/api/posts", timeout=10) as response:
                posts = json.loads(response.read())
            if not isinstance(posts, list) or not posts:
                raise ValueError("API did not return seeded posts")
            with urllib.request.urlopen(f"http://{host}/", timeout=10) as response:
                page = response.read().decode()
            if "<html" not in page.lower():
                raise ValueError("Frontend did not return HTML")
            print("Public smoke passed: frontend HTML and API/DB via the Ingress LoadBalancer. Traffic percentages are not inferred from these requests.")
            return
        except (OSError, ValueError):
            time.sleep(5)
    raise ValueError("Public frontend/API smoke failed; inspect Ingress, Services and DB. No automatic promotion/rollback was performed.")


def deploy(cfg):
    branch = deployment_branch(cfg)
    with latest_tree(branch=branch) as tree:
        changed_tools = run(["git", "diff", "--name-only", "HEAD", f"refs/remotes/origin/{branch}", "--", "k8s-manifests/scripts", "k8s-manifests/tests"], cwd=ROOT)
        if changed_tools:
            raise ValueError("Deployment tooling changed since checkout; rerun from the current source branch.")
        rendered = render(cfg, tree)
        target_head = run(["git", "rev-parse", "HEAD"], cwd=tree)
        with cluster(cfg) as kube, tempfile.TemporaryDirectory(prefix="nt548-rendered-") as temp:
            preflight(kube, tree)
            for component, relative in (("backend", FILES[-2]), ("frontend", FILES[-1])):
                desired = documents(rendered[relative])[0]
                image = next(c["image"] for c in desired["spec"]["template"]["spec"]["containers"] if c["name"] == component)
                sha = image_sha(cfg, component, image)
                run(["aws", "ecr", "describe-images", "--repository-name", f"{ecr_prefix(cfg)}/{component}", "--image-ids", f"imageTag={sha}", "--region", "us-east-1"])
                guard_pending(current_rollout(kube, component), desired)
            paths = {}
            for relative, text in rendered.items():
                target = Path(temp) / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf8")
                paths[relative] = target
                if relative != "base/namespace.yaml":
                    kube("apply", "--dry-run=server", "-f", str(target), "-n", "app")
            # Reconcile latest desired state, not the image of a stale queued workflow.
            remote = run(["git", "ls-remote", "origin", f"refs/heads/{branch}"], cwd=ROOT).split()[0]
            if remote != target_head:
                raise ValueError("Source branch advanced during preflight; rerun deploy-existing against its latest desired state.")
            for relative in ("base/mongodb.yaml", "services/services.yaml", "base/ingress.yaml"):
                kube("apply", "-f", str(paths[relative]), "-n", "app")
            kube("rollout", "status", "deployment/mongodb", "-n", "app", "--timeout=180s")
            seed_demo(kube, tree)
            for relative in FILES[-2:]:
                kube("apply", "-f", str(paths[relative]), "-n", "app")
            for component in ("backend", "frontend"):
                wait_revision(kube, component)
            public_smoke(kube)
            monitoring_evidence(kube)
            print("Applied latest source-branch manifests. Canary steps and Blue-Green promotion remain manual.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["publish", "preflight", "deploy"])
    parser.add_argument("--component", choices=["backend", "frontend"])
    parser.add_argument("--source-sha")
    parser.add_argument("--config")
    args = parser.parse_args()
    try:
        cfg = config(args.config)
        if args.operation == "publish":
            publish(args.component, args.source_sha or "", cfg)
        elif args.operation == "preflight":
            with cluster(cfg) as kube:
                preflight(kube)
        else:
            deploy(cfg)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Cloud operation failed: {error}")
