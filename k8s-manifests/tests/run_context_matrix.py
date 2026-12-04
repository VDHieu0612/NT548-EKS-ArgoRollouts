"""Run both Python regression suites with synthetic runner contexts; no cloud I/O.

Local test harness only. Does not alter Actions environments or deployment guards.
"""
import argparse
from contextlib import ExitStack
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from github_fixture import CONTEXTS

ROOT = Path(__file__).resolve().parents[2]


def child():
    # Independent test modules intentionally run real Git against disposable local
    # repositories and real HTTP on loopback. All cloud boundaries must be mocks.
    real_popen, real_connect = subprocess.Popen, socket.create_connection

    def local_process(args, *a, **kw):
        executable = Path(str(args[0])).name.lower() if isinstance(args, (list, tuple)) else ""
        if executable not in {"git", "git.exe", Path(sys.executable).name.lower()} or kw.get("shell"):
            raise AssertionError("Regression attempted an unmocked external command")
        return real_popen(args, *a, **kw)

    def loopback_connect(address, *a, **kw):
        host = address[0]
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "localhost"
        if not local:
            raise AssertionError("Regression attempted an unmocked remote connection")
        return real_connect(address, *a, **kw)

    failed = False
    with ExitStack() as stack:
        stack.enter_context(patch.object(subprocess, "Popen", local_process))
        stack.enter_context(patch.object(socket, "create_connection", loopback_connect))
        for folder in ("k8s-manifests/tests", "monitoring/tests"):
            # Separate loaders avoid unittest top-level-dir state leaking between suites.
            suite = unittest.TestLoader().discover(str(ROOT / folder), pattern="test_*.py")
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            failed |= not result.wasSuccessful() or bool(result.skipped) or result.testsRun == 0
            print(json.dumps({"suite": folder, "tests": result.testsRun, "failures": len(result.failures),
                              "errors": len(result.errors), "skipped": len(result.skipped)}), flush=True)
    return int(failed)


def matrix(log_dir):
    log_dir = Path(log_dir).resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix="nt548-context-") as temp:
        for name, context in CONTEXTS.items():
            sandbox = Path(temp) / name
            sandbox.mkdir()
            environment = {key: value for key, value in os.environ.items()
                           if not key.startswith(("GITHUB_", "RUNNER_", "AWS_"))}
            environment.update(context)
            if context:
                environment.update(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="fixture/repo",
                                   GITHUB_WORKSPACE=str(ROOT), RUNNER_TEMP=str(sandbox))
            sentinels = []
            if context:
                for variable in ("GITHUB_OUTPUT", "GITHUB_ENV", "GITHUB_PATH", "GITHUB_STATE", "GITHUB_STEP_SUMMARY"):
                    target = sandbox / variable
                    target.write_bytes(b"untouched\n")
                    environment[variable] = str(target)
                    sentinels.append(target)
                event_path = sandbox / "event.json"
                event_path.write_text("{}", encoding="utf8")
                environment["GITHUB_EVENT_PATH"] = str(event_path)
            log = log_dir / (name + ".log")
            with log.open("w", encoding="utf8") as output:
                result = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--child"],
                                        env=environment, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                                        text=True, timeout=600)
            pristine = all(path.read_bytes() == b"untouched\n" for path in sentinels)
            passed = result.returncode == 0 and pristine
            print(f"{'PASS' if passed else 'FAIL'}: {name}; runner command files unchanged={pristine}; log={log}", flush=True)
            results.append({"context": name, "exit": result.returncode, "command_files_unchanged": pristine})
    (log_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    return int(any(result["exit"] or not result["command_files_unchanged"] for result in results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        sys.exit(child())
    # Keep logs for inspection, including a failing context; fixture command files
    # still live in matrix()'s automatically cleaned TemporaryDirectory.
    directory = args.log_dir or Path(tempfile.mkdtemp(prefix="nt548-context-logs-"))
    sys.exit(matrix(directory))
