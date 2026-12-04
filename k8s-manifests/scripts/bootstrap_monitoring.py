"""Provisioner-owned Monitoring bootstrap. Default only renders locally."""
import argparse
import sys

import yaml
from common import config
from monitoring_runtime import monitoring_documents


def bootstrap(kube, docs, apply=False):
    # Validate the whole set before changing any object. Namespace/CRDs belong to Add-ons.
    for doc in docs:
        kube("apply", "--dry-run=server", "--field-manager=nt548-monitoring-bootstrap", "-f", "-",
             data=yaml.safe_dump(doc, sort_keys=False))
    if apply:
        for doc in docs:
            kube("apply", "--field-manager=nt548-monitoring-bootstrap", "-f", "-",
                 data=yaml.safe_dump(doc, sort_keys=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server-dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        docs = monitoring_documents()
        if not (args.apply or args.server_dry_run):
            print(yaml.safe_dump_all(docs, sort_keys=False), end="")
        else:
            from cloud import cluster
            values = config(args.config)
            values.setdefault("DEPLOY_BRANCH", "main")
            with cluster(values) as kube:
                bootstrap(kube, docs, apply=args.apply)
            print("Monitoring bootstrap " + ("applied" if args.apply else "server dry-run passed") + "; application resources and IAM were not changed.")
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Monitoring bootstrap failed: {error}")
