---
name: galon-auth
description: Add sign-in for the users of an app built on Galon Cloud - email code (6 digits), magic link, password or an OAuth provider - through the auth of the Galon Backend data API (supabase-js compatible), with row level security per user and token checks in a Galon Function. Also explains how an AI agent itself signs in to Galon (OAuth connection versus API key). Use when the user asks for login, sign-up, accounts, protected pages, per-user data, or when a Galon auth call fails.
license: MIT
---

# Sign-in on Galon

Two different things are called "auth":

1. **Your agent signing in to Galon** (to deploy, create databases...). Recommended: the MCP connection with
   OAuth (the person signs in to Galon in the browser, picks the project and the permissions; no key is copied). For
   servers and CI: an API key in `GALON_API_KEY`, created by a person in the console with the exact scopes.
   An agent cannot create a key, widen a connection or approve its own consent. A missing permission returns
   `scope_missing` with `next_action.console_url`: give it to the person.
2. **The users of your app signing in**: handled by the data API of a Galon Backend database. The rest of this skill.

## Prerequisites

- A database with its data API active (skill `galon-database`): `get_database_api {id}` gives `url` and the public
  `anon` key.
- `galon_call get_database_auth {database_id}` reads the sign-in settings: password, magic link, email code, sign-ups,
  email confirmation, `site_url`, `redirect_urls`, providers (client id only) and the OAuth `callback_url`.

Defaults to expect on a database created by an app connected with OAuth: **sign-ups off** (`signup_enabled: false`),
email confirmation on, and **no passwords** (sign-in by email code or link).

## Change the settings

| Goal | Action | Approval under OAuth |
|---|---|---|
| Open sign-ups, add a redirect URL, set `site_url`, turn a method back on | `galon_call set_database_auth` with `params.body: {"signup_enabled": true, "site_url": "https://<name>.galon.page", "redirect_urls": [...]}` | **Yes** (it widens sign-in: `api.call`) |
| Close sign-ups, turn a method off, require email confirmation | same action | No (narrowing is direct) |
| Allow passwords (at least 12 characters) or go passwordless | `PUT /v1/backend/databases/{id}/api/auth/sign-in {"password_enabled": true}` | Follow the refusal if any |
| Add Google, GitHub or another provider | `galon_call request_database_auth_provider {database_id, provider}` returns `setup_url` and `callback_url` | A **person** pastes the client id and client secret on the `setup_url` page; then poll `get_database_auth` until `providers.<p>.enabled` is true |

Rules: at least one sign-in method stays on (`409 backend_auth_no_sign_in_method`); `redirect_urls` are https (or
`http://localhost`), 20 at most. A provider client secret never goes through the AI and is never returned.

## Client code (browser), supabase-js

```js
import { createClient } from "@supabase/supabase-js";
const db = createClient(DATA_API_URL, ANON_KEY); // both are public; never ship the service_role key

await db.auth.signInWithOtp({ email, options: { emailRedirectTo: "https://<name>.galon.page/" } });
const { data, error } = await db.auth.verifyOtp({ email, token: sixDigitCode, type: "email" });
const { data: { session } } = await db.auth.getSession(); // session.access_token
```

Sign-in emails are sent by Galon on behalf of the app, in the user's language.

## Per-user data with row level security

```sql
alter table notes enable row level security;
create policy "own notes: read"  on notes for select using (owner = auth.uid());
create policy "own notes: write" on notes for insert with check (owner = auth.uid());
```

Apply it with `apply_migrations` (skill `galon-database`). Without a policy, a table with RLS is closed to everyone
using the anon key.

## Check a user token on the server (Galon Function)

```js
async function currentUser(request, env) {
  const auth = request.headers.get("Authorization") || "";
  if (!/^Bearer [A-Za-z0-9._~+\/=-]{20,4096}$/.test(auth)) return null;
  const r = await fetch(env.DATA_API_URL + "/auth/v1/user", {
    headers: { apikey: env.DATA_API_ANON_KEY, Authorization: auth },
    signal: AbortSignal.timeout(8000),
  });
  return r.ok ? r.json() : null;
}
```

`DATA_API_URL` and `DATA_API_ANON_KEY` are project variables (skill `galon-backend`). The anon key is public but
looks like a key: if Galon refuses to let the AI set it (`project_secret_human_only`), the person pastes it in
Variables.

## Approval model (never skip)

- Narrowing sign-in is direct. **Widening** it (open sign-ups, new redirect URL or site, a method back on) is a public
  action: under OAuth the refusal `approval_required` carries the ready `request_approval`; send it, give the person its
  `console_url`, wait with `get_approval`, then re-read `get_database_auth` to confirm.
- **You never approve**, never click the approval page with a browser tool, never ask the person for their Galon
  password or a provider secret. A secret is pasted by the person on a Galon page.
- Approvals expire (`expires_at`): request again.

## Limits and known gaps

| Item | Value |
|---|---|
| Redirect URLs | 20 at most, https or `http://localhost` |
| Password length when passwords are on | 12 characters at least; known leaked passwords can be refused |
| Deleting a test user | No admin action today: use clearly marked test emails and tell the person they remain |
| Reading confirmation emails | An AI has no test inbox: a person completes the email step, or you test with the 6-digit code they read to you |

## Common errors

| Code | Fix |
|---|---|
| `approval_required` | Send the carried `request_approval` and wait |
| `backend_auth_no_sign_in_method` (409) | Keep at least one method on |
| `backend_auth_sign_in_not_served` (404) | Passwordless settings are not open on this platform: keep the defaults |
| `scope_missing` | `database:read` to read, `database:create` to change: give the person the `console_url` |
| data API `401` on `/auth/v1/user` | The user token expired or is wrong: sign in again |
| data API `429` | Back off and retry later; do not loop sign-in emails |

Sources: OpenAPI https://api.galon.ai/v1/openapi.json (`get_database_auth`, `set_database_auth`,
`set_database_sign_in`, `request_database_auth_provider`), https://cloud.galon.ai/llms-full.txt.
