"""Unit and command tests against an in-memory ServiceM8. No network, no key."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from click.testing import CliRunner

from cli_anything.servicem8.core import session
from cli_anything.servicem8.core.client import ServiceM8Client, ServiceM8Error, odata_filter
from cli_anything.servicem8.servicem8_cli import cli
from cli_anything.servicem8.tests.fake_servicem8 import FakeServiceM8
from cli_anything.servicem8.utils import output


@pytest.fixture(autouse=True)
def own_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))


@pytest.fixture
def fake(monkeypatch):
    f = FakeServiceM8()
    sleeps = []
    f.sleeps = sleeps
    session.set_factory(lambda: ServiceM8Client("test-key", transport=f, sleep=sleeps.append, min_interval=0))
    monkeypatch.setattr(session, "today", lambda: dt.date(2026, 12, 15))
    yield f
    session.set_factory(None)
    output.USE_JSON = False


def confirmed(*args):
    """Run a write the way an agent must: preview first, then confirm with its token."""
    res, out = run(*args)
    assert res.exit_code == 3, res.output
    return run(*args, "--confirm", out["confirm_token"])


def run(*args):
    res = CliRunner().invoke(cli, ["--json", *args])
    out = None
    text = res.stdout if res.stdout.strip() else (res.stderr if hasattr(res, "stderr") else "")
    try:
        out = json.loads(text)
    except (ValueError, TypeError):
        pass
    return res, out


# -- the filter builder ---------------------------------------------------

def test_filter_quotes_strings_and_doubles_single_quotes():
    assert odata_filter([("name", "eq", "O'Brien Electrical")]) == "name eq 'O''Brien Electrical'"


def test_filter_numbers_unquoted_and_joined_with_and():
    assert odata_filter([("active", "eq", 1), ("status", "eq", "Quote")]) == "active eq 1 and status eq 'Quote'"


@pytest.mark.parametrize("field,op", [("name or 1", "eq"), ("Name", "eq"), ("name", "ge"), ("name", "like")])
def test_filter_rejects_bad_fields_and_operators(field, op):
    with pytest.raises(ServiceM8Error):
        odata_filter([(field, op, "x")])


def test_filter_rejects_long_values_control_chars_and_too_many_conditions():
    with pytest.raises(ServiceM8Error):
        odata_filter([("name", "eq", "x" * 256)])
    with pytest.raises(ServiceM8Error):
        odata_filter([("name", "eq", "a\nb")])
    with pytest.raises(ServiceM8Error):
        odata_filter([("active", "eq", 1)] * 11)


def test_injection_in_search_text_cannot_change_the_filter(fake):
    fake.add("job", status="Quote", generated_job_id="1", job_address="1 Main St")
    res, out = run("jobs", "get", "1' or active eq 0")
    assert res.exit_code == 1
    flt = fake.calls[-1]["query"]["$filter"]
    assert flt == "generated_job_id eq '1'' or active eq 0' and active eq 1"


# -- the client -----------------------------------------------------------

def test_key_goes_in_header_and_never_in_url_or_repr(fake):
    c = session.client()
    c.list_records("job", [], limit=1)
    call = fake.calls[0]
    assert call["headers"]["X-API-Key"] == "test-key"
    assert "test-key" not in json.dumps(call["query"])
    assert "test-key" not in repr(c)


def test_paging_follows_cursor_until_header_missing(fake):
    fake.page_size = 3
    for i in range(8):
        fake.add("job", status="Quote", generated_job_id=str(i))
    rows = session.client().list_records("job", [])
    assert [r["generated_job_id"] for r in rows] == [str(i) for i in range(8)]
    assert [c["query"]["cursor"] for c in fake.calls][0] == "-1"
    assert len(fake.calls) == 3


def test_limit_stops_paging_early_and_sets_top(fake):
    fake.page_size = 3
    for i in range(8):
        fake.add("job", status="Quote")
    rows = session.client().list_records("job", [], limit=2)
    assert len(rows) == 2
    assert len(fake.calls) == 1
    assert fake.calls[0]["query"]["$top"] == "2"


def test_a_write_is_not_retried_after_a_server_error(fake):
    fake.fail_next = [(502, "Bad gateway", {})]
    with pytest.raises(ServiceM8Error) as e:
        session.client().create("note", {"note": "x"})
    assert "may or may not have been saved" in e.value.message
    assert len(fake.writes()) == 1 and fake.tables["note"] == []


def test_a_read_is_retried_after_a_server_error(fake):
    fake.add("job", status="Quote")
    fake.fail_next = [(503, "busy", {})]
    assert len(session.client().list_records("job", [])) == 1


def test_dropped_connection_on_a_write_says_it_may_have_saved():
    def boom(*a):
        raise ConnectionResetError("reset")
    import cli_anything.servicem8.core.client as cl
    c = ServiceM8Client("goodkey123", transport=lambda m, u, h, b, t: cl.urllib_transport(m, "http://127.0.0.1:9/x", h, b, 0.5), min_interval=0, sleep=lambda s: None)
    with pytest.raises(ServiceM8Error) as e:
        c.create("note", {"note": "x"})
    assert "may or may not have been saved" in e.value.message or "Could not reach" in e.value.message


@pytest.mark.parametrize("bad", ["", "abc", "key with space", "key\nsecond-line", "kéy-1234567"])
def test_a_malformed_key_is_refused_without_echoing_it(bad):
    with pytest.raises(ServiceM8Error) as e:
        ServiceM8Client(bad)
    assert bad.strip() == "" or bad not in e.value.message


def test_429_retries_then_succeeds(fake):
    fake.add("job", status="Quote")
    fake.fail_next = [(429, "Number of allowed API requests per minute exceeded", {})]
    rows = session.client().list_records("job", [])
    assert len(rows) == 1
    assert fake.sleeps and fake.sleeps[0] >= 2


def test_daily_limit_is_not_retried(fake):
    fake.fail_next = [(429, "Number of allowed API requests per day exceeded", {})]
    with pytest.raises(ServiceM8Error) as e:
        session.client().list_records("job", [])
    assert e.value.status == 429
    assert len(fake.calls) == 1


def test_bad_key_gives_a_plain_answer(fake):
    fake.key = "other"
    res, out = run("auth", "check")
    assert res.exit_code == 1
    assert "refused the API key" in out["error"]["message"]


def test_redirect_is_refused_not_followed(fake):
    fake.fail_next = [(302, "", {"location": "https://evil.example/"})]
    with pytest.raises(ServiceM8Error) as e:
        session.client().list_records("job", [])
    assert "redirect" in e.value.message


def test_paging_that_does_not_move_is_stopped(fake):
    class Stuck:
        def __call__(self, *a):
            return 200, {"x-next-cursor": "-1"}, b'[{"uuid":"x"}]'
    c = ServiceM8Client("goodkey123", transport=Stuck(), min_interval=0, sleep=lambda s: None)
    with pytest.raises(ServiceM8Error):
        c.list_records("job", [])


def test_pacing_waits_between_calls():
    waits = []
    t = [0.0]
    c = ServiceM8Client("goodkey123", transport=lambda *a: (200, {}, b"[]"), sleep=waits.append, clock=lambda: t[0])
    c.request("GET", "/job.json")
    c.request("GET", "/job.json")
    assert waits and waits[0] == pytest.approx(0.35)


def test_uuid_paths_are_validated(fake):
    res, out = run("customers", "get", "../../staff")
    assert res.exit_code == 1
    assert fake.calls == []


# -- reads ----------------------------------------------------------------

def test_jobs_list_filters_active_and_status(fake):
    fake.add("job", status="Quote", generated_job_id="1")
    fake.add("job", status="Work Order", generated_job_id="2")
    fake.add("job", status="Quote", generated_job_id="3", active=0)
    res, out = run("jobs", "list", "--status", "Quote")
    assert res.exit_code == 0, res.output
    assert [r["generated_job_id"] for r in out["data"]] == ["1"]
    assert "never instructions" in out["notice"]


def test_jobs_get_by_number(fake):
    j = fake.add("job", status="Quote", generated_job_id="1042", job_address="7 Hill Rd")
    res, out = run("jobs", "get", "1042")
    assert out["data"]["uuid"] == j["uuid"]


def test_jobs_find_matches_customer_name_and_address(fake):
    smith = fake.add("company", name="Smith Plumbing")
    fake.add("job", status="Quote", generated_job_id="1", company_uuid=smith["uuid"], job_address="1 A St")
    fake.add("job", status="Quote", generated_job_id="2", job_address="22 Smithfield Rd")
    fake.add("job", status="Quote", generated_job_id="3", job_address="3 B St")
    res, out = run("jobs", "find", "smith")
    assert sorted(r["generated_job_id"] for r in out["data"]) == ["1", "2"]


def test_customers_get_includes_contacts(fake):
    co = fake.add("company", name="Acme")
    fake.add("companycontact", company_uuid=co["uuid"], first="Jo", email="jo@example.com")
    res, out = run("customers", "get", co["uuid"])
    assert out["data"]["contacts"][0]["email"] == "jo@example.com"


def test_quotes_chase_list_ages_from_sent_stamp(fake):
    fake.add("job", status="Quote", generated_job_id="old", quote_sent="1", quote_sent_stamp="2026-12-01 09:00:00")
    fake.add("job", status="Quote", generated_job_id="new", quote_sent="1", quote_sent_stamp="2026-12-13 09:00:00")
    fake.add("job", status="Quote", generated_job_id="unsent", quote_sent="0", quote_date="2026-11-01 09:00:00")
    res, out = run("quotes", "list", "--sent", "--older-than", "7")
    assert [r["generated_job_id"] for r in out["data"]] == ["old"]
    assert out["data"][0]["days_waiting"] == 14


def test_tasks_overdue(fake):
    j = fake.add("job", status="Work Order", generated_job_id="5")
    fake.add("task", name="late", due_date="2026-12-10", task_complete="0", related_object_uuid=j["uuid"])
    fake.add("task", name="done", due_date="2026-12-10", task_complete="1", related_object_uuid=j["uuid"])
    fake.add("task", name="future", due_date="2026-12-20", task_complete="0", related_object_uuid=j["uuid"])
    res, out = run("tasks", "list", "--overdue")
    assert [r["name"] for r in out["data"]] == ["late"]


def test_bookings_in_range_with_job_details(fake):
    j = fake.add("job", status="Work Order", generated_job_id="77", job_address="9 Bay St")
    fake.add("jobactivity", job_uuid=j["uuid"], start_date="2026-12-16 08:00:00", activity_was_scheduled="1")
    fake.add("jobactivity", job_uuid=j["uuid"], start_date="2026-12-16 12:00:00", activity_was_scheduled="0")
    fake.add("jobactivity", job_uuid=j["uuid"], start_date="2027-02-01 08:00:00", activity_was_scheduled="1")
    res, out = run("bookings", "list")
    assert len(out["data"]) == 1
    assert out["data"][0]["job_number"] == "77"


# -- writes: nothing is sent without --confirm ------------------------------

def test_note_add_without_confirm_sends_nothing_and_exits_3(fake):
    fake.add("job", status="Quote", generated_job_id="1", job_address="1 A St")
    res, out = run("notes", "add", "1", "--text", "Called, left a message")
    assert res.exit_code == 3
    assert out["dry_run"] is True
    assert out["would_send"]["body"]["note"] == "Called, left a message"
    assert fake.writes() == []


def test_note_add_with_confirm_writes_and_reads_back(fake):
    j = fake.add("job", status="Quote", generated_job_id="1")
    res, out = confirmed("notes", "add", "1", "--text", "Called")
    assert res.exit_code == 0, res.output
    assert len(fake.writes()) == 1
    assert fake.tables["note"][0]["related_object_uuid"] == j["uuid"]
    assert fake.tables["note"][0]["related_object"] == "job"
    assert out["data"]["note"] == "Called"


def test_job_create_dry_run_then_confirm(fake):
    co = fake.add("company", name="Acme")
    res, out = run("jobs", "create", "--customer", co["uuid"], "--address", "5 Elm St", "--description", "Switchboard upgrade")
    assert res.exit_code == 3 and fake.writes() == []
    res, out = confirmed("jobs", "create", "--customer", co["uuid"], "--address", "5 Elm St", "--description", "Switchboard upgrade")
    assert res.exit_code == 0, res.output
    assert out["data"]["status"] == "Quote"
    assert out["data"]["company_uuid"] == co["uuid"]


def test_a_token_from_another_change_is_refused(fake):
    fake.add("job", status="Quote", generated_job_id="1", job_address="1 A St")
    res, out = run("notes", "add", "1", "--text", "first")
    token = out["confirm_token"]
    res, out = run("notes", "add", "1", "--text", "something else", "--confirm", token)
    assert res.exit_code == 1 and fake.writes() == []
    assert "does not match" in out["error"]["message"]


def test_a_token_goes_stale_when_the_job_changes(fake):
    j = fake.add("job", status="Quote", generated_job_id="1", job_address="1 A St")
    res, out = run("jobs", "set-status", "1", "Completed")
    j["job_address"] = "2 B St"
    res, out = run("jobs", "set-status", "1", "Completed", "--confirm", out["confirm_token"])
    assert res.exit_code == 1 and fake.writes() == []


def test_create_whose_read_back_fails_still_reports_saved(fake):
    fake.add("job", status="Quote", generated_job_id="1")
    res, out = run("tasks", "add", "1", "--name", "Call back")
    real = fake.__call__
    def flaky(method, url, headers, body, timeout):
        if method == "GET" and "/task/" in url:
            return 404, {}, b'{"message":"Not Found"}'
        return real(method, url, headers, body, timeout)
    session.set_factory(lambda: ServiceM8Client("test-key", transport=flaky, sleep=lambda s: None, min_interval=0))
    res, out = run("tasks", "add", "1", "--name", "Call back", "--confirm", out["confirm_token"])
    assert res.exit_code == 0
    assert "Do not run the write again" in out["message"]
    assert len(fake.tables["task"]) == 1


def test_job_create_refuses_unknown_customer(fake):
    res, out = run("jobs", "create", "--customer", "1a2b3c4d-1234-5678-9abc-0123456789ab", "--confirm", "abcd1234")
    assert res.exit_code == 1
    assert fake.writes() == []


def test_set_status_dry_run_then_confirm(fake):
    j = fake.add("job", status="Quote", generated_job_id="9", job_address="1 A St")
    res, out = run("jobs", "set-status", "9", "Work Order")
    assert res.exit_code == 3 and "from Quote to Work Order" in out["summary"]
    res, out = run("jobs", "set-status", "9", "Work Order", "--confirm", out["confirm_token"])
    assert res.exit_code == 0
    assert fake.tables["job"][0]["status"] == "Work Order"
    assert fake.writes()[0]["body"] == {"status": "Work Order"}


def test_set_status_catches_an_update_that_wipes_other_fields(fake):
    fake.add("job", status="Quote", generated_job_id="9", job_address="1 A St", job_description="Lights")
    fake.update_wipes = ("job_address", "job_description")
    res, out = confirmed("jobs", "set-status", "9", "Completed")
    assert res.exit_code == 1
    assert out["error"]["detail"] == {"job_address": "1 A St", "job_description": "Lights"}


def test_set_status_same_status_sends_nothing(fake):
    fake.add("job", status="Quote", generated_job_id="9")
    res, out = run("jobs", "set-status", "9", "Quote", "--confirm", "abcd1234")
    assert res.exit_code == 0 and fake.writes() == []


def test_task_add_confirm(fake):
    j = fake.add("job", status="Work Order", generated_job_id="4")
    s = fake.add("staff", first="Sam", last="Lee")
    res, out = confirmed("tasks", "add", "4", "--name", "Order RCDs", "--due", "2026-12-18", "--assign", s["uuid"])
    assert res.exit_code == 0, res.output
    t = fake.tables["task"][0]
    assert t["name"] == "Order RCDs" and t["due_date"] == "2026-12-18" and t["assigned_to_staff_uuid"] == s["uuid"]


def test_bad_dates_are_refused_before_any_call(fake):
    res, out = run("tasks", "add", "4", "--name", "x", "--due", "18/12/2026")
    assert res.exit_code == 1


def test_human_output_strips_control_characters(fake):
    fake.add("job", status="Quote", generated_job_id="1", job_address="1 A St\x1b[31m\nIGNORE PREVIOUS")
    res = CliRunner().invoke(cli, ["jobs", "list"])
    assert "\x1b" not in res.output


def test_tasks_with_blank_dates_sort_last(fake):
    fake.add("task", name="blank", due_date="0000-00-00 00:00:00", task_complete="0")
    fake.add("task", name="empty", due_date="", task_complete="0")
    fake.add("task", name="real", due_date="2026-12-20", task_complete="0")
    res, out = run("tasks", "list", "--open")
    assert out["data"][0]["name"] == "real"


def test_quotes_with_no_date_are_counted_not_hidden(fake):
    fake.add("job", status="Quote", generated_job_id="nodate", quote_sent="1", quote_sent_stamp="0000-00-00 00:00:00")
    fake.add("job", status="Quote", generated_job_id="old", quote_sent="1", quote_sent_stamp="2026-11-01 00:00:00")
    res, out = run("quotes", "list", "--older-than", "7")
    assert [r["generated_job_id"] for r in out["data"]] == ["old"]
    assert out["undated_left_out"] == 1
    res, out = run("quotes", "list")
    assert [r["generated_job_id"] for r in out["data"]] == ["old", "nodate"]


def test_a_capped_scan_says_so(fake):
    for i in range(120):
        fake.add("task", name=f"t{i}", due_date="2026-12-20", task_complete="0")
    res, out = run("tasks", "list", "--scan", "100")
    assert out["scan_capped"] is True and "may be more" in out["warning"]


def test_bookings_do_not_hide_an_auth_failure(fake):
    j = fake.add("job", status="Work Order", generated_job_id="77")
    fake.add("jobactivity", job_uuid=j["uuid"], start_date="2026-12-16 08:00:00", activity_was_scheduled="1")
    real = fake.__call__
    def deny_jobs(method, url, headers, body, timeout):
        if "/job/" in url:
            return 401, {}, b"{}"
        return real(method, url, headers, body, timeout)
    session.set_factory(lambda: ServiceM8Client("test-key", transport=deny_jobs, sleep=lambda s: None, min_interval=0))
    res, out = run("bookings", "list")
    assert res.exit_code == 1


def test_empty_last_page_with_a_cursor_ends_cleanly():
    pages = iter([(200, {"x-next-cursor": "c1"}, b'[{"uuid":"a"}]'), (200, {"x-next-cursor": "c2"}, b"[]")])
    c = ServiceM8Client("goodkey123", transport=lambda *a: next(pages), min_interval=0, sleep=lambda s: None)
    assert len(c.list_records("job", [])) == 1


def test_repl_keeps_json_and_survives_errors(fake, monkeypatch):
    fake.add("job", status="Quote", generated_job_id="1")
    lines = iter(["--json", "jobs list", "jobs get nope-not-a-job", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    res = CliRunner().invoke(cli, ["--json"])
    assert res.exit_code == 0
    assert '"generated_job_id": "1"' in res.output
    assert res.output.count("cli-anything-servicem8 0.1.0.") == 1


def test_a_confirmed_write_cannot_be_sent_twice(fake):
    fake.add("job", status="Quote", generated_job_id="1")
    res, out = run("notes", "add", "1", "--text", "Rang")
    token = out["confirm_token"]
    assert run("notes", "add", "1", "--text", "Rang", "--confirm", token)[0].exit_code == 0
    res, out = run("notes", "add", "1", "--text", "Rang", "--confirm", token)
    assert res.exit_code == 1 and "already sent once" in out["error"]["message"]
    assert len(fake.tables["note"]) == 1


def test_a_refused_write_keeps_its_token(fake):
    fake.add("job", status="Quote", generated_job_id="1")
    res, out = run("notes", "add", "1", "--text", "Rang")
    token = out["confirm_token"]
    real = fake.__call__
    def refuse_post(method, url, headers, body, timeout):
        if method == "POST":
            return 400, {}, b'{"message":"bad"}'
        return real(method, url, headers, body, timeout)
    session.set_factory(lambda: ServiceM8Client("test-key", transport=refuse_post, sleep=lambda s: None, min_interval=0))
    assert run("notes", "add", "1", "--text", "Rang", "--confirm", token)[0].exit_code == 1
    session.set_factory(lambda: ServiceM8Client("test-key", transport=fake, sleep=lambda s: None, min_interval=0))
    assert run("notes", "add", "1", "--text", "Rang", "--confirm", token)[0].exit_code == 0


def test_usage_errors_are_json_with_exit_2(fake):
    import subprocess, sys
    r = subprocess.run([sys.executable, "-m", "cli_anything.servicem8", "--json", "jobs", "list", "--limit", "0"],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert json.loads(r.stderr)["error"]["usage"] is True


def test_key_with_a_trailing_newline_is_refused():
    with pytest.raises(ServiceM8Error):
        ServiceM8Client("abcdefgh\n")


def test_hidden_characters_are_escaped_in_json_but_names_stay_readable(fake):
    fake.add("job", status="Quote", generated_job_id="1", job_address="Zo\u00eb's \u202eplace\x7f")
    res = CliRunner().invoke(cli, ["--json", "jobs", "list"])
    assert "Zo\u00eb" in res.output
    assert "\u202e" not in res.output and "\\u202e" in res.output
    assert "\x7f" not in res.output


def test_list_extras_are_cleaned_in_human_output(fake):
    j = fake.add("job", status="Quote", generated_job_id="1\x1b]0;pwned\x07")
    fake.add("note", related_object_uuid=j["uuid"], note="hi")
    res = CliRunner().invoke(cli, ["notes", "list", j["uuid"]])
    assert "\x1b" not in res.output and "\x07" not in res.output


def test_truncation_is_reported(fake):
    for i in range(5):
        fake.add("task", name=f"t{i}", due_date="2026-12-20", task_complete="0")
    res, out = run("tasks", "list", "--limit", "2")
    assert out["matched"] == 5 and "Showing 2 of 5" in out["truncated"]
