"""Shared disposable Git repositories for writer/helper/CLI tests; file remotes only."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import git_writer
from common import FILES, ROOT, repository_fingerprint
from github_fixture import isolate_github
from manifest_fixture import cfg, manifest_tree


class WriterFixture(unittest.TestCase):
    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), "-c", "commit.gpgsign=false",
            "-c", f"core.hooksPath={self.base / 'no-hooks'}", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args], text=True, stderr=subprocess.PIPE).strip()

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "--quiet", "-m", "Fixture")
        return self.git(repo, "rev-parse", "HEAD")

    def setUp(self):
        isolate_github(self)
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-writer-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        # Strip ambient credentials/config; no Git transport outside temporary file remotes.
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("AWS_", "GIT_CONFIG_"))}
        environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                           GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="2",
                           GIT_CONFIG_KEY_0="protocol.allow", GIT_CONFIG_VALUE_0="never",
                           GIT_CONFIG_KEY_1="protocol.file.allow", GIT_CONFIG_VALUE_1="always")
        ambient = patch.dict(os.environ, environment, clear=True)
        ambient.start()
        self.addCleanup(ambient.stop)
        self.repo = self.base / "source"
        self.repo.mkdir()
        self.git(self.repo, "init", "--quiet", "--template=")
        self.git(self.repo, "branch", "-M", "main")
        self.git(self.repo, "config", "core.autocrlf", "false")
        self.git(self.repo, "config", "core.hooksPath", str(self.base / "no-hooks"))
        sources = list((ROOT / "k8s-manifests/scripts").glob("*.py"))
        sources += [ROOT / "k8s-manifests/tests" / name for name in ("yaml_utils.py", "update_image.py")]
        for source in sources:
            target = self.repo / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        for component in ("backend", "frontend"):
            path = self.repo / f"app/{component}/source.js"
            path.parent.mkdir(parents=True)
            path.write_text("v1", encoding="utf8")
            shutil.copyfile(ROOT / f"app/{component}/Dockerfile", path.parent / "Dockerfile")
        self.old = self.commit(self.repo)
        images = {f"{component.upper()}_IMAGE": self.image(component, self.old) for component in ("backend", "frontend")}
        with manifest_tree(images, state="post-bootstrap") as tree:
            for relative in FILES:
                target = self.repo / "k8s-manifests" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tree / "k8s-manifests" / relative, target)
        self.commit(self.repo)
        (self.repo / "app/backend/source.js").write_text("v2", encoding="utf8")
        self.sha = self.commit(self.repo)
        self.remote = self.base / "origin.git"
        self.git(self.repo, "clone", "--bare", str(self.repo), str(self.remote))
        self.git(self.repo, "remote", "add", "origin", str(self.remote))
        self.peer = self.base / "peer"
        self.git(self.repo, "clone", str(self.remote), str(self.peer))

    @staticmethod
    def image(component, sha):
        return f"123456789012.dkr.ecr.us-east-1.amazonaws.com/nt548/{component}:{sha}"

    def write(self):
        return git_writer.write_manifest("backend", self.sha, self.image("backend", self.sha), repo=self.repo, branch="main")

    def cli(self, component="backend", *, image=None, explicit=False, receipt=None, repo=None):
        repo = repo or self.repo
        self.assertEqual(Path(self.git(repo, "remote", "get-url", "origin")).resolve(), self.remote.resolve())
        output = self.base / f"{component}-output.txt"
        values = cfg()
        environment = {**os.environ, **{key: values[key] for key in ("AWS_ACCOUNT_ID", "AWS_REGION", "DEPLOY_BRANCH")},
                       "GITHUB_OUTPUT": str(output)}
        args = [sys.executable, "-B", str(repo / "k8s-manifests/scripts/git_writer.py"),
                "--component", component, "--source-sha", self.sha, "--branch", "main",
                "--repository-fingerprint", repository_fingerprint(values, component) if receipt is None else receipt]
        if explicit:
            args += ["--image", image]
        return subprocess.run(args, cwd=repo, env=environment, capture_output=True, text=True, timeout=90), output
