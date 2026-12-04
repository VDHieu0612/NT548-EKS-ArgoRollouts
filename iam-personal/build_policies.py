"""Build standalone IAM documents. No AWS calls and no Terraform source writes."""
import argparse
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCOUNT = "ACCOUNT_ID"
REGION = "us-east-1"
STACK = "nt548-dev"
TAGS = {
    "Project": "nt548", "Environment": "dev",
    "IsolationScope": STACK, "DeploymentBranch": "main",
    "ManagedBy": "Terraform",
}
REGIONAL = {"aws:RequestedRegion": REGION}
IDENTITY = {k: TAGS[k] for k in ("Project", "Environment", "IsolationScope")}
CLUSTER = f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{STACK}-cluster"
NODEGROUP = f"arn:aws:eks:{REGION}:{ACCOUNT}:nodegroup/{STACK}-cluster/{STACK}-node-group/*"
CLUSTER_ROLE = f"arn:aws:iam::{ACCOUNT}:role/{STACK}-eks-cluster-role"
NODE_ROLE = f"arn:aws:iam::{ACCOUNT}:role/{STACK}-eks-node-role"
CI_ROLE = f"arn:aws:iam::{ACCOUNT}:role/{STACK}-deployer"
PUBLISHER_ROLE = f"arn:aws:iam::{ACCOUNT}:role/{STACK}-publisher"
OIDC_PROVIDER = f"arn:aws:iam::{ACCOUNT}:oidc-provider/token.actions.githubusercontent.com"
ROLES = [CLUSTER_ROLE, NODE_ROLE, PUBLISHER_ROLE, CI_ROLE]
CI_POLICIES = [f"arn:aws:iam::{ACCOUNT}:policy/{STACK}-{p}" for p in ("publisher", "deployer")]
REPOS = [f"arn:aws:ecr:{REGION}:{ACCOUNT}:repository/nt548/{p}" for p in ("backend", "frontend")]
AWS_POLICIES = "arn:aws:iam::aws:policy/"
ATTACHMENTS = [
    (CLUSTER_ROLE, [AWS_POLICIES + p for p in ("AmazonEKSClusterPolicy", "AmazonEKSVPCResourceController")]),
    (NODE_ROLE, [AWS_POLICIES + p for p in ("AmazonEKSWorkerNodePolicy", "AmazonEKS_CNI_Policy", "AmazonEC2ContainerRegistryReadOnly")]),
    (PUBLISHER_ROLE, [CI_POLICIES[0]]),
    (CI_ROLE, [CI_POLICIES[1]]),
]


def statement(sid, actions, resources, equals=None, condition=None, effect="Allow"):
    result = {"Sid": sid, "Effect": effect, "Action": actions, "Resource": resources}
    cond = dict(condition or {})
    if equals:
        cond["StringEquals"] = {**cond.get("StringEquals", {}), **equals}
    if cond:
        result["Condition"] = cond
    return result


def tagged(prefix="aws:ResourceTag/"):
    return {prefix + k: v for k, v in IDENTITY.items()}


def requested():
    return {"aws:RequestTag/" + k: v for k, v in TAGS.items()}


def ec2(kind):
    return f"arn:aws:ec2:{REGION}:{ACCOUNT}:{kind}/*"


def document(items):
    return {"Version": "2012-10-17", "Statement": items}


def build():
    policies = {}
    create = {
        "CreateVpc": "vpc", "CreateInternetGateway": "internet-gateway",
        "CreateSubnet": "subnet", "CreateRouteTable": "route-table",
        "AllocateAddress": "elastic-ip", "CreateNatGateway": "natgateway",
    }
    resources = [ec2(k) for k in create.values()]
    network = []
    for action, kind in create.items():
        network.append(statement(action, ["ec2:" + action], [ec2(kind)],
                                 {**REGIONAL, **requested()}))
    # Multi-resource API authorization: existing parents have resource tags,
    # whereas the new child is checked against request tags above.
    network.append(statement("ExistingNetworkParents",
        ["ec2:CreateSubnet", "ec2:CreateRouteTable", "ec2:CreateNatGateway"],
        [ec2("vpc"), ec2("subnet"), ec2("elastic-ip")], {**REGIONAL, **tagged()}))
    network.append(statement("OperateDevNetwork", ["ec2:" + a for a in [
        "ModifyVpcAttribute", "ModifySubnetAttribute", "DescribeVpcAttribute",
        "AttachInternetGateway", "DetachInternetGateway", "AssociateRouteTable",
        "DisassociateRouteTable", "ReplaceRouteTableAssociation", "CreateRoute",
        "ReplaceRoute", "DeleteRoute", "DeleteRouteTable", "DeleteSubnet",
        "DeleteInternetGateway", "DeleteNatGateway", "ReleaseAddress", "DeleteVpc",
    ]], resources, {**REGIONAL, **tagged()}))
    network.append(statement("TagsAtCreation", ["ec2:CreateTags"], resources,
        {**REGIONAL, **requested(), "ec2:CreateAction": list(create)},
        {"StringLike": {"aws:RequestTag/Name": STACK + "-*"}}))
    # Do not let the provisioner mark other resources as dev-owned.
    network.append(statement("MutableDevTags", ["ec2:CreateTags", "ec2:DeleteTags"], resources,
        {**REGIONAL, **tagged()}, {"ForAllValues:StringNotEquals": {"aws:TagKeys": list(TAGS)}}))
    policies["provisioner-network"] = document(network)

    read = [statement("NetworkDiscovery", ["ec2:" + a for a in [
        "DescribeVpcs", "DescribeSubnets", "DescribeRouteTables", "DescribeInternetGateways",
        "DescribeNatGateways", "DescribeAddresses", "DescribeAddressesAttribute",
        "DescribeNetworkInterfaces", "DescribeSecurityGroups", "DescribeTags",
    ]], "*", REGIONAL)]
    read.append(statement("RefreshDevRoles", ["iam:" + a for a in [
        "GetRole", "ListRolePolicies", "GetRolePolicy", "ListAttachedRolePolicies", "ListRoleTags",
    ]], ROLES))
    read.append(statement("RefreshDevPolicies", ["iam:GetPolicy", "iam:GetPolicyVersion", "iam:ListPolicyVersions", "iam:ListPolicyTags"], CI_POLICIES))
    read.append(statement("ReadGitHubOidcProvider", ["iam:GetOpenIDConnectProvider", "iam:ListOpenIDConnectProviderTags"], OIDC_PROVIDER))
    entry_prefix = f"arn:aws:eks:{REGION}:{ACCOUNT}:access-entry/{STACK}-cluster"
    entries = [entry_prefix + f"/user/{ACCOUNT}/nt548-provisioner/*",
               entry_prefix + f"/role/{ACCOUNT}/{STACK}-deployer/*"]
    read.append(statement("ReadCluster", ["eks:DescribeCluster", "eks:DescribeUpdate", "eks:ListTagsForResource", "eks:ListAccessEntries"], CLUSTER, REGIONAL))
    read.append(statement("ReadNodegroup", ["eks:DescribeNodegroup", "eks:DescribeUpdate", "eks:ListTagsForResource"], NODEGROUP, REGIONAL))
    read.append(statement("ReadAccessEntries", ["eks:DescribeAccessEntry", "eks:ListAssociatedAccessPolicies"], entries, REGIONAL))
    read.append(statement("ReadRepositories", ["ecr:DescribeRepositories", "ecr:GetLifecyclePolicy", "ecr:ListTagsForResource"], REPOS, REGIONAL))
    read.append(statement("Identity", ["sts:GetCallerIdentity"], "*"))
    policies["provisioner-read"] = document(read)

    runtime = [statement("CreateTaggedCluster", ["eks:CreateCluster"], "*",
        {**REGIONAL, **requested(), "aws:RequestTag/Name": STACK + "-eks-cluster", "eks:authenticationMode": "API_AND_CONFIG_MAP"},
        {"Bool": {"eks:bootstrapClusterCreatorAdminPermissions": "false"}})]
    runtime.append(statement("CreateTaggedNodegroup", ["eks:CreateNodegroup"], CLUSTER,
                             {**REGIONAL, **requested(), **tagged()}))
    runtime.append(statement("ChangeCluster", ["eks:UpdateClusterVersion", "eks:UpdateClusterConfig", "eks:DeleteCluster"], CLUSTER, {**REGIONAL, **tagged()}))
    runtime.append(statement("ChangeNodegroup", ["eks:UpdateNodegroupVersion", "eks:UpdateNodegroupConfig", "eks:DeleteNodegroup"], NODEGROUP, {**REGIONAL, **tagged()}))
    runtime.append(statement("TagEksAtCreation", ["eks:TagResource"], [CLUSTER, NODEGROUP], {**REGIONAL, **requested()}))
    runtime.append(statement("MutableEksTags", ["eks:TagResource", "eks:UntagResource"], [CLUSTER, NODEGROUP],
        {**REGIONAL, **tagged()}, {"ForAllValues:StringNotEquals": {"aws:TagKeys": list(TAGS)}}))
    runtime.append(statement("PassClusterRole", ["iam:PassRole"], CLUSTER_ROLE, {"iam:PassedToService": "eks.amazonaws.com"}))
    runtime.append(statement("PassNodeRole", ["iam:PassRole"], NODE_ROLE, {"iam:PassedToService": "eks.amazonaws.com"}))
    runtime.append(statement("CreateRepositories", ["ecr:CreateRepository", "ecr:TagResource"], REPOS, {**REGIONAL, **requested()}))
    runtime.append(statement("ManageRepositories", ["ecr:PutLifecyclePolicy", "ecr:DeleteLifecyclePolicy", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability", "ecr:DeleteRepository"], REPOS, {**REGIONAL, **tagged()}))
    runtime.append(statement("MutableEcrTags", ["ecr:TagResource", "ecr:UntagResource"], REPOS,
        {**REGIONAL, **tagged()}, {"ForAllValues:StringNotEquals": {"aws:TagKeys": list(TAGS)}}))
    policies["provisioner-eks-ecr"] = document(runtime)

    # Explicit deny keeps IAM/access administration unavailable even if another
    # identity policy accidentally grants an action outside this inventory.
    inventory = sorted({a for p in policies.values() for s in p["Statement"] for a in s["Action"]})
    policies["provisioner-guardrails"] = document([
        {"Sid": "DenyActionsOutsideProvisioningInventory", "Effect": "Deny", "NotAction": inventory, "Resource": "*"},
        statement("DenyOtherRegionalEndpoints", ["ec2:*", "eks:*", "ecr:*"], "*",
                  condition={"StringNotEquals": REGIONAL}, effect="Deny"),
        {"Sid": "DenyPassingOtherRoles", "Effect": "Deny", "Action": "iam:PassRole", "NotResource": [CLUSTER_ROLE, NODE_ROLE]},
        statement("DenyPassingToOtherServices", ["iam:PassRole"], "*",
                  condition={"StringNotEqualsIfExists": {"iam:PassedToService": "eks.amazonaws.com"}}, effect="Deny"),
    ])

    bootstrap = [statement("CreateOnlyDevRoles", ["iam:CreateRole", "iam:TagRole"], ROLES, requested())]
    bootstrap.append(statement("MaintainOnlyDevRoles", ["iam:" + a for a in [
        "GetRole", "UpdateRole", "UpdateRoleDescription", "UpdateAssumeRolePolicy", "DeleteRole",
        "ListRolePolicies", "GetRolePolicy", "ListAttachedRolePolicies", "ListInstanceProfilesForRole",
        "ListRoleTags", "UntagRole",
    ]], ROLES))
    for i, (role, attachments) in enumerate(ATTACHMENTS):
        bootstrap.append(statement("ApprovedAttachments" + str(i), ["iam:AttachRolePolicy", "iam:DetachRolePolicy"], role, {"iam:PolicyARN": attachments}))
    for i, role in enumerate([PUBLISHER_ROLE, CI_ROLE]):
        bootstrap.append(statement("SetCiBoundary" + str(i), ["iam:PutRolePermissionsBoundary"], role, {"iam:PermissionsBoundary": CI_POLICIES[i]}))
        bootstrap.append(statement("RemoveCiBoundary" + str(i), ["iam:DeleteRolePermissionsBoundary"], role))
    bootstrap.append(statement("CreateOnlyCiPolicies", ["iam:CreatePolicy", "iam:TagPolicy"], CI_POLICIES, requested()))
    bootstrap.append(statement("MaintainOnlyCiPolicies", ["iam:" + a for a in [
        "GetPolicy", "GetPolicyVersion", "ListPolicyVersions", "ListPolicyTags", "ListEntitiesForPolicy",
        "CreatePolicyVersion", "SetDefaultPolicyVersion", "DeletePolicyVersion", "DeletePolicy", "UntagPolicy",
    ]], CI_POLICIES))
    for svc, name in [("eks.amazonaws.com", "AWSServiceRoleForAmazonEKS"),
                      ("eks-nodegroup.amazonaws.com", "AWSServiceRoleForAmazonEKSNodegroup"),
                      ("autoscaling.amazonaws.com", "AWSServiceRoleForAutoScaling"),
                      ("elasticloadbalancing.amazonaws.com", "AWSServiceRoleForElasticLoadBalancing")]:
        bootstrap.append(statement("FirstUse" + name, ["iam:CreateServiceLinkedRole"],
            f"arn:aws:iam::{ACCOUNT}:role/aws-service-role/{svc}/{name}", {"iam:AWSServiceName": svc}))
    bootstrap.append(statement("ManageGitHubOidcProvider", ["iam:CreateOpenIDConnectProvider", "iam:GetOpenIDConnectProvider", "iam:DeleteOpenIDConnectProvider", "iam:TagOpenIDConnectProvider", "iam:UntagOpenIDConnectProvider", "iam:ListOpenIDConnectProviderTags", "iam:AddClientIDToOpenIDConnectProvider", "iam:RemoveClientIDFromOpenIDConnectProvider", "iam:UpdateOpenIDConnectProviderThumbprint"], OIDC_PROVIDER))
    policies["bootstrap-iam-ADMIN-ONLY"] = document(bootstrap)

    access = []
    for i, principal in enumerate([f"arn:aws:iam::{ACCOUNT}:user/nt548-provisioner", CI_ROLE]):
        cond = {"Null": {"eks:kubernetesGroups": "true"}} if i == 0 else {
            "ForAllValues:StringEquals": {"eks:kubernetesGroups": ["nt548-deployer"]},
            "Null": {"eks:kubernetesGroups": "false"},
        }
        access.append(statement("CreateApprovedPrincipal" + str(i), ["eks:CreateAccessEntry"], CLUSTER,
            {**REGIONAL, **requested(), "eks:principalArn": principal, "eks:accessEntryType": "STANDARD"}, cond))
    access.append(statement("RefreshAndRemoveApprovedEntries", ["eks:DescribeAccessEntry", "eks:UpdateAccessEntry", "eks:DeleteAccessEntry", "eks:ListAssociatedAccessPolicies"], entries, REGIONAL))
    access.append(statement("TagApprovedEntries", ["eks:TagResource"], entries, {**REGIONAL, **requested()}))
    access.append(statement("AssociateProvisionerClusterAdminOnly", ["eks:AssociateAccessPolicy", "eks:DisassociateAccessPolicy"], entries[0],
        {**REGIONAL, "eks:policyArn": "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy", "eks:accessScope": "cluster"}))
    policies["bootstrap-eks-access-ADMIN-ONLY"] = document(access)

    # Repositories are not force-deleted by current Terraform. This optional
    # cleanup is a separate, explicitly destructive administrator operation.
    policies["cleanup-ecr-images-ADMIN-ONLY"] = document([
        statement("InspectImagesForCleanup", ["ecr:DescribeImages", "ecr:ListImages"], REPOS, {**REGIONAL, **tagged()}),
        statement("DeleteOnlyDevImages", ["ecr:BatchDeleteImage"], REPOS, {**REGIONAL, **tagged()}),
    ])

    # Preserve the permissions in the current CI templates, adding region limits.
    access_dir = HERE.parent / "k8s-manifests/access"
    for name in ["publisher", "deployer"]:
        raw = (access_dir / f"iam-{name}.example.json").read_text(encoding="utf-8")
        raw = raw.replace("CLUSTER_NAME", STACK + "-cluster")
        policy = json.loads(raw)
        for s in policy["Statement"]:
            s["Condition"] = {"StringEquals": REGIONAL}
        policies["ci-" + name] = policy
    # Optional review documents, one boundary per role; never union their rights.
    for name in ("publisher", "deployer"):
        policies[f"ci-{name}-boundary"] = policies[f"ci-{name}"]
    return policies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", help="Render usable documents; templates retain ACCOUNT_ID.")
    args = parser.parse_args()
    if args.account_id and not re.fullmatch(r"[0-9]{12}", args.account_id):
        parser.error("Account ID must contain exactly 12 digits")
    policies = build()
    for name, policy in policies.items():
        dest = HERE / "policies" / (name + ".json")
        dest.parent.mkdir(exist_ok=True)
        content = json.dumps(policy, indent=2) + "\n"
        dest.write_text(content, encoding="utf-8")
        if args.account_id:
            dest = HERE / "rendered" / (name + ".json")
            dest.parent.mkdir(exist_ok=True)
            dest.write_text(content.replace(ACCOUNT, args.account_id), encoding="utf-8")
        size = len(json.dumps(policy, separators=(",", ":")))
        # Account substitution expands ACCOUNT_ID from 10 to 12 characters.
        rendered_size = size + json.dumps(policy).count(ACCOUNT) * 2
        assert rendered_size <= 6144, (name, rendered_size)
        print(f"{name}: {rendered_size} non-whitespace characters when rendered")


if __name__ == "__main__":
    main()
