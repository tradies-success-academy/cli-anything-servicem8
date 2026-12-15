"""notes: read and add notes on a job."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import ServiceM8Error
from cli_anything.servicem8.commands.common import NOTE_FIELDS, confirm_option, fields_option, handled, readback, send
from cli_anything.servicem8.commands.jobs import _resolve_job
from cli_anything.servicem8.utils import output

LIST_COLUMNS = ("create_date", "note", "uuid")
MAX_NOTE = 5000


@click.group("notes")
def notes_group():
    """Notes on a job."""


@notes_group.command("list")
@click.argument("job")
@click.option("--limit", type=click.IntRange(1, 1000), default=50, show_default=True)
@fields_option
@handled
def list_notes(job, limit, fields):
    """Notes on one job (by uuid or job number)."""
    rec = _resolve_job(job)
    rows = session.client().list_records(
        "note", [("related_object_uuid", "eq", rec["uuid"]), ("active", "eq", 1)], limit=limit
    )
    output.emit_list(session.shape(rows, None if fields == "all" else NOTE_FIELDS), LIST_COLUMNS,
                     {"job": rec.get("generated_job_id")})


@notes_group.command("add")
@click.argument("job")
@click.option("--text", required=True, help="The note, in the member's words.")
@confirm_option
@handled
def add_note(job, text, confirm):
    """Add a note to a job. Needs --confirm to send."""
    text = text.strip()
    if not text:
        raise ServiceM8Error(0, "--text is empty")
    if len(text) > MAX_NOTE:
        raise ServiceM8Error(0, f"--text can be at most {MAX_NOTE} characters")
    rec = _resolve_job(job)
    body = {"related_object": "job", "related_object_uuid": rec["uuid"], "note": text}
    token = output.gate(
        confirm,
        f"add a note to job {rec.get('generated_job_id')} ({rec.get('job_address') or 'no address'})",
        "POST", "/note.json", body,
    )
    c = session.client()
    new_uuid = send(token, lambda: c.create("note", body))
    back = readback(lambda: c.list_records("note", [("uuid", "eq", new_uuid)], limit=1), f"note {new_uuid}")
    if back is None:
        return
    if not back:
        output.emit_ok(f"note {new_uuid} was saved, but it did not show up when read back yet. Do not add it again; check the job in ServiceM8.")
        return
    output.emit_ok(f"note added to job {rec.get('generated_job_id')}", session.pick(back[0], NOTE_FIELDS))
