"""Shared pieces for the command groups."""

from __future__ import annotations

import functools

import click

from cli_anything.servicem8.core.client import ServiceM8Error
from cli_anything.servicem8.utils import output

JOB_FIELDS = (
    "uuid", "generated_job_id", "status", "date", "job_address", "job_description",
    "company_uuid", "quote_date", "quote_sent", "quote_sent_stamp", "work_order_date",
    "completion_date", "total_invoice_amount", "active", "edit_date",
)
COMPANY_FIELDS = ("uuid", "name", "address", "abn_number", "active", "edit_date")
CONTACT_FIELDS = ("uuid", "company_uuid", "first", "last", "phone", "mobile", "email", "type", "is_primary_contact")
NOTE_FIELDS = ("uuid", "related_object", "related_object_uuid", "note", "create_date", "action_required", "active")
TASK_FIELDS = (
    "uuid", "name", "due_date", "task_details", "related_object", "related_object_uuid",
    "assigned_to_staff_uuid", "task_complete", "completed_timestamp", "create_date", "active",
)
ACTIVITY_FIELDS = ("uuid", "job_uuid", "staff_uuid", "start_date", "end_date", "activity_was_scheduled", "active")
STAFF_FIELDS = ("uuid", "first", "last", "email", "mobile", "job_title", "active")


def handled(fn):
    """Turn a ServiceM8Error into a clean error and exit code 1."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ServiceM8Error as e:
            output.fail(e.message, e.status, e.detail)

    return wrapper


fields_option = click.option(
    "--fields",
    type=click.Choice(["default", "all"]),
    default="default",
    show_default=True,
    help="default: the useful columns. all: every field ServiceM8 returns.",
)

confirm_option = click.option(
    "--confirm",
    "confirm",
    metavar="TOKEN",
    default=None,
    help="Send the change. Run once without it first: the preview prints the token to use here.",
)


def send(token: str, fn):
    """Send a confirmed write. Its token is spent once the write may have reached ServiceM8,
    so the same confirmed command cannot send it twice; a refusal (nothing saved) keeps it."""
    try:
        result = fn()
    except ServiceM8Error as e:
        if e.maybe_saved:
            output.mark_token_used(token)
        raise
    output.mark_token_used(token)
    return result


def readback(fn, what: str):
    """Read a just-written record back. If the read fails, the write still happened,
    so say so plainly instead of an error that would invite a duplicate."""
    try:
        return fn()
    except ServiceM8Error as e:
        output.emit_ok(
            f"{what} was saved, but reading it back failed ({e.message}). Do not run the write again; check it in ServiceM8."
        )
        return None


def scan_info(scanned: int, scan: int) -> dict:
    """Say when a search stopped at its --scan cap, so a short list is never mistaken for a full one."""
    info = {"scanned": scanned, "scan_capped": scanned >= scan}
    if info["scan_capped"]:
        info["warning"] = f"Stopped after reading {scanned} records; there may be more. Re-run with a larger --scan."
    return info


def blank_date(value) -> bool:
    return not value or str(value).startswith("0000")


def is_one(value) -> bool:
    return str(value).strip() == "1"
