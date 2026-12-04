"""Only main may mutate Git manifests or access the shared AWS environment."""
MAIN = "main"
PROFILES = {
    MAIN: {"ecr_prefix": "nt548", "cluster": "nt548-dev-cluster"},
}


def validate_branch(branch):
    if branch not in PROFILES:
        raise ValueError("Cloud operations and manifest writes are limited to main.")
    return branch


def profile(branch):
    return PROFILES[validate_branch(branch)]


def validate_cluster(branch, name):
    expected = profile(branch)["cluster"]
    if name != expected:
        raise ValueError("Deployment must target the shared nt548-dev-cluster.")
