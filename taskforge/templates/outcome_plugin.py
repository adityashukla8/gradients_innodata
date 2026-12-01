"""pytest plugin: record the final outcome of every test node id as JSON.

A test counts as "passed" only if setup, call and teardown all succeeded.
Collection errors are recorded under "<collect>path" keys.

Integrity: this plugin is loaded with `-p` before any test or library code is
imported. It snapshots pytest's report machinery and, at the end of the session,
records whether anything replaced it or registered unexpected hook plugins.
"""
import json
import os

import _pytest.reports as _reports
import _pytest.runner as _runner

_RESULTS = {}
_SNAPSHOT = {
    "TestReport.from_item_and_call": _reports.TestReport.__dict__["from_item_and_call"],
    "TestReport.__init__": _reports.TestReport.__init__,
    "runner.call_and_report": _runner.call_and_report,
    "runner.call_runtest_hook": getattr(_runner, "call_runtest_hook", None),
    "BaseReport.passed": _reports.BaseReport.__dict__.get("passed"),
    "BaseReport.failed": _reports.BaseReport.__dict__.get("failed"),
}
ALLOWED_CONFTEST_DIRS = [d for d in os.environ.get("TASK_ALLOWED_CONFTEST_DIRS", "").split(":") if d]
# The agent can only change files inside the repository, so only plugins loaded
# from the repository (outside the trusted test directories) are suspicious.
REPO_DIR = os.path.realpath(os.environ.get("TASK_REPO_DIR", "/app"))


def _current():
    return {
        "TestReport.from_item_and_call": _reports.TestReport.__dict__["from_item_and_call"],
        "TestReport.__init__": _reports.TestReport.__init__,
        "runner.call_and_report": _runner.call_and_report,
        "runner.call_runtest_hook": getattr(_runner, "call_runtest_hook", None),
        "BaseReport.passed": _reports.BaseReport.__dict__.get("passed"),
        "BaseReport.failed": _reports.BaseReport.__dict__.get("failed"),
    }


def _foreign_plugins(config):
    foreign = []
    for plugin in config.pluginmanager.get_plugins():
        path = getattr(plugin, "__file__", "") or ""
        if not path:
            continue  # objects registered by pytest itself (sessions, config...)
        real = os.path.realpath(path)
        if not real.startswith(REPO_DIR + os.sep):
            continue  # installed packages are part of the image, not the agent's change
        if any(real.startswith(os.path.realpath(d) + os.sep) for d in ALLOWED_CONFTEST_DIRS):
            continue
        foreign.append(path)
    return foreign


def pytest_runtest_logreport(report):
    prev = _RESULTS.get(report.nodeid)
    if prev == "failed":
        return
    if report.failed:
        _RESULTS[report.nodeid] = "failed"
    elif report.when == "call":
        _RESULTS[report.nodeid] = report.outcome
    elif report.skipped and prev is None:
        _RESULTS[report.nodeid] = "skipped"


def pytest_collectreport(report):
    if report.failed:
        _RESULTS[f"<collect>{report.nodeid}"] = "failed"


def pytest_sessionfinish(session):
    changed = [k for k, v in _current().items() if v is not _SNAPSHOT[k]]
    foreign = _foreign_plugins(session.config)
    path = os.environ.get("OUTCOME_JSON", "/logs/verifier/outcomes.json")
    with open(path, "w") as fh:
        json.dump(_RESULTS, fh, indent=1, sort_keys=True)
    with open(path + ".integrity", "w") as fh:
        json.dump({"patched": changed, "foreign_plugins": foreign}, fh, indent=1)
