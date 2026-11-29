---
name: galon-backend
description: Write and run server-side code on Galon Cloud - a Galon Function (a JavaScript ES module with export default fetch, served at its own HTTPS address) or a server app on Galon Deploy - with project variables and secrets, CORS, and calls to other Galon services. Use when the user needs an API endpoint, a webhook receiver, a server that holds a key, a scheduled task, or any backend logic behind a Galon site. Covers the Galon MCP tools, the galon CLI and the REST API, the approval a person gives before a deploy, and the real runtime limits.
license: MIT
---

# Server code on Galon

Two ways to run backend code:

| Need | Use |
|---|---|
| Small HTTP API, webhook, glue code, fast cold start | **Galon Functions**: one ES module, `fetch(request, env, ctx)` |
| A framework app (FastAPI, Django, Express, Go) or long-lived process | **Server app on Galon Deploy** (skill `galon-deploy`): archive with `requirements.txt`, `Procfile` or `Dockerfile`, listening on `PORT` |

Data lives in Galon Backend (skill `galon-database`); files in Galon Storage (skill `galon-storage`).

## Function module format

```js
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/api/health") return Response.json({ ok: true });
    return new Response("Not found", { status: 404 });
  },
  // optional: async scheduled(controller, env, ctx) { ... }
};
```

- Service-worker scripts and WebAssembly are refused. Outbound calls: HTTPS on port 443, by host name only (IP
  addresses, private networks, credentials in URLs and other ports are refused).
- `env.NAME` holds the project variables and secrets of the environment, **as they were at deploy time**: deploy again
  after any change.
- `request.url` is an internal address (`http://127.0.0.1:.../`), not the public one. Build public links from a
  variable you set (for example `PUBLIC_URL`) or from the `Host` header.
- Add CORS headers yourself. A Galon preview page may call `https://*.fn.galon.page`; allow exactly the origins you
  need (for example `https://<name>.galon.page`), never `*` with credentials.

## Deploy a Function through MCP

1. `get_status`. Then `galon_actions {service: "functions"}` shows each action with `allowed` and its approval.
2. Upload the source: `galon_call` action `upload_function_source` with
   `params: {"body_text": "<the ES module>", "content_type": "application/javascript"}` (or the `upload_function_source`
   tool at `https://api.galon.ai/v1/mcp/functions`). Keep `source_ref` and `source_sha256` from the answer.
3. Deploy:
   - **OAuth connection** (Claude, ChatGPT, Cursor...): `request_approval` with action `functions.deploy` and
     `input: {"name": "<name>", "source_ref": "art_...", "source_sha256": "<hex>"}` (no other field is accepted).
     Give the person the `console_url`, then poll `get_approval`.
   - **API key**: `deploy_function` with `name` (`[a-z][a-z0-9-]{0,39}`), `source_ref`, `source_sha256`,
     `environment` (the key's: `test` or `live`), `compatibility_date` (`YYYY-MM-DD`), optional `address`.
4. When the approval says `completed`, read `job_id` and call `get_function_job` until the job is final. **Check the
   job status, not only the approval**: an approval can read `completed` while its job failed. Then call the function
   (`GET <url>/api/health`) and confirm the new revision answers.
5. Readable address `<label>.fn.galon.page`: free, public and permanent; under OAuth it is a separate approval
   (`request_approval` action `functions.address`, or `galon_call set_function_address {name, address}`).

Never queue two deploys of the same function before the first one is done: they can conflict
(`functions_revision_conflict`) and only one revision is served.

## Through the CLI or REST

```bash
galon functions upload-function-source --body-file worker.js --content-type application/javascript
galon functions deploy-function --body '{"name":"hello","source_ref":"art_...","source_sha256":"...","environment":"test","compatibility_date":"2026-11-01"}' --wait
galon functions get-function-job <job_id>
galon secrets list                  # names only, values are never shown
galon secrets set NAME --public     # an ordinary value from stdin; a secret opens the console to paste it
```

```text
POST /v1/functions/sources        Content-Type: application/javascript, body = the module   -> source_ref, source_sha256
POST /v1/functions/deployments    Idempotency-Key required   -> 202, job and public url
GET  /v1/functions/jobs/{job_id}  until the status is final
GET  /v1/functions/variables      PUT /v1/functions/variables/{name}   DELETE /v1/functions/variables/{name}
```

## Variables and secrets

- An AI sets only ordinary settings: `galon_call set_project_variable` with `secret: false` (it needs an
  `idempotency_key`). A value or a name that looks like a secret is refused with `project_secret_human_only`.
- A **secret never passes through the AI**. Ask for it with `galon_call request_secret` (it returns a `secret_url`
  where the person pastes the value; the link is short-lived) or send the person to the project's Variables screen.
- Names starting with `GALON_` are reserved. Pick your own prefix (`APP_`, `AI_API_KEY`...).
- To call other Galon services from a function (AI, Mail, Storage), the function needs an API key with the exact
  scopes, created by a person in the console and saved as a secret variable. There is no automatic service binding.

## Approval model (never skip)

- Read and write actions run directly. **Spend, destructive, public and production** actions wait for a person when the
  app is connected by OAuth: deploying or deleting a function, choosing its address, deleting a variable. The refusal
  `approval_required` carries a ready `request_approval`: send it, give the person its `console_url`, wait with
  `get_approval`.
- **You never approve.** Do not click the approval page with a browser tool, do not call console routes, never ask for
  payment details. If your client shows a confirmation dialog, only the person answers it.
- Approvals can expire (`expires_at`): request again. Several requests made close together may be grouped into one
  approval plan: request them in the order they must run, one function at a time.
- Set variables **before** the approved deploy, or the function starts without them and needs another deploy.
- With an API key the same actions run directly. Still ask the person before deploying to `live` or deleting.

## Real limits

| Limit | Value |
|---|---|
| Script size (default) | 1 MiB (the MCP `upload_function_source` source field: 400,000 characters) |
| Request body | 10 MiB; between about 4.5 and 9 MiB the platform may answer 502 before your code runs |
| Response | buffered, not streamed; plan for about **20 s** at most (the documented timeout is 30 s, measured cuts at about 20 s) |
| Variables and secrets per environment | 100 |
| Variable value / secret value | 4 KiB / 8 KiB |

Consequences: **send big files straight to Galon Storage** (skill `galon-storage`) and let the function only reserve
and confirm uploads; split long jobs; set your own timeouts on outbound calls (for example 8 s) and answer a clear error.
Deploying needs a positive prepaid balance; requests and CPU time are billed by usage (`get_functions_pricing`).

## Common errors

| Status, code | Fix |
|---|---|
| 403 `approval_required` | Send the carried `request_approval` (`functions.deploy` or `functions.delete`) and wait |
| 403 `scope_missing` | The connection lacks `functions:deploy` or `job:read`: give the person `next_action.console_url` |
| 403 `functions_tenant_not_allowed` | Functions is not open to this account: tell the person |
| 403 `functions_environment_mismatch` | `environment` must be the key's |
| 400 `idempotency_key_required` | Add an idempotency key (MCP: `idempotency_key` argument of `galon_call`) |
| 415 / 422 `functions_module_not_js` | Send JavaScript (`content_type: application/javascript`) with `export default` |
| 413 `functions_module_too_large` / `functions_request_too_large` | Shrink the script / send bytes to Storage |
| 504 `functions_timeout` | Make the request shorter; answer within about 20 s |
| 402 `functions_balance_exhausted`, `functions_account_blocked` | The person tops up the balance (a Galon page); wait |
| 409 `functions_operation_in_progress` | Wait for the running deploy, then retry |
| 503 `functions_temporarily_unavailable` | Retry with backoff and the same idempotency key |

Read `structuredContent.error.code` (MCP) or `detail.code` (REST) and follow `next_action`; a `console_url` means a
person acts.

Sources: https://cloud.galon.ai/cloud/docs/services/functions, https://cloud.galon.ai/llms-full.txt, OpenAPI at
https://api.galon.ai/v1/openapi.json. If they disagree with this skill, trust them and report it.
