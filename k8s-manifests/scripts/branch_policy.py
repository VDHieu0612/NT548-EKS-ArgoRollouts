"""Explicit branch isolation policy; never infer a target from a PR head or arbitrary ref."""
MAIN = "main"
FEATURE = "feat/eks-argo-rollouts-cicd"
PROFILES = {
    MAIN: {"ecr_prefix": "nt548", "cluster": None, "environment_prefix": ""},
    FEATURE: {"ecr_prefix": "nt548-rollouts-lab", "cluster": "nt548-rollouts-lab-cluster", "environment_prefix": "feature-"},
}


def validate_branch(branch):
    if branch not in PROFILES:
        raise ValueError("Cloud operations are limited to main and the explicitly authorized feature branch.")
    return branch


def profile(branch):
    return PROFILES[validate_branch(branch)]


def validate_cluster(branch, name):
    expected = profile(branch)["cluster"]
    if expected and name != expected:
        raise ValueError("Feature branch cannot deploy into a main/shared cluster.")
    if branch == MAIN and name == PROFILES[FEATURE]["cluster"]:
        raise ValueError("Main branch cannot deploy into the isolated feature cluster.")
