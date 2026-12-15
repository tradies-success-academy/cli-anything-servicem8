# Tests

## What is covered

`test_core.py` runs every command against `fake_servicem8.py`, an in-memory ServiceM8 that answers as the docs
say the real one does (cursor paging, `$filter` with eq, ne, gt, lt, `x-record-uuid` on create, `POST` to
update, 401 for a bad key). No network and no key.

| Area | Tests |
|---|---|
| Filter safety | quoting and doubled single quotes, bad fields and operators refused, long values, control characters, more than 10 conditions, injection through a job number |
| Client | key only in the header and never in the URL or repr, cursor paging, `--limit` stops early and sets `$top`, 429 retried, daily limit not retried, redirect refused, paging that does not move stopped, pacing between calls, uuids checked before a URL |
| Reads | jobs list, get by number, find by customer name and address, customer with contacts, the quote chase list aged from the sent stamp, overdue tasks, bookings in range with job details |
| Writes | each write sends nothing without its preview's token and exits 3; with it, writes once and reads back; a token from another change, a stale job or an already-sent change is refused; a refused write keeps its token; a write is not retried after a 5xx; a read-back failure still reports saved; unknown customer refused before any write; a status change that wipes other fields is caught and reported with the earlier values; same status sends nothing |
| Agent contract | malformed keys refused without echoing them, usage errors as JSON with exit 2, REPL keeps `--json` and survives errors, hidden characters escaped in JSON with names kept readable, truncation and capped scans reported |
| Output | terminal control characters stripped from tables |

`test_full_e2e.py` runs the installed `cli-anything-servicem8` command against a real ServiceM8 **trial**
account: key check, every read, create a job, find it, add and list a note, add and list a task, change the
status and prove the address survived, then delete the test job.

## Results

Recorded fixtures, 15/12/2026: 59 passed, 7 skipped (the live file) on Python 3.9.6 with click 8.1.8, and on
Python 3.12 with click 8.5.1. CI runs the same on Linux, macOS and Windows, Python 3.9, 3.12 and 3.13. Live trial-account results are added here once they have run.
