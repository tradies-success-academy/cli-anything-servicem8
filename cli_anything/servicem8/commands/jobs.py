"""jobs: list, get, find, create, set-status."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import UUID_RE, ServiceM8Error, check_uuid
from cli_anything.servicem8.commands.common import (
    JOB_FIELDS, confirm_option, fields_option, handled, readback, send, scan_info,
)
from cli_anything.servicem8.utils import output

LIST_COLUMNS = ("generated_job_id", "status", "date", "job_address", "job_description", "uuid")


@click.group("jobs")
def jobs_group():
    """Jobs (quotes, work orders, completed and unsuccessful jobs)."""


def _resolve_job(ref: str):
    """A job by uuid, or by the job number people actually say."""
    c = session.client()
    ref = (ref or "").strip()
    if UUID_RE.match(ref):
        return c.get_record("job", ref)
    if not ref or len(ref) > 40:
        raise ServiceM8Error(0, f"Give a job uuid or a job number, got {ref!r}")
    found = c.list_records("job", [("generated_job_id", "eq", ref), ("active", "eq", 1)], limit=5)
    if not found:
        raise ServiceM8Error(404, f"No job with number {ref}")
    if len(found) > 1:
        raise ServiceM8Error(0, f"More than one job has number {ref}; use its uuid")
    return found[0]


@jobs_group.command("list")
@click.option("--status", type=click.Choice(session.JOB_STATUSES), help="Only jobs at this stage.")
@click.option("--since", help="Only jobs changed after this date (YYYY-MM-DD).")
@click.option("--limit", type=click.IntRange(1, 5000), default=50, show_default=True)
@click.option("--include-deleted", is_flag=True, help="Include jobs deleted in ServiceM8 (active = 0).")
@fields_option
@handled
def list_jobs(status, since, limit, include_deleted, fields):
    """List jobs, newest changes last as ServiceM8 returns them."""
    conds = []
    if not include_deleted:
        conds.append(("active", "eq", 1))
    if status:
        conds.append(("status", "eq", status))
    if since:
        conds.append(("edit_date", "gt", session.check_date(since, "--since")))
    rows = session.client().list_records("job", conds, limit=limit)
    keep = None if fields == "all" else JOB_FIELDS
    output.emit_list(session.shape(rows, keep), LIST_COLUMNS)


@jobs_group.command("get")
@click.argument("job")
@fields_option
@handled
def get_job(job, fields):
    """One job, by uuid or job number."""
    rec = _resolve_job(job)
    output.emit_record(rec if fields == "all" else session.pick(rec, JOB_FIELDS))


@jobs_group.command("find")
@click.argument("text")
@click.option("--status", type=click.Choice(session.JOB_STATUSES))
@click.option("--limit", type=click.IntRange(1, 200), default=20, show_default=True)
@click.option("--scan", type=click.IntRange(100, 20000), default=3000, show_default=True,
              help="How many active jobs to look through. ServiceM8 has no text search, so this reads them.")
@fields_option
@handled
def find_jobs(text, status, limit, scan, fields):
    """Find jobs by words in the address, description, job number or customer name."""
    needle = text.strip().lower()
    if len(needle) < 2:
        raise ServiceM8Error(0, "Give at least two characters to search for")
    c = session.client()
    company_hits = set()
    companies_scanned = 0
    for r in c.iter_records("company", [("active", "eq", 1)], limit=scan):
        companies_scanned += 1
        if session.contains(r.get("name"), needle):
            company_hits.add(r.get("uuid"))
    conds = [("active", "eq", 1)]
    if status:
        conds.append(("status", "eq", status))
    hits = []
    scanned = 0
    for r in c.iter_records("job", conds, limit=scan):
        scanned += 1
        if (
            session.contains(r.get("job_address"), needle)
            or session.contains(r.get("job_description"), needle)
            or session.contains(r.get("generated_job_id"), needle)
            or r.get("company_uuid") in company_hits
        ):
            hits.append(r)
            if len(hits) >= limit:
                break
    keep = None if fields == "all" else JOB_FIELDS
    extra = scan_info(scanned, scan) if len(hits) < limit else {
        "scanned": scanned, "truncated": f"Stopped at {limit} matches. Raise --limit or search more narrowly."}
    if companies_scanned >= scan:
        extra["warning"] = (extra.get("warning", "") + f" Customer names were matched against the first {scan} customers only.").strip()
    extra["api_calls"] = c.calls
    output.emit_list(session.shape(hits, keep), LIST_COLUMNS, extra)


@jobs_group.command("create")
@click.option("--status", type=click.Choice(session.JOB_STATUSES), default="Quote", show_default=True)
@click.option("--customer", "company_uuid", help="The customer's uuid (from customers find).")
@click.option("--address", "job_address", help="The job address.")
@click.option("--description", "job_description", help="What the job is.")
@click.option("--date", "job_date", help="Job date, YYYY-MM-DD.")
@confirm_option
@handled
def create_job(status, company_uuid, job_address, job_description, job_date, confirm):
    """Create a job. Needs --confirm to send."""
    body = {"status": status}
    if company_uuid:
        body["company_uuid"] = check_uuid(company_uuid, "--customer")
    if job_address:
        if len(job_address) > 500:
            raise ServiceM8Error(0, "--address can be at most 500 characters")
        body["job_address"] = job_address
    if job_description:
        if len(job_description) > 10000:
            raise ServiceM8Error(0, "--description can be at most 10,000 characters")
        body["job_description"] = job_description
    if job_date:
        body["date"] = session.check_date(job_date, "--date")
    c = session.client()
    if company_uuid:
        c.get_record("company", body["company_uuid"])  # fail early on a wrong customer
    token = output.gate(confirm, f"create a {status} job", "POST", "/job.json", body)
    new_uuid = send(token, lambda: c.create("job", body))
    rec = readback(lambda: c.get_record("job", new_uuid), f"job {new_uuid}")
    if rec is not None:
        output.emit_ok(f"created job {rec.get('generated_job_id') or new_uuid}", session.pick(rec, JOB_FIELDS))


@jobs_group.command("set-status")
@click.argument("job")
@click.argument("status", type=click.Choice(session.JOB_STATUSES))
@confirm_option
@handled
def set_status(job, status, confirm):
    """Move a job to Quote, Work Order, Unsuccessful or Completed. Needs --confirm."""
    rec = _resolve_job(job)
    uuid = rec["uuid"]
    before = rec.get("status")
    if before == status:
        output.emit_ok(f"job {rec.get('generated_job_id')} is already {status}; nothing sent", {"uuid": uuid, "status": status})
        return
    body = {"status": status}
    token = output.gate(
        confirm,
        f"move job {rec.get('generated_job_id')} ({rec.get('job_address') or 'no address'}) from {before} to {status}",
        "POST", f"/job/{uuid}.json", body,
    )
    c = session.client()
    send(token, lambda: c.update("job", uuid, body))
    after = readback(lambda: c.get_record("job", uuid), f"the status change on job {rec.get('generated_job_id')}")
    if after is None:
        return
    if after.get("status") != status:
        raise ServiceM8Error(0, f"ServiceM8 accepted the change but the job still reads {after.get('status')!r}")
    # ServiceM8's docs do not promise that an update leaves other fields alone, so prove it.
    changed = [f for f in ("job_address", "job_description", "company_uuid") if (after.get(f) or "") != (rec.get(f) or "")]
    if changed:
        raise ServiceM8Error(
            0,
            "The status changed, but ServiceM8 also changed " + ", ".join(changed)
            + ". Tell the member straight away; the earlier values are in detail.",
            {f: rec.get(f) for f in changed},
        )
    output.emit_ok(f"job {after.get('generated_job_id')} moved from {before} to {status}", session.pick(after, JOB_FIELDS))
