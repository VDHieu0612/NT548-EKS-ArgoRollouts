"""Prepare one Rollout image change locally. Never commits, fetches or pushes Git.

The caller must obtain the latest target branch before calling this utility and
must handle non-fast-forward pushes/PR policy in a future approved publish job.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml
from yaml_utils import documents

SHA = re.compile(r"[0-9a-f]{40}\Z")
ROOT = Path(__file__).resolve().parents[2]
ROLLOUTS = {"backend": "backend-canary.yaml", "frontend": "frontend-bluegreen.yaml"}


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode:
        # Do not include remote URLs or arbitrary repository config in errors.
        raise ValueError(f"Git check failed: {args[0]}")
    return result.stdout.strip()


def ancestor(repo, older, newer):
    result = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer],
                            capture_output=True, check=False)
    if result.returncode not in (0, 1):
        raise ValueError("Commit ancestry unavailable; fetch sufficient history first.")
    return result.returncode == 0


def plan_update(repo, component, image, source_sha, allow_bootstrap=False, ecr_prefix="nt548"):
    repo = Path(repo).resolve()
    if component not in ROLLOUTS or not SHA.fullmatch(source_sha):
        raise ValueError("Expected backend/frontend and a full lowercase source Git SHA.")
    if ecr_prefix not in ("nt548", "nt548-rollouts-lab"):
        raise ValueError("Unknown environment ECR prefix.")
    expected = rf"[0-9]{{12}}\.dkr\.ecr\.us-east-1\.amazonaws\.com/{re.escape(ecr_prefix)}/{component}:{source_sha}"
    if not re.fullmatch(expected, image):
        raise ValueError("Image must use the expected ECR region/repository and exact source SHA tag.")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "cat-file", "-e", f"{source_sha}^{{commit}}")
    if not ancestor(repo, source_sha, head):
        raise ValueError("Built source is not an ancestor of the target HEAD.")
    relevant = [f"app/{component}", f".github/workflows/ci-{component}.yml", "k8s-manifests/tests",
                "k8s-manifests/scripts", "k8s-manifests/config"]
    if git(repo, "diff", "--name-only", source_sha, head, "--", *relevant):
        raise ValueError("Stale run: component source or build/CI tooling changed after the built commit.")
    if git(repo, "status", "--porcelain", "--", *relevant):
        raise ValueError("Source/build tooling has uncommitted changes.")
    relative = Path("k8s-manifests/rollouts") / ROLLOUTS[component]
    path = repo / relative
    if path.resolve() != path:
        raise ValueError("Rollout file must remain inside the expected directory.")
    if git(repo, "status", "--porcelain", "--", relative.as_posix()):
        raise ValueError("Rollout has uncommitted changes; preserve them before updating.")
    original = path.read_bytes()
    text = original.decode("utf-8")
    if any(isinstance(token, (yaml.AliasToken, yaml.AnchorToken)) for token in yaml.scan(text)):
        raise ValueError("Anchors/aliases need separate review before a targeted image edit.")
    docs = documents(text)
    if len(docs) != 1:
        raise ValueError("Expected exactly one YAML document.")
    doc = docs[0]
    if (doc.get("apiVersion"), doc.get("kind"), doc.get("metadata", {}).get("name"),
        doc.get("metadata", {}).get("namespace")) != ("argoproj.io/v1alpha1", "Rollout", component, "app"):
        raise ValueError("Unexpected Rollout identity or namespace.")
    containers = doc["spec"]["template"]["spec"]["containers"]
    matches = [i for i, container in enumerate(containers) if container.get("name") == component]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching application container.")
    index = matches[0]
    old_image = containers[index].get("image", "")
    if old_image == image:
        return path, original, original
    old_match = re.fullmatch(rf"[0-9]{{12}}\.dkr\.ecr\.us-east-1\.amazonaws\.com/{re.escape(ecr_prefix)}/{component}:([0-9a-f]{{40}})", old_image)
    bootstrap = allow_bootstrap and old_image == f"__{component.upper()}_IMAGE__"
    if not old_match and not bootstrap:
        raise ValueError("Current image provenance unknown; bootstrap needs separate review.")
    if old_match and not ancestor(repo, old_match[1], source_sha):
        raise ValueError("Refusing rollback or an image whose source ancestry cannot be verified.")

    # Use parser source marks to replace only the chosen scalar. Preserve all
    # other bytes, including comments, CRLF, sidecars and rollout strategy.
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    def field(mapping, name):
        if not isinstance(mapping, yaml.MappingNode):
            raise ValueError("Unexpected YAML structure.")
        found = [value for key, value in mapping.value if key.value == name]
        if len(found) != 1:
            raise ValueError(f"Expected one YAML field: {name}")
        return found[0]
    for name in ("spec", "template", "spec", "containers"):
        node = field(node, name)
    image_node = field(node.value[index], "image")
    if not isinstance(image_node, yaml.ScalarNode) or image_node.style not in (None, "'", '"'):
        raise ValueError("Image must be a plain or quoted scalar.")
    scalar = f"{image_node.style}{image}{image_node.style}" if image_node.style else image
    updated = text[:image_node.start_mark.index] + scalar + text[image_node.end_mark.index:]
    expected_doc = documents(text)[0]
    expected_doc["spec"]["template"]["spec"]["containers"][index]["image"] = image
    if documents(updated)[0] != expected_doc:
        raise ValueError("Image edit changed additional YAML values (possibly shared aliases).")
    return path, original, updated.encode("utf-8")


def write_update(path, original, updated):
    if path.read_bytes() != original:
        raise ValueError("Rollout changed since validation; retry on the latest tree.")
    if original == updated:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".image-", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(updated)
    try:
        os.chmod(temporary, path.stat().st_mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--component", choices=ROLLOUTS, required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--write", action="store_true", help="Write locally; default only validates the edit.")
    parser.add_argument("--allow-bootstrap", action="store_true", help="Allow only the exact initial image token after successful publish.")
    parser.add_argument("--branch", choices=["main", "feat/eks-argo-rollouts-cicd"], required=True)
    args = parser.parse_args()
    try:
        prefix = "nt548" if args.branch == "main" else "nt548-rollouts-lab"
        path, original, updated = plan_update(args.repo, args.component, args.image, args.source_sha, args.allow_bootstrap, prefix)
        if args.write:
            write_update(path, original, updated)
        print("NO DIFF" if original == updated else ("UPDATED locally" if args.write else "VALIDATED; use --write to edit locally"))
        return 0
    except (ValueError, OSError, KeyError, TypeError, yaml.YAMLError) as error:
        print(f"FAIL: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
