"""pytest plugin: record the final outcome of every test node id as JSON.

A test counts as "passed" only if setup, call and teardown all succeeded.
Collection errors are recorded under "<collect>path" keys.
"""
import json
import os

_RESULTS = {}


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
    path = os.environ.get("OUTCOME_JSON", "/logs/verifier/outcomes.json")
    with open(path, "w") as fh:
        json.dump(_RESULTS, fh, indent=1, sort_keys=True)
