"""Resolve dispatch/push mode without relying on workflow_dispatch on the default branch."""
import argparse
import json
import os
from pathlib import Path

from branch_policy import validate_branch
ROOT = Path(__file__).resolve().parents[2]


def operation(event, branch, component, values, manual=""):
    if event == "pull_request" or branch != "main":
        return "checks"
    if event not in ("push", "workflow_dispatch"):
        return "checks"
    validate_branch(branch)
    requested = manual if event == "workflow_dispatch" else values[branch][component]
    if requested not in ("checks", "bootstrap", "release", "deploy-existing"):
        raise ValueError("Invalid branch-local pipeline operation")
    return requested


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=["backend", "frontend"], required=True)
    args = parser.parse_args()
    values = json.loads((ROOT / "k8s-manifests/config/ci-request.json").read_text(encoding="utf-8-sig"))
    selected = operation(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF_NAME"], args.component,
                         values, os.environ.get("MANUAL_OPERATION", ""))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as stream:
        stream.write(f"operation={selected}\n")
    print(f"Selected operation: {selected}; no credentials or cloud calls used.")
