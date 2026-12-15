"""auth: is a key stored, and does ServiceM8 accept it. Never shows the key."""

from __future__ import annotations

import click

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.keys import ENV_VAR, KEYCHAIN_ACCOUNT, KEYCHAIN_SERVICE, STORE_COMMAND
from cli_anything.servicem8.commands.common import handled
from cli_anything.servicem8.utils import output


@click.group("auth")
def auth_group():
    """The API key: where it lives and whether it works."""


@auth_group.command("check")
@handled
def check():
    """Make one cheap call to prove the key works."""
    c = session.client()
    c.list_records("job", [], limit=1)
    output.emit_ok("ServiceM8 accepted the key", {"key_source": session.key_source, "api_calls": c.calls})


@auth_group.command("how")
def how():
    """How to store the key safely (the member does this, not Claude)."""
    output.emit_ok(
        "store the key in your own Terminal; it is never shown and never written to a file",
        {
            "mac": STORE_COMMAND,
            "keychain_service": KEYCHAIN_SERVICE,
            "keychain_account": KEYCHAIN_ACCOUNT,
            "other": f"set {ENV_VAR} in your own terminal session",
            "where_to_get_it": "ServiceM8, Settings, API Keys",
        },
    )
