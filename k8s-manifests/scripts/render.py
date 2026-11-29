"""Render a complete environment locally; no AWS calls. Never apply tokenized source files."""
import argparse
from pathlib import Path
import re

import yaml
from common import ROOT, FILES, config, documents, image_sha, registry


def render(cfg, root=ROOT):
    registry(cfg)
    result = {}
    for relative in FILES:
        docs = documents((Path(root) / "k8s-manifests" / relative).read_text(encoding="utf8"))
        for doc in docs:
            if doc["kind"] == "Rollout":
                component = doc["metadata"]["name"]
                container = next(c for c in doc["spec"]["template"]["spec"]["containers"] if c["name"] == component)
                # The committed image is authoritative; env is used only for the bootstrap token.
                if container["image"] == f"__{component.upper()}_IMAGE__":
                    container["image"] = cfg.get(f"{component.upper()}_IMAGE", "")
                sha = image_sha(cfg, component, container["image"])
                if component == "backend":
                    for entry in container["env"]:
                        if entry["name"] == "APP_VERSION":
                            entry["value"] = sha
                        if entry["name"] == "MONGODB_URI":
                            uri = cfg.get("MONGODB_URI") or "mongodb://mongodb:27017/wanderlust"
                            if uri != "mongodb://mongodb:27017/wanderlust":
                                raise ValueError("This demo deployment only accepts its internal unauthenticated MongoDB URI; auth requires a Secret-based design.")
                            entry["value"] = uri
        text = yaml.safe_dump_all(docs, sort_keys=False)
        if re.search(r"__[A-Z_]+__", text):
            raise ValueError(f"Unresolved deployment token in {relative}.")
        result[relative] = text
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        rendered = render(config(args.config))  # Validate everything before writing.
        for relative, text in rendered.items():
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf8")
        print("Rendered six manifest files; no AWS/Kubernetes calls were made.")
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"Render failed: {error}\n")


if __name__ == "__main__":
    main()
