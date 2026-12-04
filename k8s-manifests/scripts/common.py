"""Shared local configuration. Importing this module never calls AWS or Kubernetes."""
import json
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
from branch_policy import profile, validate_branch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "k8s-manifests/tests"))
from yaml_utils import documents  # noqa: E402

FILES = ["base/namespace.yaml", "base/mongodb.yaml", "services/services.yaml", "base/ingress.yaml",
         "rollouts/backend-canary.yaml", "rollouts/frontend-bluegreen.yaml"]
SHA = re.compile(r"[0-9a-f]{40}\Z")


def run(args, *, cwd=None, data=None, env=None):
    result = subprocess.run([str(x) for x in args], cwd=cwd, input=data, text=True,
                            capture_output=True, env=env, timeout=600)
    if result.returncode:
        # AWS/kubectl stderr can include sensitive configuration. Avoid echoing it.
        raise ValueError(f"{Path(str(args[0])).name} {args[1] if len(args) > 1 else ''} failed (exit {result.returncode}); check permissions, configuration and service availability.")
    return result.stdout.strip()


def config(file=None):
    values = json.loads(Path(file).read_text(encoding="utf-8-sig")) if file else {}
    return {**values, **{key: os.environ[key] for key in values.keys() | {
        "AWS_ACCOUNT_ID", "AWS_REGION", "EKS_CLUSTER_NAME", "ECR_BACKEND_URI", "ECR_FRONTEND_URI",
        "BACKEND_IMAGE", "FRONTEND_IMAGE", "MONGODB_URI", "IMAGE_PLATFORM", "VITE_API_PATH"
        , "DEPLOY_BRANCH", "ECR_PREFIX"
    } if key in os.environ}}


def registry(cfg):
    account = cfg.get("AWS_ACCOUNT_ID", "")
    if not re.fullmatch(r"[0-9]{12}", account):
        raise ValueError("AWS_ACCOUNT_ID must be supplied as 12 digits (not credentials).")
    if cfg.get("AWS_REGION", "us-east-1") != "us-east-1":
        raise ValueError("This Terraform environment uses us-east-1.")
    return f"{account}.dkr.ecr.us-east-1.amazonaws.com"


def deployment_branch(cfg):
    branch = validate_branch(cfg.get("DEPLOY_BRANCH") or "")
    event = os.environ.get("GITHUB_EVENT_NAME")
    if event and event not in ("push", "workflow_dispatch"):
        raise ValueError("Only main push or workflow_dispatch may perform cloud operations.")
    ref = os.environ.get("GITHUB_REF")
    if ref and ref != f"refs/heads/{branch}":
        raise ValueError("Workflow ref does not match the selected deployment branch.")
    return branch


def ecr_prefix(cfg):
    expected = profile(cfg.get("DEPLOY_BRANCH") or "")["ecr_prefix"]
    if cfg.get("ECR_PREFIX") and cfg["ECR_PREFIX"] != expected:
        raise ValueError("ECR prefix must match the shared nt548 repositories.")
    return expected


def repository(cfg, component):
    expected = f"{registry(cfg)}/{ecr_prefix(cfg)}/{component}"
    actual = cfg.get(f"ECR_{component.upper()}_URI") or expected
    if actual != expected:
        raise ValueError("ECR URI does not match the configured account and Terraform repository.")
    return actual


def image_sha(cfg, component, image):
    prefix = repository(cfg, component) + ":"
    if not image.startswith(prefix) or not SHA.fullmatch(image[len(prefix):]):
        raise ValueError(f"{component}: expected configured ECR URI with a full Git SHA tag.")
    return image[len(prefix):]


def repository_fingerprint(cfg, component):
    return hashlib.sha256(repository(cfg, component).encode("utf8")).hexdigest()


def verify_repository_fingerprint(cfg, component, published):
    if repository_fingerprint(cfg, component) != published:
        raise ValueError("Publisher and writer account/ECR configuration do not match.")


def aws_identity(cfg):
    registry(cfg)
    identity = json.loads(run(["aws", "sts", "get-caller-identity", "--output", "json"]))
    if identity["Account"] != cfg["AWS_ACCOUNT_ID"]:
        raise ValueError("AWS identity does not match AWS_ACCOUNT_ID.")


def output(key, value):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or "\n" in str(value) or "\r" in str(value):
        raise ValueError("Invalid workflow output.")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as stream:
            stream.write(f"{key}={value}\n")
