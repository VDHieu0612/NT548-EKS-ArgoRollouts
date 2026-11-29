"""Check IAM documents and authorization cases; optionally use read-only AWS APIs.

The local evaluator covers only the IAM operators used by these documents. It is
not a replacement for AWS authorization, Access Analyzer, SCPs or live acceptance.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatchcase
import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request

from build_policies import build, ACCOUNT, TAGS, CLUSTER, NODE_ROLE, CI_ROLE, REPOS

HERE = Path(__file__).resolve().parent


def values(value):
    return value if isinstance(value, list) else [value]


def matches(pattern, value):
    return fnmatchcase(value, pattern)


def condition_ok(conditions, context):
    for op, checks in conditions.items():
        for key, expected in checks.items():
            present = key in context
            actual = values(context.get(key, []))
            expected = values(expected)
            if op == "Null":
                ok = (not present) == (str(expected[0]).lower() == "true")
            elif op == "StringEquals":
                ok = present and any(str(a) == str(e) for a in actual for e in expected)
            elif op == "Bool":
                ok = present and any(str(a).lower() == str(e).lower() for a in actual for e in expected)
            elif op == "StringLike":
                ok = present and any(matches(str(e), str(a)) for a in actual for e in expected)
            elif op == "StringNotEquals":
                ok = not present or all(str(a) != str(e) for a in actual for e in expected)
            elif op == "StringNotEqualsIfExists":
                ok = not present or all(str(a) != str(e) for a in actual for e in expected)
            elif op == "ForAllValues:StringNotEquals":
                ok = all(str(a) not in expected for a in actual)
            elif op == "ForAllValues:StringEquals":
                ok = all(str(a) in expected for a in actual)
            else:
                raise AssertionError("Unsupported evaluator operator: " + op)
            if not ok:
                return False
    return True


def evaluate(policies, action, resource, context=None):
    allowed = False
    for policy in policies:
        for s in policy["Statement"]:
            action_match = any(matches(p.lower(), action.lower()) for p in values(s.get("Action", s.get("NotAction"))))
            if "NotAction" in s:
                action_match = not action_match
            resource_match = any(matches(p, resource) for p in values(s.get("Resource", s.get("NotResource"))))
            if "NotResource" in s:
                resource_match = not resource_match
            if action_match and resource_match and condition_ok(s.get("Condition", {}), context or {}):
                if s["Effect"] == "Deny":
                    return "explicitDeny"
                allowed = True
    return "allowed" if allowed else "implicitDeny"


def load_reference(service):
    url = f"https://servicereference.us-east-1.amazonaws.com/v1/{service}/{service}.json"
    with urllib.request.urlopen(url, timeout=30) as response:
        return service, json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--aws-profile", help="Run AWS IAM custom-policy simulation and Access Analyzer validation (no mutations).")
    args = parser.parse_args()
    assert re.fullmatch(r"[0-9]{12}", args.account_id)
    policies = {n: json.loads(json.dumps(p).replace(ACCOUNT, args.account_id)) for n, p in build().items()}
    with ThreadPoolExecutor(max_workers=5) as pool:
        refs = dict(pool.map(load_reference, ["ec2", "eks", "ecr", "iam", "sts"]))
    issues = []
    wildcard_allows = []
    sizes = {}
    for name, policy in policies.items():
        disk = json.loads((HERE / "policies" / (name + ".json")).read_text(encoding="utf-8").replace(ACCOUNT, args.account_id))
        assert disk == policy, name + ": stale template"
        sizes[name] = len(json.dumps(policy, separators=(",", ":")))
        assert sizes[name] <= 6144, name
        for s in policy["Statement"]:
            for action in values(s.get("Action", s.get("NotAction"))):
                service, short = action.split(":", 1)
                known = {a["Name"]: a for a in refs[service]["Actions"]}
                found = [a for a in known if matches(short.lower(), a.lower())]
                if not found:
                    issues.append(f"{name}/{s.get('Sid')}: unknown action {action}")
                if s["Effect"] != "Allow":
                    continue
                assert "*" not in short, (name, action)
                action_ref = known[found[0]]
                if s["Resource"] == "*":
                    wildcard_allows.append({"policy": name, "action": action})
                    if action_ref.get("Resources"):
                        issues.append(f"{name}: unnecessary Resource '*' for {action}")
                action_resources = action_ref.get("Resources", [])
                resource_types = {r["Name"]: r for r in refs[service]["Resources"]}
                if action_resources and s["Resource"] != "*":
                    patterns = []
                    for r in action_resources:
                        for arn in resource_types[r["Name"]]["ARNFormats"]:
                            patterns.append(re.sub(r"\$\{[^}]+\}", "*", arn))
                    if not any(matches(pattern, resource) for pattern in patterns for resource in values(s["Resource"])):
                        issues.append(f"{name}: no applicable resource ARN for {action}")
                supported = set(action_ref.get("ActionConditionKeys", []))
                for r in action_resources:
                    supported.update(r.get("ConditionKeys", []))
                    supported.update(resource_types[r["Name"]].get("ConditionKeys", []))
                for checks in s.get("Condition", {}).values():
                    for key in checks:
                        if key == "aws:RequestedRegion":
                            continue
                        if not any(matches(re.sub(r"\$\{[^}]+\}", "*", pattern), key) for pattern in supported):
                            issues.append(f"{name}: unsupported condition {key} for {action}")
    assert not issues, "\n".join(issues)
    combined = [p for n, p in policies.items() if n.startswith("provisioner-")]
    subst = lambda x: x.replace(ACCOUNT, args.account_id)
    request = {"aws:RequestedRegion": "us-east-1", **{"aws:RequestTag/" + k: v for k, v in TAGS.items()}, "aws:RequestTag/Name": "nt548-rollouts-lab-eks-cluster"}
    owned = {"aws:RequestedRegion": "us-east-1", **{"aws:ResourceTag/" + k: v for k, v in TAGS.items()}}
    tests = []
    aws_cases = []
    def case(name, action, resource, context, expect, docs=combined):
        result = evaluate(docs, action, subst(resource), context)
        assert (result == "allowed") == expect, (name, result)
        tests.append({"name": name, "result": result})
        aws_cases.append((name, action, subst(resource), context, expect, docs))
    vpc = f"arn:aws:ec2:us-east-1:{ACCOUNT}:vpc/vpc-123"
    subnet = f"arn:aws:ec2:us-east-1:{ACCOUNT}:subnet/subnet-123"
    case("Create VPC with feature tags", "ec2:CreateVpc", vpc, request, True)
    case("Create subnet child", "ec2:CreateSubnet", subnet, request, True)
    case("Authorize existing VPC parent", "ec2:CreateSubnet", vpc, owned, True)
    case("Reject unowned parent", "ec2:CreateSubnet", vpc, {"aws:RequestedRegion": "us-east-1"}, False)
    case("Reject untagged creation", "ec2:CreateVpc", vpc, {"aws:RequestedRegion": "us-east-1"}, False)
    case("Reject different environment", "ec2:DeleteVpc", vpc, {**owned, "aws:ResourceTag/Environment": "dev"}, False)
    case("Reject other region", "ec2:DescribeVpcs", "*", {"aws:RequestedRegion": "ap-southeast-1"}, False)
    case("Read VPC attributes", "ec2:DescribeVpcAttribute", vpc, owned, True)
    case("Tag during atomic creation", "ec2:CreateTags", vpc, {**request, "ec2:CreateAction": "CreateVpc"}, True)
    case("Reject create tags outside Name prefix", "ec2:CreateTags", vpc, {**request, "ec2:CreateAction": "CreateVpc", "aws:RequestTag/Name": "nt548-dev-vpc"}, False)
    case("Reject claiming unowned resources", "ec2:CreateTags", vpc, {**request, "aws:TagKeys": ["IsolationScope"]}, False)
    case("Reject identity tag removal", "ec2:DeleteTags", vpc, {**owned, "aws:TagKeys": ["Environment"]}, False)
    case("Permit Name tag maintenance", "ec2:CreateTags", vpc, {**owned, "aws:TagKeys": ["Name"]}, True)
    case("Pass approved node role to EKS", "iam:PassRole", NODE_ROLE, {"iam:PassedToService": "eks.amazonaws.com"}, True)
    case("Reject passing CI role", "iam:PassRole", CI_ROLE, {"iam:PassedToService": "eks.amazonaws.com"}, False)
    case("Reject passing node role to EC2 directly", "iam:PassRole", NODE_ROLE, {"iam:PassedToService": "ec2.amazonaws.com"}, False)
    case("Reject passing without service key", "iam:PassRole", NODE_ROLE, {}, False)
    for action in ["iam:CreateRole", "iam:AttachUserPolicy", "iam:PutUserPolicy", "iam:CreateAccessKey", "iam:CreatePolicyVersion", "iam:UpdateAssumeRolePolicy", "iam:PutRolePermissionsBoundary", "iam:DeleteUserPermissionsBoundary", "sts:AssumeRole", "ec2:RunInstances"]:
        case("Reject escalation " + action, action, "*", {}, False)
    for action in ["eks:CreateAccessEntry", "eks:AssociateAccessPolicy", "eks:UpdateAccessEntry", "eks:CreatePodIdentityAssociation"]:
        case("Reject authorization changes " + action, action, CLUSTER, request, False)
    eks_request = {**request, "eks:authenticationMode": "API_AND_CONFIG_MAP", "eks:bootstrapClusterCreatorAdminPermissions": "false"}
    case("Create cluster with creator admin disabled", "eks:CreateCluster", "*", eks_request, True)
    case("Reject creator admin enabled", "eks:CreateCluster", "*", {**eks_request, "eks:bootstrapClusterCreatorAdminPermissions": "true"}, False)
    case("Reject deleting another cluster", "eks:DeleteCluster", CLUSTER.replace("nt548-rollouts-lab-cluster", "another-cluster"), owned, False)
    case("Manage feature ECR lifecycle", "ecr:PutLifecyclePolicy", REPOS[0], owned, True)
    case("Reject non-feature ECR", "ecr:DeleteRepository", REPOS[0].replace("nt548-rollouts-lab/", "nt548/"), owned, False)
    ci = [policies["ci-publisher"], policies["ci-deployer"]]
    case("CI can push feature image", "ecr:PutImage", REPOS[0], {"aws:RequestedRegion": "us-east-1"}, True, ci)
    for action in ["ecr:DeleteRepository", "ecr:SetRepositoryPolicy", "iam:PassRole", "iam:CreateRole", "eks:CreateCluster", "eks:AssociateAccessPolicy"]:
        case("CI cannot provision " + action, action, REPOS[0], {"aws:RequestedRegion": "us-east-1"}, False, ci)
    admin_iam = [policies["bootstrap-iam-ADMIN-ONLY"]]
    case("Bootstrap can create exact node role", "iam:CreateRole", NODE_ROLE, request, True, admin_iam)
    case("Bootstrap cannot create other role", "iam:CreateRole", NODE_ROLE.replace("nt548-rollouts-lab-eks-node-role", "other-role"), request, False, admin_iam)
    case("Bootstrap can attach worker policy to node", "iam:AttachRolePolicy", NODE_ROLE, {"iam:PolicyARN": "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy"}, True, admin_iam)
    case("Bootstrap rejects administrator attachment", "iam:AttachRolePolicy", NODE_ROLE, {"iam:PolicyARN": "arn:aws:iam::aws:policy/AdministratorAccess"}, False, admin_iam)
    case("Bootstrap rejects worker policy on CI", "iam:AttachRolePolicy", CI_ROLE, {"iam:PolicyARN": "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy"}, False, admin_iam)
    case("Bootstrap cannot attach user policy", "iam:AttachUserPolicy", f"arn:aws:iam::{ACCOUNT}:user/nt548-provisioner", {}, False, admin_iam)
    admin_access = [policies["bootstrap-eks-access-ADMIN-ONLY"]]
    ci_context = {**request, "eks:principalArn": subst(CI_ROLE), "eks:accessEntryType": "STANDARD", "eks:kubernetesGroups": ["nt548-deployer"]}
    case("Bootstrap creates approved CI access group", "eks:CreateAccessEntry", CLUSTER, ci_context, True, admin_access)
    case("Bootstrap rejects extra CI access group", "eks:CreateAccessEntry", CLUSTER, {**ci_context, "eks:kubernetesGroups": ["nt548-deployer", "other-group"]}, False, admin_access)
    case("Bootstrap rejects empty CI group", "eks:CreateAccessEntry", CLUSTER, {k: v for k, v in ci_context.items() if k != "eks:kubernetesGroups"}, False, admin_access)
    ci_entry = f"arn:aws:eks:us-east-1:{ACCOUNT}:access-entry/nt548-rollouts-lab-cluster/role/{ACCOUNT}/nt548-rollouts-lab-actions/example-uuid"
    assoc = {"aws:RequestedRegion": "us-east-1", "eks:policyArn": "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy", "eks:accessScope": "cluster"}
    case("Bootstrap cannot associate cluster admin with CI", "eks:AssociateAccessPolicy", ci_entry, assoc, False, admin_access)
    # Drift/extra-policy defense: explicit deny must still defeat an additional allow.
    extra = combined + [{"Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]}]
    case("Guardrail defeats extra IAM allow", "iam:CreateRole", "*", {}, False, extra)
    case("Guardrail defeats extra PassRole allow", "iam:PassRole", CI_ROLE, {"iam:PassedToService": "eks.amazonaws.com"}, False, extra)
    snapshot = HERE / "protected-source-sha256.json"
    protected = json.loads(snapshot.read_text(encoding="utf-8")) if snapshot.exists() else {}
    changed = [name for name, digest in protected.items() if hashlib.sha256((HERE.parent / name).read_bytes()).hexdigest() != digest]
    assert not changed, changed
    report = {"static": "PASS", "protected_source_files_unchanged": len(protected) if snapshot.exists() else "NOT RUN: local rollback snapshot absent", "policy_sizes": sizes,
              "wildcard_allow_actions": wildcard_allows, "authorization_cases": tests,
              "live_plan_apply_destroy": "NOT RUN", "access_analyzer": "NOT RUN", "aws_simulation": "NOT RUN"}
    if args.aws_profile:
        raw_dir = HERE / "validation-raw"
        raw_dir.mkdir(exist_ok=True)
        input_list = raw_dir / "simulation-input.json"
        input_list.write_text(json.dumps([json.dumps(p) for name, p in policies.items() if name.startswith("provisioner-")]), encoding="utf-8")
        cmd = ["aws", "iam", "simulate-custom-policy", "--profile", args.aws_profile, "--policy-input-list", "file://" + str(input_list),
               "--action-names", "iam:CreateRole", "iam:AttachUserPolicy", "iam:CreatePolicyVersion", "iam:UpdateAssumeRolePolicy", "sts:AssumeRole",
               "--resource-arns", "*", "--no-cli-pager", "--output", "json"]
        result = subprocess.run(cmd, capture_output=True, text=True)
        (raw_dir / "aws-simulation.json").write_text(result.stdout or result.stderr, encoding="utf-8")
        if result.returncode == 0:
            evaluation = json.loads(result.stdout)["EvaluationResults"]
            assert all(r["EvalDecision"] == "explicitDeny" for r in evaluation), evaluation
            report["aws_simulation"] = {"status": "PASS", "actions_explicitly_denied": [r["EvalActionName"] for r in evaluation]}
        else:
            report["aws_simulation"] = {"status": "BLOCKED", "reason": result.stderr.strip()}
        if result.returncode == 0:
            def simulate_case(item):
                index, (label, action, resource, context, expect, docs) = item
                context_entries = []
                for key, value in context.items():
                    kind = "stringList" if isinstance(value, list) else "string"
                    if key == "eks:bootstrapClusterCreatorAdminPermissions":
                        kind = "boolean"
                    context_entries.append({"ContextKeyName": key, "ContextKeyValues": [str(v) for v in values(value)], "ContextKeyType": kind})
                request = {"PolicyInputList": [json.dumps(p) for p in docs], "ActionNames": [action], "ResourceArns": [resource], "ContextEntries": context_entries}
                request_file = raw_dir / f"case-{index:02d}-input.json"
                request_file.write_text(json.dumps(request), encoding="utf-8")
                proc = subprocess.run(["aws", "iam", "simulate-custom-policy", "--profile", args.aws_profile,
                    "--cli-input-json", "file://" + str(request_file), "--no-cli-pager", "--output", "json"], capture_output=True, text=True)
                assert proc.returncode == 0, (label, proc.stderr)
                (raw_dir / f"case-{index:02d}-result.json").write_text(proc.stdout, encoding="utf-8")
                decision = json.loads(proc.stdout)["EvaluationResults"][0]["EvalDecision"]
                assert (decision == "allowed") == expect, (label, decision)
                return {"name": label, "decision": decision}
            with ThreadPoolExecutor(max_workers=4) as pool:
                report["aws_simulation"]["authorization_cases"] = list(pool.map(simulate_case, enumerate(aws_cases)))
        findings = {}
        for name in policies:
            cmd = ["aws", "accessanalyzer", "validate-policy", "--profile", args.aws_profile, "--region", "us-east-1",
                   "--policy-type", "IDENTITY_POLICY", "--policy-document", "file://" + str(HERE / "rendered" / (name + ".json")), "--no-cli-pager", "--output", "json"]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                report["access_analyzer"] = {"status": "BLOCKED", "reason": result.stderr.strip()}
                break
            findings[name] = json.loads(result.stdout)["findings"]
        else:
            report["access_analyzer"] = {"status": "CHECK FINDINGS", "findings": findings}
    (HERE / "validation-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {k: v for k, v in report.items() if k not in ["authorization_cases", "wildcard_allow_actions"]}
    if isinstance(summary["aws_simulation"], dict):
        summary["aws_simulation"] = {k: v for k, v in summary["aws_simulation"].items() if k != "authorization_cases"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"PASS: {len(tests)} local authorization cases. This is not live deployment validation.")


if __name__ == "__main__":
    main()
