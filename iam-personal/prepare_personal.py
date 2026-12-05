"""Prepare an isolated copy of current Terraform with external personal inputs.

Copies only .tf files, provider lockfiles, and the three referenced access
templates. Never reads credentials, tfvars, state, plan files, or .terraform.
Does not run Terraform, AWS, Git, or change the original source.
"""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re

SOURCE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--api-cidr", action="append", required=True)
    parser.add_argument("--provisioner-arn", required=True)
    parser.add_argument("--existing-github-oidc-provider-arn")
    parser.add_argument("--github-repository", default="VDHieu0612/NT548-EKS-ArgoRollouts")
    parser.add_argument("--github-repository-owner-id", default="181483534")
    parser.add_argument("--github-repository-id", default="1460299634")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.github_repository):
        parser.error("Use an exact OWNER/REPOSITORY without IDs or wildcards")
    for value in (args.github_repository_owner_id, args.github_repository_id):
        if not re.fullmatch(r"[1-9][0-9]*", value):
            parser.error("GitHub owner/repository IDs must be positive numeric IDs without wildcards")
    if not re.fullmatch(r"[0-9]{12}", args.account_id):
        parser.error("Account ID must contain exactly 12 digits")
    for cidr in args.api_cidr:
        ipaddress.IPv4Network(cidr)
    if not re.fullmatch(rf"arn:aws:iam::{args.account_id}:(role|user)/.+", args.provisioner_arn):
        parser.error("Provisioner must be an IAM principal in the selected account")
    if args.existing_github_oidc_provider_arn and args.existing_github_oidc_provider_arn != f"arn:aws:iam::{args.account_id}:oidc-provider/token.actions.githubusercontent.com":
        parser.error("Existing OIDC provider must be GitHub in the selected account")
    dest = args.destination.expanduser().resolve()
    if dest.is_relative_to(SOURCE.resolve()) or SOURCE.resolve().is_relative_to(dest):
        parser.error("Choose a new isolated directory outside the source repository")
    if dest.exists():
        parser.error("Destination already exists; refusing to overwrite any source/state/inputs")
    paths = [p for p in (SOURCE / "terraform").rglob("*")
             if p.is_file() and ".terraform" not in p.parts and (p.suffix == ".tf" or p.name == ".terraform.lock.hcl")]
    paths += [SOURCE / "k8s-manifests/access" / n for n in [
        "iam-publisher.example.json", "iam-deployer.example.json", "eks-deployer-rbac.yaml"]]
    manifest = {}
    for p in paths:
        relative = p.relative_to(SOURCE)
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        content = p.read_bytes()
        target.write_bytes(content)
        manifest[relative.as_posix()] = hashlib.sha256(content).hexdigest()
    inputs = dest / "inputs"
    inputs.mkdir(exist_ok=True)
    (inputs / "personal.tfvars.json").write_text(json.dumps({
        "aws_account_id": args.account_id,
        "github_repository": args.github_repository,
        "github_repository_owner_id": args.github_repository_owner_id,
        "github_repository_id": args.github_repository_id,
        "provisioner_principal_arn": args.provisioner_arn,
        "existing_github_oidc_provider_arn": args.existing_github_oidc_provider_arn,
        "public_access_cidrs": args.api_cidr,
    }, indent=2) + "\n", encoding="utf-8")
    (inputs / "addons.tfvars.json").write_text(json.dumps({"aws_account_id": args.account_id}, indent=2) + "\n", encoding="utf-8")
    (dest / "source-sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(paths)} byte-identical source/template files in {dest}")
    print("External input: inputs/personal.tfvars.json. No AWS/Terraform operation was run.")


if __name__ == "__main__":
    main()
