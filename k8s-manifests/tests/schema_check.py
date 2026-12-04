"""Validate standard objects, dashboard/RBAC and both pinned v1.7.2 Rollouts."""
import argparse
import copy
import hashlib
from pathlib import Path
import subprocess
import tempfile
import urllib.request

import jsonschema
from yaml_utils import documents
from validate import ROOT

CRD_URL = "https://raw.githubusercontent.com/argoproj/argo-rollouts/v1.7.2/manifests/crds/rollout-crd.yaml"
CRD_SHA256 = "11dadf348af80aa67b0a139f440427974c02a6ec76d473841ebdc21af66d6cee"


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


def rollout_schema(crd_bytes):
    if hashlib.sha256(crd_bytes).hexdigest() != CRD_SHA256:
        raise ValueError("CRD bytes differ from the verified Argo Rollouts v1.7.2 schema")
    crd = documents(crd_bytes.decode())[0]
    if crd["metadata"]["name"] != "rollouts.argoproj.io":
        raise ValueError("Unexpected CRD")
    schema = next(v["schema"]["openAPIV3Schema"] for v in crd["spec"]["versions"] if v["name"] == "v1alpha1")
    return strict_schema(copy.deepcopy(schema))


def check(root, kubeconform, crd_bytes):
    root = Path(root)
    base = root / "k8s-manifests"
    standard = [base / x for x in ("base/namespace.yaml", "base/mongodb.yaml", "services/services.yaml", "base/ingress.yaml")]
    standard += [base / "access/eks-deployer-rbac.yaml", root / "iam-personal/monitoring-rbac.yaml"]
    # The dashboard JSON itself is not a Kubernetes object; validate its rendered ConfigMap.
    import sys
    sys.path.insert(0, str(root / "k8s-manifests/scripts"))
    from monitoring_runtime import monitoring_documents
    import yaml
    with tempfile.TemporaryDirectory(prefix="nt548-monitoring-schema-") as temp:
        dashboard = Path(temp) / "dashboard.yaml"
        dashboard.write_text(yaml.safe_dump(monitoring_documents(root)[2]), encoding="utf8")
        subprocess.run([str(kubeconform), "-strict", "-summary", "-kubernetes-version", "1.34.0", str(dashboard)], check=True)
    subprocess.run([str(kubeconform), "-strict", "-summary", "-kubernetes-version", "1.34.0", *map(str, standard)], check=True)
    schema = rollout_schema(crd_bytes)
    validator = jsonschema.Draft7Validator(schema)
    for name in ("backend-canary.yaml", "frontend-bluegreen.yaml"):
        doc = documents((base / "rollouts" / name).read_text(encoding="utf8"))[0]
        validator.validate(doc)
        if doc["apiVersion"] != "argoproj.io/v1alpha1" or doc["kind"] != "Rollout":
            raise ValueError("Rollout identity mismatch")
    print("PASS: both Rollouts validate against Argo Rollouts v1.7.2 CRD with unknown fields rejected.")
    print("CRD source SHA256:", hashlib.sha256(crd_bytes).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--kubeconform", required=True)
    parser.add_argument("--crd", type=Path, help="Use an already downloaded v1.7.2 CRD for offline validation")
    args = parser.parse_args()
    data = args.crd.read_bytes() if args.crd else urllib.request.urlopen(CRD_URL, timeout=60).read()
    check(args.repo, args.kubeconform, data)
