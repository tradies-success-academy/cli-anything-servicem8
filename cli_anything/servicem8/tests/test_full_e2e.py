"""End-to-end tests against a REAL ServiceM8 account, through the installed command.

They write to the account, so they only run when all three are set:

    SERVICEM8_API_KEY=<a key for a TRIAL account, never a member's live business>
    SERVICEM8_E2E=1
    SERVICEM8_E2E_TRIAL_ACCOUNT=yes

The job they create is deleted at the end (ServiceM8 sets active = 0).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

LIVE = (
    os.environ.get("SERVICEM8_E2E") == "1"
    and os.environ.get("SERVICEM8_E2E_TRIAL_ACCOUNT") == "yes"
    and bool(os.environ.get("SERVICEM8_API_KEY"))
)
pytestmark = pytest.mark.skipif(not LIVE, reason="live ServiceM8 trial account not configured")


def _resolve_cli():
    exe = shutil.which("cli-anything-servicem8")
    if exe:
        return [exe]
    return [sys.executable, "-m", "cli_anything.servicem8"]


def sm8(*args, ok=(0,)):
    res = subprocess.run(_resolve_cli() + ["--json", *args], capture_output=True, text=True, timeout=300)
    assert res.returncode in ok, f"{args} -> {res.returncode}\n{res.stdout}\n{res.stderr}"
    return json.loads(res.stdout or res.stderr)


def write(*args):
    """Preview, then confirm with the preview's token: the only way a write can be sent."""
    dry = sm8(*args, ok=(3,))
    assert dry["dry_run"] is True and dry["would_send"]["body"]
    return sm8(*args, "--confirm", dry["confirm_token"])


@pytest.fixture(scope="module")
def job():
    out = write("jobs", "create", "--address", "1 Test St, E2E", "--description", "cli-anything-servicem8 e2e")
    uuid = out["data"]["uuid"]
    print(f"\ncreated test job {out['data'].get('generated_job_id')} {uuid}")
    yield out["data"]
    from cli_anything.servicem8.core.client import ServiceM8Client
    ServiceM8Client(os.environ["SERVICEM8_API_KEY"]).request("DELETE", f"/job/{uuid}.json")


def test_auth_check():
    assert sm8("auth", "check")["ok"] is True


def test_reads_return_lists():
    for args in (("jobs", "list", "--limit", "5"), ("customers", "list", "--limit", "5"),
                 ("quotes", "list", "--limit", "5"), ("staff", "list"), ("bookings", "list"),
                 ("tasks", "list", "--open", "--limit", "5")):
        out = sm8(*args)
        assert out["ok"] is True and isinstance(out["data"], list), args


def test_created_job_is_findable(job):
    out = sm8("jobs", "get", job["generated_job_id"])
    assert out["data"]["uuid"] == job["uuid"]
    out = sm8("jobs", "find", "cli-anything-servicem8 e2e")
    assert any(r["uuid"] == job["uuid"] for r in out["data"])


def test_note_round_trip(job):
    out = write("notes", "add", job["uuid"], "--text", "e2e note, O'Brien's")
    assert out["data"]["note"] == "e2e note, O'Brien's"
    listed = sm8("notes", "list", job["uuid"])
    assert any(n["note"] == "e2e note, O'Brien's" for n in listed["data"])


def test_single_quote_in_a_filter_value_is_accepted(job):
    # Proves ServiceM8 honours doubled single quotes: an apostrophe in a $filter value is a clean
    # "no such job", not a 400 for a broken filter.
    out = sm8("jobs", "get", "O'Brien", ok=(1,))
    assert "No job with number" in out["error"]["message"], out


def test_task_round_trip(job):
    out = write("tasks", "add", job["uuid"], "--name", "e2e task", "--due", "2030-01-01")
    assert out["data"]["name"] == "e2e task"
    listed = sm8("tasks", "list", "--job", job["uuid"], "--open")
    assert any(t["name"] == "e2e task" for t in listed["data"])


def test_status_change_keeps_other_fields(job):
    out = write("jobs", "set-status", job["uuid"], "Work Order")
    assert out["data"]["status"] == "Work Order"
    assert out["data"]["job_address"] == "1 Test St, E2E"
