"""Synthetic Actions context for tests only; never changes a workflow environment."""
from contextlib import ExitStack, contextmanager
import os
from unittest.mock import patch


CONTEXTS = {
    "local": {},
    "feature_push": {"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/feat/fixture",
                     "GITHUB_REF_NAME": "feat/fixture"},
    "main_push": {"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main", "GITHUB_REF_NAME": "main"},
    "pull_request": {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/42/merge",
                     "GITHUB_REF_NAME": "42/merge", "GITHUB_HEAD_REF": "feat/fixture", "GITHUB_BASE_REF": "main"},
    "workflow_dispatch": {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
                          "GITHUB_REF_NAME": "main"},
}


@contextmanager
def github_environment(context="main_push", **overrides):
    # Retain PATH/TEMP and OS settings needed by Git/local HTTP fixtures. Strip all
    # runner context and command-file paths, including GITHUB_OUTPUT/GITHUB_ENV.
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(("GITHUB_", "RUNNER_"))}
    environment.update(CONTEXTS[context])
    environment.update(overrides)
    with patch.dict(os.environ, environment, clear=True):
        yield


def isolate_github(test_case):
    """Register cleanup before entering, including on Python 3.10."""
    stack = ExitStack()
    test_case.addCleanup(stack.close)
    stack.enter_context(github_environment())
