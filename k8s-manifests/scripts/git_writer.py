"""CI-only writer: fresh source branch, bounded retry, no cross-branch or force push."""
import argparse
from contextlib import contextmanager
import tempfile
from pathlib import Path
import subprocess
import sys

from common import ROOT, run, output, config, repository, image_sha, verify_repository_fingerprint
from branch_policy import validate_branch, profile
from update_image import plan_update, write_update


@contextmanager
def latest_tree(repo=ROOT, *, branch):
    validate_branch(branch)
    remote_ref = f"refs/remotes/origin/{branch}"
    run(["git", "fetch", "origin", f"refs/heads/{branch}:{remote_ref}"], cwd=repo)
    with tempfile.TemporaryDirectory(prefix="nt548-target-") as temp:
        path = Path(temp) / "tree"
        run(["git", "worktree", "add", "--detach", str(path), remote_ref], cwd=repo)
        try:
            yield path
        finally:
            run(["git", "worktree", "remove", "--force", str(path)], cwd=repo)


def write_manifest(component, source_sha, image, *, branch, repo=ROOT, attempts=3):
    validate_branch(branch)
    remote_ref = f"refs/remotes/origin/{branch}"
    for attempt in range(attempts):
        with latest_tree(repo, branch=branch) as tree:
            target_head = run(["git", "rev-parse", "HEAD"], cwd=tree)
            path, before, after = plan_update(tree, component, image, source_sha, allow_bootstrap=True,
                                             ecr_prefix=profile(branch)["ecr_prefix"])
            if before == after:
                output("manifest_sha", target_head)
                print("Manifest already contains the published image; no extra commit.")
                return target_head
            write_update(path, before, after)
            relative = path.relative_to(tree).as_posix()
            names = run(["git", "diff", "--name-only"], cwd=tree).splitlines()
            if names != [relative]:
                raise ValueError("Refusing to commit unexpected files.")
            run(["git", "add", "--", relative], cwd=tree)
            run(["git", "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                 "-c", "commit.gpgsign=false", "commit", "-m", f"chore(images): update {component} to {source_sha}"], cwd=tree)
            pushed = subprocess.run(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], cwd=tree, capture_output=True, text=True, timeout=120)
            if pushed.returncode == 0:
                head = run(["git", "rev-parse", "HEAD"], cwd=tree)
                output("manifest_sha", head)
                return head
        run(["git", "fetch", "origin", f"refs/heads/{branch}:{remote_ref}"], cwd=repo)
        if run(["git", "rev-parse", remote_ref], cwd=repo) == target_head:
            raise ValueError("Push denied without target advancement. Check branch rules/token rights; use a reviewed PR instead. Protection is never disabled.")
        print(f"Source branch advanced; revalidate on fresh HEAD (attempt {attempt + 1}/{attempts}).")
    raise ValueError("Target kept advancing; retry the workflow. No force push was attempted.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=["backend", "frontend"], required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--image", help="Defaults to validated configured ECR repository plus source SHA")
    parser.add_argument("--branch", required=True)
    parser.add_argument("--repository-fingerprint", help="Publisher receipt; workflow must supply this before writing Git")
    args = parser.parse_args(argv)
    try:
        values = config()
        if values.get("DEPLOY_BRANCH") != args.branch:
            raise ValueError("DEPLOY_BRANCH and target branch must agree.")
        from common import deployment_branch
        deployment_branch(values)
        if args.repository_fingerprint is not None:
            verify_repository_fingerprint(values, args.component, args.repository_fingerprint)
        image = args.image if args.image is not None else f"{repository(values, args.component)}:{args.source_sha}"
        if image_sha(values, args.component, image) != args.source_sha:
            raise ValueError("Image tag must match the validated source SHA.")
        write_manifest(args.component, args.source_sha, image, branch=args.branch)
    except (ValueError, OSError) as error:
        sys.exit(f"Manifest update failed: {error}")


if __name__ == "__main__":
    main()
