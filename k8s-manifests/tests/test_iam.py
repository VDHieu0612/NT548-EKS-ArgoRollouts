"""Offline authorization checks for each CI role; no AWS calls."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "iam-personal"))
from build_policies import build, ACCOUNT, REPOS, CLUSTER
from validate_policies import evaluate


class IamTests(unittest.TestCase):
    def setUp(self):
        self.policies = build()
        self.context = {"aws:RequestedRegion": "us-east-1"}

    def allowed(self, role, action, resource, context=None):
        return evaluate([self.policies[f"ci-{role}"]], action, resource, context or self.context) == "allowed"

    def test_publisher_can_push_but_cannot_describe_cluster(self):
        self.assertTrue(self.allowed("publisher", "ecr:PutImage", REPOS[0]))
        self.assertFalse(self.allowed("publisher", "eks:DescribeCluster", CLUSTER))

    def test_deployer_can_read_images_and_cluster_but_cannot_push(self):
        self.assertTrue(self.allowed("deployer", "ecr:DescribeImages", REPOS[1]))
        self.assertTrue(self.allowed("deployer", "eks:DescribeCluster", CLUSTER))
        self.assertFalse(self.allowed("deployer", "ecr:PutImage", REPOS[0]))
        self.assertFalse(self.allowed("deployer", "ecr:GetAuthorizationToken", "*"))

    def test_neither_role_can_provision_or_escalate_or_delete_images(self):
        for role in ("publisher", "deployer"):
            for action in ("iam:PassRole", "iam:CreateRole", "sts:AssumeRole", "eks:CreateCluster", "eks:AssociateAccessPolicy", "ecr:DeleteRepository", "ecr:BatchDeleteImage"):
                self.assertFalse(self.allowed(role, action, REPOS[0]), (role, action))

    def test_wrong_region_account_repository_and_cluster_are_denied(self):
        for role in ("publisher", "deployer"):
            action = "ecr:DescribeImages"
            for resource in (REPOS[0].replace("nt548/", "other/"), REPOS[0].replace(ACCOUNT, "999999999999")):
                self.assertFalse(self.allowed(role, action, resource))
            self.assertFalse(self.allowed(role, action, REPOS[0], {"aws:RequestedRegion": "us-west-2"}))
        self.assertFalse(self.allowed("deployer", "eks:DescribeCluster", CLUSTER.replace("nt548-dev-cluster", "other")))

    def test_templates_match_generator_and_boundaries_remain_separate(self):
        for name, policy in self.policies.items():
            actual = json.loads((ROOT / "iam-personal/policies" / f"{name}.json").read_text())
            self.assertEqual(actual, policy, name)
        for role in ("publisher", "deployer"):
            self.assertEqual(self.policies[f"ci-{role}-boundary"], self.policies[f"ci-{role}"])

    def test_trust_example_has_exact_repository_environment_and_audience(self):
        statement = json.loads((ROOT / "iam-personal/trust/ci-role-trust.example.json").read_text())["Statement"][0]
        self.assertEqual(statement["Action"], "sts:AssumeRoleWithWebIdentity")
        self.assertEqual(statement["Condition"], {"StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": "repo:VDHieu0612/NT548-EKS-ArgoRollouts:environment:dev-publish"}})
