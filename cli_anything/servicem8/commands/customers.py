"""customers: list, get, find. ServiceM8 calls customers "Company" (Clients in its docs)."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import ServiceM8Error
from cli_anything.servicem8.commands.common import (
    COMPANY_FIELDS, CONTACT_FIELDS, fields_option, handled,
)
from cli_anything.servicem8.utils import output

LIST_COLUMNS = ("name", "address", "uuid")


@click.group("customers")
def customers_group():
    """Customers, with their contacts (phone and email live on the contact)."""


@customers_group.command("list")
@click.option("--limit", type=click.IntRange(1, 5000), default=50, show_default=True)
@fields_option
@handled
def list_customers(limit, fields):
    """List active customers."""
    rows = session.client().list_records("company", [("active", "eq", 1)], limit=limit)
    output.emit_list(session.shape(rows, None if fields == "all" else COMPANY_FIELDS), LIST_COLUMNS)


@customers_group.command("get")
@click.argument("uuid")
@fields_option
@handled
def get_customer(uuid, fields):
    """One customer and their contacts."""
    c = session.client()
    rec = c.get_record("company", uuid)
    contacts = c.list_records(
        "companycontact", [("company_uuid", "eq", rec["uuid"]), ("active", "eq", 1)], limit=50
    )
    out = rec if fields == "all" else session.pick(rec, COMPANY_FIELDS)
    out["contacts"] = session.shape(contacts, None if fields == "all" else CONTACT_FIELDS)
    output.emit_record(out)


@customers_group.command("find")
@click.argument("text")
@click.option("--limit", type=click.IntRange(1, 200), default=20, show_default=True)
@click.option("--scan", type=click.IntRange(100, 20000), default=5000, show_default=True)
@fields_option
@handled
def find_customers(text, limit, scan, fields):
    """Find customers by words in the name or address."""
    needle = text.strip().lower()
    if len(needle) < 2:
        raise ServiceM8Error(0, "Give at least two characters to search for")
    c = session.client()
    hits = []
    for r in c.iter_records("company", [("active", "eq", 1)], limit=scan):
        if session.contains(r.get("name"), needle) or session.contains(r.get("address"), needle):
            hits.append(r)
            if len(hits) >= limit:
                break
    output.emit_list(session.shape(hits, None if fields == "all" else COMPANY_FIELDS), LIST_COLUMNS)
