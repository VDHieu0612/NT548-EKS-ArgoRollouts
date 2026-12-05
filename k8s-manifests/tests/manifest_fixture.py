"""Disposable deployment manifests with synthetic images; never edit the checkout."""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import FILES, ROOT, documents

MANIFEST_STATES = ("pre-bootstrap", "post-bootstrap", "post-release")


def cfg(state="post-bootstrap"):
    """Synthetic account and tags only, independent of deployed/released images."""
    if state not in MANIFEST_STATES:
        raise ValueError(f"Unknown fixture state: {state}")
    backend_sha, frontend_sha = ("b" * 40, "c" * 40) if state == "post-release" else ("a" * 40, "a" * 40)
    return {"AWS_ACCOUNT_ID": "123456789012", "AWS_REGION": "us-east-1", "DEPLOY_BRANCH": "main", "EKS_CLUSTER_NAME": "fixture",
            "BACKEND_IMAGE": f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/backend:{backend_sha}",
            "FRONTEND_IMAGE": f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/frontend:{frontend_sha}"}


@contextmanager
def manifest_tree(values, *, state, source=ROOT):
    """Copy the six app manifests, setting images by container identity, not old text.

    Preserve the real manifest structure while removing deployment account/tag
    dependencies. Build bootstrap tokens, V1 images or new release images,
    regardless of which state the source checkout currently contains.
    """
    if state not in MANIFEST_STATES:
        raise ValueError(f"Unknown fixture state: {state}")
    with tempfile.TemporaryDirectory(prefix="nt548-manifests-") as temp:
        root = Path(temp)
        for relative in FILES:
            content = (Path(source) / "k8s-manifests" / relative).read_bytes()
            if relative.startswith("rollouts/"):
                docs = documents(content.decode("utf8"))
                for doc in docs:
                    component = doc["metadata"]["name"]
                    container = next(c for c in doc["spec"]["template"]["spec"]["containers"]
                                     if c["name"] == component)
                    container["image"] = (f"__{component.upper()}_IMAGE__" if state == "pre-bootstrap"
                                          else values[f"{component.upper()}_IMAGE"])
                    if component == "backend":
                        for entry in container["env"]:
                            if entry["name"] == "APP_VERSION":
                                entry["value"] = "__BACKEND_SHA__"
                content = yaml.safe_dump_all(docs, sort_keys=False).encode("utf8")
            target = root / "k8s-manifests" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        yield root
