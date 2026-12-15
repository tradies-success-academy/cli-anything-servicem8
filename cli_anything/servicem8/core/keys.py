"""Where the ServiceM8 API key comes from.

The key is never written to a file by this tool, never printed and never passed
on a command line. It is read at run time from, in order:

1. the SERVICEM8_API_KEY environment variable (for CI and for Windows), then
2. the macOS login keychain, service ``cli-anything-servicem8``, account
   ``servicem8``.

The member stores it in the keychain themselves, in their own Terminal, with:

    security add-generic-password -s cli-anything-servicem8 -a servicem8 -w

which asks for the key twice and never shows it on screen.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Optional, Tuple

KEYCHAIN_SERVICE = "cli-anything-servicem8"
KEYCHAIN_ACCOUNT = "servicem8"
ENV_VAR = "SERVICEM8_API_KEY"
SECURITY = "/usr/bin/security"

STORE_COMMAND = (
    f"security add-generic-password -s {KEYCHAIN_SERVICE} -a {KEYCHAIN_ACCOUNT} -w"
)


class KeyMissing(Exception):
    """No API key could be found."""


def _from_keychain() -> Optional[str]:
    # The full path, so a hostile PATH entry cannot stand in for Apple's tool.
    if sys.platform != "darwin" or not os.path.exists(SECURITY):
        return None
    try:
        out = subprocess.run(
            [
                SECURITY,
                "find-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                KEYCHAIN_ACCOUNT,
                "-w",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    key = out.stdout.strip()
    return key or None


def find_api_key() -> Tuple[str, str]:
    """Return (key, source). Raises KeyMissing with the fix in the message."""
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        return env, "environment"
    key = _from_keychain()
    if key:
        return key, "keychain"
    if sys.platform == "darwin":
        how = (
            "Store it in your Mac keychain. In your own Terminal (not through Claude), run:\n"
            f"    {STORE_COMMAND}\n"
            "and paste the key from ServiceM8 (Settings, API Keys) when it asks. "
            "It is not shown on screen."
        )
    else:
        how = (
            f"Set the {ENV_VAR} environment variable in your own terminal session "
            "to the key from ServiceM8 (Settings, API Keys)."
        )
    raise KeyMissing("No ServiceM8 API key found. " + how)
