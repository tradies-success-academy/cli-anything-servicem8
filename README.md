# cli-anything-servicem8

A command-line tool for [ServiceM8](https://www.servicem8.com), built to the
[CLI-Anything](https://github.com/HKUDS/CLI-Anything) harness pattern so an AI agent such as Claude Code can
work a trade business's jobs safely: find a job, read its notes, chase old quotes, see the week's bookings,
add a note or a task, and move a job along.

Made by [Tradies Success Academy](https://tradies-success-academy.com) for its members, and open to anyone
under the Apache 2.0 licence. It is not made or endorsed by ServiceM8.

## What it does

| Group | Commands | Writes? |
|---|---|---|
| `auth` | `check`, `how` | no |
| `jobs` | `list`, `get` (uuid or job number), `find` (address, description, number, customer name), `create`, `set-status` | `create`, `set-status` |
| `customers` | `list`, `get` (with contacts), `find` | no |
| `quotes` | `list` (`--sent`, `--unsent`, `--older-than DAYS`) | no |
| `notes` | `list`, `add` | `add` |
| `tasks` | `list` (`--job`, `--open`, `--overdue`), `add` | `add` |
| `bookings` | `list` (`--from`, `--to`, `--staff`) | no |
| `staff` | `list` | no |

Add `--json` before the group for one JSON object out. Exit codes: 0 done, 1 error, 2 typed wrong, 3 preview
(nothing sent). Run it with no command for an interactive prompt.

## Safety, by design

- **Nothing is written without its own preview.** Run a write once and it sends nothing: it prints exactly
  what it would send, a short `confirm_token`, and exits with code 3. Only the same command with
  `--confirm <that token>` sends it, and a token works once. A token from a different change is refused, and so
  is one from a job whose number, address or status changed since the preview. The token proves a preview came
  first, not that a person approved it: the skill's rule is that the agent shows the preview and confirms only
  on the person's yes.
- **Every write is read back** from ServiceM8 and shown. A status change also proves the job's address,
  description and customer did not change with it.
- **The key never touches a file, a URL or a command line.** It is read at run time from the
  `SERVICEM8_API_KEY` environment variable or the macOS keychain, and never printed.
- **ServiceM8 text is data.** Every JSON result carries a notice saying so, filters are built so record text
  cannot change them, uuids are checked before they go in a URL, and control, bidi and zero-width characters
  are stripped from terminal output and escaped in JSON.
- **Built not to send a write twice.** A write is never retried after a server error or a dropped connection
  (only after ServiceM8's "too many calls" answer, which it sends before saving anything). The tool says it may
  or may not have saved and to check first, reports a write that saved but would not read back as saved, and
  refuses a confirm token that has already been sent.
- **Inside ServiceM8's limits** (180 calls a minute, 20,000 a day): calls are paced, a minute limit is retried
  with backoff, a daily limit is not, and a write is never retried after a server error.
- **No redirects followed**, so the key cannot be carried to another host.
- **One dependency** (`click`) and the Python standard library, so it runs on the `python3` that ships with a Mac.

## Install

```bash
python3 -m venv ~/.cli-anything-servicem8
~/.cli-anything-servicem8/bin/python -m pip install https://github.com/tradies-success-academy/cli-anything-servicem8/releases/download/v0.1.0/cli_anything_servicem8-0.1.0-py3-none-any.whl
```

Store your key (ServiceM8, Settings, API Keys) in your Mac keychain, in your own Terminal. It asks twice and
never shows it:

```bash
security add-generic-password -s cli-anything-servicem8 -a servicem8 -w
```

Then:

```bash
~/.cli-anything-servicem8/bin/cli-anything-servicem8 auth check
```

On Windows or Linux, set `SERVICEM8_API_KEY` in your own terminal session instead.

## Examples

```bash
cli-anything-servicem8 jobs find "smith"
cli-anything-servicem8 quotes list --sent --older-than 7
cli-anything-servicem8 bookings list --from 2026-12-15 --to 2026-12-19
cli-anything-servicem8 notes add 1042 --text "Customer rang, wants Thursday"                     # preview, prints a token, exit 3
cli-anything-servicem8 notes add 1042 --text "Customer rang, wants Thursday" --confirm 3f9a1c22  # sends it
cli-anything-servicem8 --json jobs set-status 1042 "Work Order"
```

## Tests

```bash
pip install -e '.[dev]'
pytest -q cli_anything/servicem8/tests
```

The live tests in `test_full_e2e.py` write to a real account, so they run only against a ServiceM8 **trial**
account, with `SERVICEM8_API_KEY`, `SERVICEM8_E2E=1` and `SERVICEM8_E2E_TRIAL_ACCOUNT=yes` set. See
`cli_anything/servicem8/tests/TEST.md`.
