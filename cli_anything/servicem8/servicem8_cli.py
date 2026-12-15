"""cli-anything-servicem8: ServiceM8 jobs, customers, quotes, notes, tasks and bookings
from the command line, built for an AI agent to drive safely.

Reads are free to run. Every write (create a job, change a status, add a note,
add a task) does nothing without --confirm and shows what it would send.
"""

from __future__ import annotations

import shlex
import sys

import click

from cli_anything.servicem8 import __version__
from cli_anything.servicem8.commands import ALL_GROUPS
from cli_anything.servicem8.utils import output


_IN_REPL = False


@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, default=False, help="One JSON object out, for agents.")
@click.version_option(__version__, prog_name="cli-anything-servicem8")
@click.pass_context
def cli(ctx, use_json):
    """ServiceM8 from the command line. Run with no command for the interactive prompt."""
    output.USE_JSON = use_json
    if ctx.invoked_subcommand is None and not _IN_REPL:
        _repl(use_json)


for _group in ALL_GROUPS:
    cli.add_command(_group)


def _repl(default_json: bool = False) -> None:
    global _IN_REPL
    _IN_REPL = True
    click.echo(f"cli-anything-servicem8 {__version__}. Type a command (jobs list, quotes list --sent), help, or quit.")
    try:
        while True:
            try:
                line = input("servicem8> ").strip()
            except (EOFError, KeyboardInterrupt):
                click.echo("")
                return
            if not line:
                continue
            if line in ("quit", "exit", "q"):
                return
            if line in ("help", "?"):
                click.echo(cli.get_help(click.Context(cli)))
                continue
            try:
                args = shlex.split(line)
            except ValueError as e:
                click.echo(f"Error: {e}", err=True)
                continue
            use_json = default_json
            if args and args[0] == "--json":
                use_json = True
                args = args[1:]
            if not args:
                continue
            if use_json:
                args = ["--json"] + args
            try:
                cli.main(args=args, prog_name="servicem8", standalone_mode=False)
            except SystemExit:
                pass
            except click.ClickException as e:
                if output.USE_JSON:
                    click.echo(output._dump({"ok": False, "error": {"message": e.format_message(), "usage": True}}), err=True)
                else:
                    e.show()
            except click.exceptions.Abort:
                pass
            except Exception as e:  # one bad call never ends the session, and never shows internals
                click.echo(f"Error: unexpected {type(e).__name__}; details hidden to protect your key.", err=True)
    finally:
        _IN_REPL = False
        output.USE_JSON = default_json


def main() -> None:
    try:
        cli.main(prog_name="cli-anything-servicem8", standalone_mode=False)
    except click.exceptions.Abort:
        sys.exit(1)
    except click.ClickException as e:
        # Typed wrong. With --json the agent still gets one JSON object.
        if "--json" in sys.argv[1:2] or output.USE_JSON:
            click.echo(output._dump({"ok": False, "error": {"message": e.format_message(), "usage": True}}), err=True)
        else:
            e.show()
        sys.exit(e.exit_code)
    except SystemExit:
        raise
    except Exception as e:  # never print a traceback: it could carry request headers
        output.fail(f"Unexpected {type(e).__name__}; details hidden to protect your key. Please report it.")


if __name__ == "__main__":
    main()
