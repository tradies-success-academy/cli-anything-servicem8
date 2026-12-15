# ServiceM8: analysis and standard operating procedure

CLI-Anything phase 1 and 2 notes for this harness.

## The backend

ServiceM8 is a hosted service, so the "real software" this harness drives is its REST API (api_1.0), the same
pattern as CLI-Anything's Mailchimp harness. Facts were read from developer.servicem8.com on 15/12/2026:

- Base `https://api.servicem8.com/api_1.0`, key in the `X-API-Key` header. Keys come from Settings, API Keys.
- Objects used: `job`, `company` (customers, called Clients in the docs), `companycontact` (phone and email),
  `note`, `task`, `jobactivity` (bookings when `activity_was_scheduled` is 1), `staff`.
- Lists: `cursor=-1`, then the `x-next-cursor` header, up to 1,000 a page. `$top` 1 to 999 with a cursor.
- `$filter`: `eq`, `ne`, `gt`, `lt`, joined by `and`, at most 10, strings in single quotes. No text search, so
  `find` commands page through active records and match locally, bounded by `--scan`.
- Create: `POST /{object}.json`, the new uuid in the `x-record-uuid` header. Update: `POST /{object}/{uuid}.json`.
- Limits: 180 calls a minute, 20,000 a day, then HTTP 429.

## Gaps the docs leave, and how the harness handles them

| Gap | Handling |
|---|---|
| Whether an update is partial | `set-status` sends only `status`, reads the job back and fails loudly, with the earlier values, if the address, description or customer changed |
| The list path for staff | `staff` is used, matching the documented record path `/staff/{uuid}.json`; confirmed by the live test |
| Whether 429 sends Retry-After | Honoured when present (capped at 60 s), otherwise 2, 4, 8 s backoff |
| Datetime format in filters | Booking ranges compare full `YYYY-MM-DD HH:MM:SS` strings |

## Not in v0.1

Attachments (quotes, invoices and photos are files behind a redirect to another host), invoices and payments,
deleting anything, webhooks. The Tradies Success Academy's "Own your data" step already copies every
ServiceM8 table into the member's own database; this tool is the action layer on top of that.
