"""Prepare a branch-local push trigger; never commits, pushes or changes GitHub settings."""
import argparse
import json
from pathlib import Path
import uuid
import subprocess

from branch_policy import validate_branch
ROOT = Path(__file__).resolve().parents[2]


def prepare(operation, component, branch, root=ROOT):
    validate_branch(branch)
    current = subprocess.check_output(["git", "branch", "--show-current"], cwd=root, text=True).strip()
    if current != branch:
        raise ValueError("Run the request helper on the branch that will be pushed; it never changes branch.")
    if operation not in ("checks", "bootstrap", "release", "deploy-existing"):
        raise ValueError("Unknown operation")
    path = Path(root) / "k8s-manifests/config/ci-request.json"
    values = json.loads(path.read_text(encoding="utf-8-sig"))
    for target in ("backend", "frontend"):
        values[branch][target] = operation if component in ("both", target) else "checks"
    values[branch]["nonce"] = str(uuid.uuid4())
    path.write_text(json.dumps(values, indent=2) + "\n", encoding="utf8")
    print("Prepared ci-request.json locally. Review/commit/push only after authorization.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", choices=["checks", "bootstrap", "release", "deploy-existing"], required=True)
    parser.add_argument("--component", choices=["backend", "frontend", "both"], default="both")
    parser.add_argument("--branch", required=True)
    args = parser.parse_args()
    prepare(args.operation, args.component, args.branch)
