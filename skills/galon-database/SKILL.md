---
name: galon-database
description: Create and evolve a PostgreSQL database on Galon Cloud (Galon Backend) - a free Starter or a hosted database, versioned SQL migrations, row level security, and the data API (REST and RPC, usable with supabase-js createClient) for sites and functions. Use when an app needs tables, a schema change, a migration, a data API address, or when a Galon database call fails (backend_starter_limit_reached, 429 from the data API, a new RPC function not found). Covers the Galon MCP tools, the galon CLI and the REST API, and the approval a person gives before a database is created or deleted.
license: MIT
---

# Databases on Galon (Galon Backend)

PostgreSQL 16 with TLS `verify-full`, hosted by Galon (or your own database declared with its connection string).
A database belongs to one project and one environment (`test` or `live`).

## Create a database

MCP (check first: `list_databases` or `galon_call list_databases`):

- **OAuth connection**: `create_database` (or `galon_call create_database`) is refused with `approval_required`; send
  the carried `request_approval` (action `backend.create`, `input: {"name": "<name>", "plan": "starter"}` for the free
  Starter). Give the person the `console_url`, poll `get_approval`. When it is `completed`, call `list_databases`:
  the approval result does not carry the database id.
- **API key**: `create_database {idempotency_key, name}` runs directly and returns the connection URL **once**: store it
  as a secret right away (Galon Variables, never a file in the repository), never print it.

Name: 3 to 40 characters, lowercase letters, digits and `-`. A hosted database needs the prepaid balance to cover
24 hours at creation (`top_up_balance` otherwise). Tell the person the price first (`get_pricing`, `get_free_plan`).

**One free Starter database per environment of the account** (one in test, one in live). Another one is refused with
`backend_starter_limit_reached` (next action `delete_database`): delete the unused one (approval `backend.delete`,
kept 7 days and restorable) or use a hosted database.

## Migrations

```json
{"idempotency_key": "app-mig-0001", "id": "<database uuid>",
 "migrations": [{"version": "1", "name": "init", "sql": "create table notes (id bigserial primary key, body text not null);"}],
 "confirm": true}
```

- `apply_migrations` queues them; `get_database_operation {id}` until `succeeded` or `failed`.
- `version` is an increasing number; an applied version is skipped; the same version with other content is refused
  (`backend_migration_checksum_mismatch`). Write a new version instead of editing an old one.
- No `BEGIN`, `COMMIT` or `ROLLBACK`: each migration runs in its own transaction.
- A **live** database requires `confirm: true`, sent only after the person said yes.
- At most 100 migrations per call, 262,144 characters of SQL each.
- When a migration **creates** a SQL function that the data API must call (RPC), end it with
  `notify pgrst, 'reload schema';`. Without it the new function may stay invisible to the data API while the
  migration reports `succeeded`.

CLI: `galon backend list-databases`, `galon backend apply-migrations <database_id> --body-file migrations.json`,
`galon backend get-database-operation <operation_id>`. REST: `POST /v1/backend/hosted/databases`,
`POST /v1/backend/databases/{id}/migrations`, `GET /v1/backend/operations/{id}` (every write with `Idempotency-Key`,
16 to 128 characters).

## Data API (HTTP access for sites and functions)

1. `get_database_api {id}`. If the status is `not_enabled`, turning it on is a person's approval
   (`request_approval` action `backend.data_api`, `input: {"database_id": "...", "schema": "public"}`).
2. It returns the `url` and the **anon key** (public by design). The `service_role` key stays masked: a person reveals it
   in the console and saves it as a secret variable if a server really needs it.
3. Clients: REST at `<url>/rest/v1/<table>` and `<url>/rest/v1/rpc/<function>`, headers `apikey: <anon key>` and
   `Authorization: Bearer <anon key or user access token>`. supabase-js works: `createClient(url, anonKey)`.

Security model, because the anon key is public:

- Turn on row level security on **every** table (`alter table ... enable row level security;`) and write policies for
  what anonymous or signed-in users may do (`auth.uid()` for per-user rows, skill `galon-auth`).
- A table with RLS and no policy is closed to the anon key (`get_database_api` warns `rls_no_policy`; that is fine for
  tables you want closed).
- For server-only logic, write `security definer` SQL functions that check their inputs, grant `execute` to the roles
  that need them, and call them as RPC from a Galon Function.

## Approval model (never skip)

- Read and write actions (list, read, migrate) run directly. **Spend, destructive and public** actions wait for a
  person under OAuth: `backend.create` (even a free Starter), `backend.data_api`, `backend.delete`, `backend.restore`,
  widening sign-in (`set_database_auth`). Send the carried `request_approval`, give the `console_url`, wait.
- **You never approve.** No browser clicks on the approval page, no console routes, no payment details.
- After `completed`, verify: `list_databases` shows the base, `get_database_api` shows `active`. A `failed` approval has
  an `error_code` (for example `backend_starter_limit_reached`): report it, do not loop.
- Approvals expire (`expires_at`): request again.
- With an API key, `create_database` and `delete_database` run directly within the key's scopes and spending cap.
  Ask the person first anyway.

## Real limits

| Limit | Value |
|---|---|
| Hosted databases per project (default) | 3 |
| Storage per hosted database (default) | 500 MB |
| Connections per hosted database (default) | 20 (no pooler: connect directly) |
| Free Starter databases | 1 per environment of the account |
| Migrations per call / SQL per migration | 100 / 262,144 characters |
| Data API rate | `get_database_api` shows the configured limits; in practice bursts of a few RPC per second from a Function got 429 well below them |

Handle 429 from the data API: retry once after about 1 s, then answer `503` with `Retry-After` to your own client.
The data API sends no `Retry-After` itself. Batch work into fewer RPC calls (one SQL function that does several steps).

When the balance no longer covers one hour, a hosted database becomes read-only; after 72 hours it is paused (data kept);
it is deleted 30 days after the pause, after notices to the administrators.

## Common errors

| Code | Fix |
|---|---|
| `approval_required` (403) | Send the carried `request_approval`, wait with `get_approval` |
| `scope_missing` (403) | The connection lacks `database:read` or `database:create`: give the person the `console_url` |
| `backend_starter_limit_reached` (409) | One Starter per environment: delete the unused one (person approves) or use hosted |
| `backend_hosted_limit_reached` (409) | Project quota reached: delete a database or raise the plan |
| `backend_database_name_taken` (409) | Pick another name, or reuse the existing database |
| `backend_confirmation_required` (409) | Live database: ask the person, then send `confirm: true` |
| `backend_migration_transaction_control_forbidden` | Remove `BEGIN`/`COMMIT`/`ROLLBACK` |
| `backend_migration_checksum_mismatch` | Do not edit an applied version: add a new one |
| `idempotency_key_required` / `idempotency_key_invalid` | Send a key of 16 to 128 characters `[A-Za-z0-9_.:-]` |
| `top_up_balance` | The person tops up the balance on a Galon page; wait |
| data API `429` | Back off; reduce calls per request |
| RPC `404` / not found right after a migration | Add `notify pgrst, 'reload schema';` in a new migration |

Sources: https://cloud.galon.ai/cloud/docs/services/backend, https://cloud.galon.ai/llms-full.txt, OpenAPI at
https://api.galon.ai/v1/openapi.json. If they disagree with this skill, trust them and report it.
