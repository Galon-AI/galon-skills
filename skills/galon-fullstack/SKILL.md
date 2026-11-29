---
name: galon-fullstack
description: Build and ship a complete app end to end on Galon Cloud - a front end on Galon Deploy, an API on Galon Functions, a PostgreSQL database with sign-in, files, email, search, maps and AI - in the right order, with the fewest human approvals, and with every step verified. Use when the user asks to build a whole product (SaaS, store, CRM, chatbot, marketplace, booking or carpooling app) on Galon, or to take an existing project from local to production on Galon. Orchestrates the other galon-* skills.
license: MIT
---

# A complete app on Galon, end to end

Use the focused skills for details: `galon-deploy`, `galon-backend`, `galon-database`, `galon-auth`, `galon-storage`,
`galon-email`, `galon-search`, `galon-geo`, `galon-ai`. This skill gives the order, the plan and the checks.

## 0. Learn what this connection can do

1. `get_status`: project, environment (`test` or `live`), services, tools. One connection works in one project:
   `galon_call list_projects` shows the others; moving the app to another project is a person's step
   (`switch_project_link`, then the client reconnects).
2. `galon_actions {service: "<name>"}`: every action with `allowed`, `missing_permission`, `risk` and `approval`.
   A missing permission is added by a person (`reconsent.console_url`); you cannot widen a connection.
3. `get_free_plan`, `get_pricing`, `get_billing {section: "limits"}`: tell the person what is free and what costs
   money **before** the plan below.

## 1. Write the plan and show it

List every resource and mark each one that needs a person's approval when the app is connected by OAuth:

| Step | Resource | Approval |
|---|---|---|
| 1 | Database (free Starter or hosted) | yes: `backend.create` |
| 2 | Data API of that database | yes: `backend.data_api` |
| 3 | Schema and RLS migrations | no (a live database needs `confirm: true` after the person's yes) |
| 4 | Sign-up opened, site and redirect URLs | yes when widening: `api.call` (`set_database_auth`) |
| 5 | Project variables (public settings) | no; **secrets are pasted by the person** (`request_secret` or Variables) |
| 6 | Function source upload | no |
| 7 | Function deploy | yes: `functions.deploy` |
| 8 | Readable function address | yes: `functions.address` (free, public, permanent) |
| 9 | Front end preview | no (free, private) |
| 10 | Readable site address | yes: `api.call` (`set_page_address`) |
| 11 | Production promotion | yes: `deploy.promote` |

Approvals requested close together may be grouped into one approval plan for the person. Request them **in the order
they must run**; never request two deploys of the same function together.

## 2. Build in this order (each step needs the previous one)

1. **Database**: create, then `list_databases` for its id. Migrations with RLS on every table. If you add SQL
   functions for RPC, end the migration with `notify pgrst, 'reload schema';`.
2. **Data API**: approve, then `get_database_api` for `url` and the anon key.
3. **Variables**: set public settings (allowed origins, public URL, data API URL) with `set_project_variable`
   (`secret: false`, with an `idempotency_key`). Ask the person for secrets with `request_secret`. Do this **before**
   the function deploy: a function reads its variables at deploy time.
4. **Function**: test it locally (call its `fetch` with `Request` objects), upload, request the deploy, wait, then read
   `get_function_job` and call `/api/health`.
5. **Front end**: build, point it at the function URL, `deploy_archive` to a preview. A preview may call
   `https://*.fn.galon.page` and nothing else cross-origin.
6. **Production**: live project, readable address, promotion. Then a production `_headers` file sets your CSP.

## 3. Verify every step yourself

- After every approval: `get_approval` says `completed` **and** the real resource shows it (`list_databases`,
  `get_database_api` active, `get_function_job` final with a revision, `get_production` with the new release, an
  HTTPS 200 from the address). Approval status and job status have disagreed before: report any mismatch.
- Run your own end-to-end test against the deployed URLs (create, read, sign in, error cases, CORS from a foreign
  origin refused).
- Read `get_billing {section: "costs"}` at the end and give the person the total spent.

## Limits that shape the architecture

- **Big files go straight to Storage**, never through a function (request body about 10 MiB, response cut at about
  20 s). Upload from a server, the CLI or a script; browsers cannot PUT to Storage today.
- **Data API rate**: a few RPC per second from a function can hit 429 well below the announced limit. Do several steps
  in one SQL function, retry once after 1 s, then answer 503 with `Retry-After`.
- **No secret in code, prompts or logs.** Names starting with `GALON_` are reserved for variables.
- **Public URL inside a function**: `request.url` is internal; use a variable or the `Host` header.
- **Previews are private** (Bearer token or console Visit). Only production is public.
- **Server-language apps** need a verified account email (`deploy_email_unverified`).
- **Test users and test data**: there is no admin delete for app users; use marked test emails and say they remain.

## Common errors across the chain

| Symptom | Cause and fix |
|---|---|
| `approval_required` | Expected under OAuth: send the carried `request_approval`, give the `console_url`, wait |
| `scope_missing` | The connection lacks a permission: give the person `next_action.console_url` (or `reconsent.console_url` from `galon_actions`) |
| Approval `completed` but nothing changed | Read the job (`get_function_job`), the resource (`list_databases`, `get_production`); report the mismatch |
| Approval `failed` with `error_code` | Read the code (`backend_starter_limit_reached`, `functions_balance_exhausted`...) and fix the cause before asking again |
| Approval `expired` | Ask again; tell the person how long the new link lasts (`expires_at`) |
| Front end in preview cannot reach an API | Preview CSP: only `*.fn.galon.page` and the same origin are allowed |
| Function 502 on uploads | Body too big: send the bytes straight to Storage |
| Function sees an old setting | Variables are read at deploy: deploy again |
| RPC not found after a migration | `notify pgrst, 'reload schema';` in a new migration |
| `top_up_balance`, `raise_app_spend_limit` | A person tops up or raises the cap on a Galon page; wait |

## Approval model (never skip)

- With OAuth, spend, destructive, public and production actions return `approval_required` with a ready
  `request_approval`. Send it, give the person the `console_url`, poll `get_approval` until it is final.
- **You never approve.** Do not click the approval page with a browser tool, do not call console routes, never ask
  for a password, a card or a payment detail, never type a domain transfer code. If your client shows a
  confirmation dialog (MCP elicitation), only the person answers it.
- Approvals expire (`expires_at`): request again, and say so to the person.
- With an API key, the same actions run directly within the key's scopes and spending cap: ask the person anyway.
- Stop and ask when a step would cost more than the person agreed to.

See `references/approval-model.md` for every action that needs a person and `references/pitfalls.md` for the
pitfalls found while building real apps on Galon.

Sources: https://cloud.galon.ai/llms-full.txt, https://cloud.galon.ai/mcp.md, OpenAPI at
https://api.galon.ai/v1/openapi.json. If they disagree with this skill, trust them and report it.
