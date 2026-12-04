"""Validate/test a source-only scratch copy. Never load real backend, tfvars or state."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def check(root=ROOT, cache=None):
    root = Path(root)
    subprocess.run(["terraform", "fmt", "-check", "-recursive", str(root / "terraform")], check=True)
    with tempfile.TemporaryDirectory(prefix="nt548-dev-validate-") as temp:
        scratch = Path(temp)
        for source in (root / "terraform").rglob("*"):
            if ".terraform" in source.parts or not source.is_file():
                continue
            if source.suffix != ".tf" and not source.name.endswith(".tftest.hcl") and source.name != ".terraform.lock.hcl":
                continue
            target = scratch / source.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        shutil.copytree(root / "k8s-manifests/access", scratch / "k8s-manifests/access")
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("AWS_", "TF_VAR_", "TF_CLI_ARGS"))
                       and key not in ("TF_DATA_DIR", "TF_WORKSPACE", "TF_CLI_CONFIG_FILE")}
        environment.update(AWS_EC2_METADATA_DISABLED="true", CHECKPOINT_DISABLE="1", TF_IN_AUTOMATION="true")
        if cache:
            environment["TF_PLUGIN_CACHE_DIR"] = str(Path(cache).resolve())
        for name in ("core", "addons"):
            directory = scratch / "terraform/environments/dev" / name
            for args in (["init", "-backend=false", "-input=false", "-lockfile=readonly", "-no-color"], ["validate", "-no-color"]):
                subprocess.run(["terraform", f"-chdir={directory}", *args], env=environment, check=True)
            if name == "core":
                subprocess.run(["terraform", f"-chdir={directory}", "test", "-no-color"], env=environment, check=True)
    print("PASS: both dev roots validated; mocked Terraform plans tested without AWS/state access.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin-cache")
    args = parser.parse_args()
    check(cache=args.plugin_cache)
