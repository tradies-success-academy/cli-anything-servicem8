"""quotes: the open quotes, and the ones waiting too long on the customer."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.commands.common import JOB_FIELDS, fields_option, handled, is_one, scan_info
from cli_anything.servicem8.utils import output

LIST_COLUMNS = ("generated_job_id", "days_waiting", "quote_sent", "job_address", "job_description", "uuid")


@click.group("quotes")
def quotes_group():
    """Open quotes (jobs at the Quote stage)."""


def _age_days(rec):
    """Days since the quote was sent (else since its quote date, else its job date). None when unknown."""
    stamp = None
    if is_one(rec.get("quote_sent")):
        stamp = session.parse_stamp(rec.get("quote_sent_stamp"))
    stamp = stamp or session.parse_stamp(rec.get("quote_date")) or session.parse_stamp(rec.get("date"))
    if stamp is None:
        return None
    return max(0, (session.today() - stamp.date()).days)


@quotes_group.command("list")
@click.option("--sent", "which", flag_value="sent", help="Only quotes already sent to the customer.")
@click.option("--unsent", "which", flag_value="unsent", help="Only quotes not sent yet.")
@click.option("--older-than", type=click.IntRange(0, 3650), default=None,
              help="Only quotes waiting at least this many days (from when sent, else from the quote date).")
@click.option("--limit", type=click.IntRange(1, 500), default=50, show_default=True)
@click.option("--scan", type=click.IntRange(100, 20000), default=3000, show_default=True)
@fields_option
@handled
def list_quotes(which, older_than, limit, scan, fields):
    """Open quotes, longest waiting first. 'quotes list --sent --older-than 7' is the chase list."""
    c = session.client()
    rows = []
    scanned = 0
    undated = 0
    for r in c.iter_records("job", [("status", "eq", "Quote"), ("active", "eq", 1)], limit=scan):
        scanned += 1
        sent = is_one(r.get("quote_sent"))
        if which == "sent" and not sent:
            continue
        if which == "unsent" and sent:
            continue
        age = _age_days(r)
        if older_than is not None:
            if age is None:
                undated += 1
                continue
            if age < older_than:
                continue
        out = dict(r) if fields == "all" else session.pick(r, JOB_FIELDS)
        out["days_waiting"] = age
        rows.append(out)
    rows.sort(key=lambda x: (x["days_waiting"] is not None, x["days_waiting"] or 0), reverse=True)
    extra = {"open_quotes_matched": len(rows)}
    if undated:
        extra["undated_left_out"] = undated
    extra.update(scan_info(scanned, scan))
    output.emit_list(rows[:limit], LIST_COLUMNS, extra)
