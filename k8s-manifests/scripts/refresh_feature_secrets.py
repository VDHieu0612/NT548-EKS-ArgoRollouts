"""Operator helper: preview by default; --apply assumes the dedicated CI role and sets environment secrets using stdin."""
import argparse
import json
import re
import subprocess


def execute(args, data=None):
    result = subprocess.run(args, input=data, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise ValueError(f"{args[0]} operation failed; check login, trust/permissions and Environment names. Credential values were not printed.")
    return result.stdout


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role-arn", required=True)
    parser.add_argument("--repo", required=True, help="OWNER/REPOSITORY")
    parser.add_argument("--apply", action="store_true", help="Explicitly authorize STS and GitHub secret updates")
    args = parser.parse_args()
    if not re.fullmatch(r"arn:aws:iam::[0-9]{12}:role/nt548-rollouts-lab-actions", args.role_arn):
        parser.error("This helper is restricted to the Terraform-created dedicated feature CI role")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("Expected OWNER/REPOSITORY")
    environments = ["feature-aws-publish", "feature-eks-app"]
    keys = {"AWS_ACCESS_KEY_ID": "AccessKeyId", "AWS_SECRET_ACCESS_KEY": "SecretAccessKey", "AWS_SESSION_TOKEN": "SessionToken"}
    if not args.apply:
        print("Preview only: would assume the dedicated CI role and update three secrets in feature-aws-publish and feature-eks-app. No AWS/GitHub call made.")
    else:
        credentials = json.loads(execute(["aws", "sts", "assume-role", "--role-arn", args.role_arn,
            "--role-session-name", "nt548-feature-actions", "--duration-seconds", "3600", "--output", "json"]))["Credentials"]
        for environment in environments:
            for name, field in keys.items():
                execute(["gh", "secret", "set", name, "--repo", args.repo, "--env", environment], credentials[field])
        print("Updated feature AWS environment secrets without writing credentials to disk/logs. Expiration:", credentials["Expiration"])
