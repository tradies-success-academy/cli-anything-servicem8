"""tasks: list and add follow-up tasks."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import ServiceM8Error, check_uuid
from cli_anything.servicem8.commands.common import (
    TASK_FIELDS, blank_date, confirm_option, fields_option, handled, is_one, readback, send, scan_info,
)
from cli_anything.servicem8.commands.jobs import _resolve_job
from cli_anything.servicem8.utils import output

LIST_COLUMNS = ("due_date", "name", "task_complete", "related_object_uuid", "uuid")


@click.group("tasks")
def tasks_group():
    """Tasks (follow-ups), on a job or across the business."""


@tasks_group.command("list")
@click.option("--job", help="Only tasks on this job (uuid or job number).")
@click.option("--open", "only_open", is_flag=True, help="Only tasks not done yet.")
@click.option("--overdue", is_flag=True, help="Only open tasks past their due date.")
@click.option("--limit", type=click.IntRange(1, 1000), default=50, show_default=True)
@click.option("--scan", type=click.IntRange(100, 20000), default=3000, show_default=True)
@fields_option
@handled
def list_tasks(job, only_open, overdue, limit, scan, fields):
    """List tasks, earliest due first."""
    conds = [("active", "eq", 1)]
    extra = {}
    if job:
        rec = _resolve_job(job)
        conds.append(("related_object_uuid", "eq", rec["uuid"]))
        extra["job"] = rec.get("generated_job_id")
    today = session.today().isoformat()
    rows = []
    scanned = 0
    for r in session.client().iter_records("task", conds, limit=scan):
        scanned += 1
        done = is_one(r.get("task_complete"))
        if (only_open or overdue) and done:
            continue
        due = (r.get("due_date") or "")[:10]
        if overdue and (blank_date(due) or due >= today):
            continue
        rows.append(r)
    rows.sort(key=lambda r: "9999" if blank_date(r.get("due_date")) else r["due_date"][:10])
    extra.update(scan_info(scanned, scan))
    extra["matched"] = len(rows)
    if len(rows) > limit:
        extra["truncated"] = f"Showing {limit} of {len(rows)}. Raise --limit to see more."
    output.emit_list(session.shape(rows[:limit], None if fields == "all" else TASK_FIELDS), LIST_COLUMNS, extra)


@tasks_group.command("add")
@click.argument("job")
@click.option("--name", required=True, help="What needs doing.")
@click.option("--due", help="Due date, YYYY-MM-DD.")
@click.option("--details", help="More detail.")
@click.option("--assign", "staff_uuid", help="Staff uuid to give it to (from staff list).")
@confirm_option
@handled
def add_task(job, name, due, details, staff_uuid, confirm):
    """Add a task to a job. Needs --confirm to send."""
    name = name.strip()
    if not name or len(name) > 250:
        raise ServiceM8Error(0, "--name must be 1 to 250 characters")
    rec = _resolve_job(job)
    body = {"related_object": "job", "related_object_uuid": rec["uuid"], "name": name}
    if due:
        body["due_date"] = session.check_date(due, "--due")
    if details:
        if len(details) > 5000:
            raise ServiceM8Error(0, "--details can be at most 5,000 characters")
        body["task_details"] = details
    c = session.client()
    if staff_uuid:
        body["assigned_to_staff_uuid"] = check_uuid(staff_uuid, "--assign")
        c.get_record("staff", body["assigned_to_staff_uuid"])
    token = output.gate(
        confirm,
        f"add task '{name}' to job {rec.get('generated_job_id')} ({rec.get('job_address') or 'no address'})",
        "POST", "/task.json", body,
    )
    new_uuid = send(token, lambda: c.create("task", body))
    back = readback(lambda: c.get_record("task", new_uuid), f"task {new_uuid}")
    if back is None:
        return
    output.emit_ok(f"task added to job {rec.get('generated_job_id')}", session.pick(back, TASK_FIELDS))
