"""CI-only Git writer: retry edits on fresh main; no force push or protection bypass."""
import argparse
from contextlib import contextmanager
import tempfile
from pathlib import Path
import subprocess
import sys

from common import ROOT, run, output, config, repository
from update_image import plan_update, write_update


@contextmanager
def latest_tree(repo=ROOT):
    run(["git", "fetch", "origin", "main"], cwd=repo)
    with tempfile.TemporaryDirectory(prefix="nt548-target-") as temp:
        path = Path(temp) / "tree"
        run(["git", "worktree", "add", "--detach", str(path), "origin/main"], cwd=repo)
        try:
            yield path
        finally:
            run(["git", "worktree", "remove", "--force", str(path)], cwd=repo)


def write_manifest(component, source_sha, image, *, repo=ROOT, attempts=3):
    for attempt in range(attempts):
        with latest_tree(repo) as tree:
            target_head = run(["git", "rev-parse", "HEAD"], cwd=tree)
            path, before, after = plan_update(tree, component, image, source_sha, allow_bootstrap=True)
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
            pushed = subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], cwd=tree, capture_output=True, text=True, timeout=120)
            if pushed.returncode == 0:
                head = run(["git", "rev-parse", "HEAD"], cwd=tree)
                output("manifest_sha", head)
                return head
        run(["git", "fetch", "origin", "main"], cwd=repo)
        if run(["git", "rev-parse", "origin/main"], cwd=repo) == target_head:
            raise ValueError("Push denied without target advancement. Check branch rules/token rights; use a reviewed PR instead. Protection is never disabled.")
        print(f"Target main advanced; revalidate on fresh HEAD (attempt {attempt + 1}/{attempts}).")
    raise ValueError("Target kept advancing; retry the workflow. No force push was attempted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=["backend", "frontend"], required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--image", help="Defaults to validated configured ECR repository plus source SHA")
    args = parser.parse_args()
    try:
        image = args.image or f"{repository(config(), args.component)}:{args.source_sha}"
        write_manifest(args.component, args.source_sha, image)
    except (ValueError, OSError) as error:
        sys.exit(f"Manifest update failed: {error}")
