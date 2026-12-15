"""bookings and staff: who is booked where."""

from __future__ import annotations

import datetime as _dt

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import ServiceM8Error, check_uuid
from cli_anything.servicem8.commands.common import (
    ACTIVITY_FIELDS, STAFF_FIELDS, fields_option, handled, is_one, scan_info,
)
from cli_anything.servicem8.utils import output

SCAN = 20000

LIST_COLUMNS = ("start_date", "end_date", "staff_uuid", "job_number", "job_address", "job_uuid")


@click.group("bookings")
def bookings_group():
    """Scheduled bookings (ServiceM8 JobActivity with activity_was_scheduled = 1)."""


@bookings_group.command("list")
@click.option("--from", "date_from", help="First day, YYYY-MM-DD. Default today.")
@click.option("--to", "date_to", help="Last day, YYYY-MM-DD, included. Default: a 7-day week from the first day.")
@click.option("--staff", "staff_uuid", help="Only this staff member's bookings (uuid).")
@click.option("--with-jobs/--no-jobs", default=True, show_default=True,
              help="Add each booking's job number and address (one extra call per job, at most 50).")
@click.option("--limit", type=click.IntRange(1, 2000), default=200, show_default=True)
@fields_option
@handled
def list_bookings(date_from, date_to, staff_uuid, with_jobs, limit, fields):
    """Bookings between two dates, in time order."""
    start = _dt.date.fromisoformat(session.check_date(date_from, "--from")) if date_from else session.today()
    end = _dt.date.fromisoformat(session.check_date(date_to, "--to")) if date_to else start + _dt.timedelta(days=6)
    if end < start:
        raise ServiceM8Error(0, "--to is before --from")
    if (end - start).days > 92:
        raise ServiceM8Error(0, "Ask for at most 92 days at a time")
    conds = [
        ("active", "eq", 1),
        ("start_date", "gt", (start - _dt.timedelta(days=1)).isoformat() + " 23:59:59"),
        ("start_date", "lt", (end + _dt.timedelta(days=1)).isoformat() + " 00:00:00"),
    ]
    if staff_uuid:
        conds.append(("staff_uuid", "eq", check_uuid(staff_uuid, "--staff")))
    c = session.client()
    scanned = 0
    rows = []
    for r in c.iter_records("jobactivity", conds, limit=SCAN):
        scanned += 1
        if is_one(r.get("activity_was_scheduled")):
            rows.append(r)
    rows.sort(key=lambda r: r.get("start_date") or "")
    matched = len(rows)
    rows = rows[:limit]
    shaped = session.shape(rows, None if fields == "all" else ACTIVITY_FIELDS)
    extra = {"from": start.isoformat(), "to": end.isoformat(), "matched": matched}
    if matched > limit:
        extra["truncated"] = f"Showing {limit} of {matched}. Raise --limit to see more."
    if with_jobs:
        cache = {}
        unresolved = 0
        for r in shaped:
            ju = r.get("job_uuid")
            if not ju:
                continue
            if ju not in cache and len(cache) < 50:
                try:
                    j = c.get_record("job", ju)
                    cache[ju] = (j.get("generated_job_id"), j.get("job_address"))
                except ServiceM8Error as e:
                    if e.status != 404:
                        raise
                    cache[ju] = (None, None)
            if ju not in cache:
                unresolved += 1
            r["job_number"], r["job_address"] = cache.get(ju, (None, None))
        if unresolved:
            extra["jobs_not_looked_up"] = unresolved
    if scanned >= SCAN:
        extra.update(scan_info(scanned, SCAN))
    output.emit_list(shaped, LIST_COLUMNS, extra)


@click.group("staff")
def staff_group():
    """Staff members."""


@staff_group.command("list")
@click.option("--limit", type=click.IntRange(1, 1000), default=200, show_default=True)
@fields_option
@handled
def list_staff(limit, fields):
    """Active staff, with the uuid to use in --assign and --staff."""
    rows = session.client().list_records("staff", [("active", "eq", 1)], limit=limit)
    output.emit_list(session.shape(rows, None if fields == "all" else STAFF_FIELDS), ("first", "last", "email", "mobile", "uuid"))
