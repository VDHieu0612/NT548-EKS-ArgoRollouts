"""Write nonsecret dev Terraform input JSON; never calls AWS or Terraform."""
import argparse
import ipaddress
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--provisioner-arn", required=True)
    parser.add_argument("--api-cidr", action="append", required=True)
    parser.add_argument("--existing-github-oidc-provider-arn")
    parser.add_argument("--github-repository", default="VDHieu0612/NT548-EKS-ArgoRollouts")
    parser.add_argument("--github-repository-owner-id", default="181483534")
    parser.add_argument("--github-repository-id", default="1460299634")
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.github_repository):
        parser.error("Use an exact OWNER/REPOSITORY without IDs or wildcards")
    for value in (args.github_repository_owner_id, args.github_repository_id):
        if not re.fullmatch(r"[1-9][0-9]*", value):
            parser.error("GitHub owner/repository IDs must be positive numeric IDs without wildcards")
    if not re.fullmatch(r"[0-9]{12}", args.account_id):
        parser.error("Account must contain 12 digits")
    for arn in (args.provisioner_arn,):
        if arn and not re.fullmatch(rf"arn:aws:iam::{args.account_id}:(role|user)/.+", arn):
            parser.error("IAM principal must belong to the selected account; STS session ARNs are not accepted")
    for cidr in args.api_cidr:
        ipaddress.IPv4Network(cidr)
    values = {"aws_account_id": args.account_id, "provisioner_principal_arn": args.provisioner_arn,
              "public_access_cidrs": args.api_cidr, "github_repository": args.github_repository,
              "github_repository_owner_id": args.github_repository_owner_id,
              "github_repository_id": args.github_repository_id}
    if args.existing_github_oidc_provider_arn:
        if args.existing_github_oidc_provider_arn != f"arn:aws:iam::{args.account_id}:oidc-provider/token.actions.githubusercontent.com":
            parser.error("Existing OIDC provider must be the GitHub provider in the selected account")
        values["existing_github_oidc_provider_arn"] = args.existing_github_oidc_provider_arn
    path = ROOT / "terraform/environments/dev/core/dev.auto.tfvars.json"
    if path.exists() and not args.replace:
        parser.error("Input file already exists; review it before explicitly using --replace")
    addons = ROOT / "terraform/environments/dev/addons/dev.auto.tfvars.json"
    if addons.exists() and not args.replace:
        parser.error("Add-ons input file already exists; review before --replace")
    path.write_text(json.dumps(values, indent=2) + "\n", encoding="utf8")
    addons.write_text(json.dumps({"aws_account_id": args.account_id}, indent=2) + "\n", encoding="utf8")
    print("Prepared ignored, nonsecret dev input JSON. No plan/apply was run.")
