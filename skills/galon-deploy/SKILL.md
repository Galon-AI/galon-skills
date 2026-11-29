---
name: galon-deploy
description: Deploy a website or a web app on Galon Cloud - a static site (index.html, a React, Vue or Vite build) or a server app (Python, Node.js, Go, PHP, Dockerfile) - to a private preview, then to production on a galon.page address or a custom domain after a person approves. Use when the user asks to put a site or app online, get a preview link, publish, promote to production, roll back, or read why a Galon deploy failed. Works through the Galon MCP server, the galon CLI or the REST API.
license: MIT
---

# Deploy on Galon

Galon Deploy turns a folder, an archive or a commit of a connected GitHub repository into a **private preview**. A
preview can become **production** only through a promotion that a person approves.

## Pick the channel the environment offers

1. **MCP tools** (Claude, ChatGPT, Cursor, VS Code, Claude Code...): server `https://api.galon.ai/v1/mcp`. If no Galon
   tool is visible, ask the person to connect it (see "Connect" below). Do not invent tool names: call `get_status`
   first, it lists the tools this connection can call.
2. **The `galon` CLI** (a shell is available and `galon --version` works): `pip install galon`, then `galon login`
   (browser sign-in, no key to copy). `galon doctor` says what is missing.
3. **REST API** (server, CI): base `https://api.galon.ai/v1`, header `Authorization: Bearer $GALON_API_KEY`, a unique
   `Idempotency-Key` on every write. Never put the key in code, a prompt, a log or a repository.

## Static site or SPA, through MCP

1. `get_status`: project, environment (`test` or `live`) and the tools you may call.
2. Build locally if the project has a build step (`npm run build` gives `dist/` or `build/`). Deploy the **output**
   folder, never the source.
3. `deploy_archive` with:
   - `idempotency_key`: 16 to 128 characters, new for each deploy, the same when you retry the same deploy;
   - `files`: `{ "index.html": "...", "assets/app.js": "..." }` (text files only), **or**
     `archive_base64`: a ZIP or tar of the folder, base64 encoded, when there are binary files (images, fonts);
   - optional `expires_at`: ISO 8601, at most 7 days ahead.
   `scripts/pack_site.py <folder>` (in this skill) builds these arguments and checks every limit below before you send.
4. If `wait.outcome` is not `ready`, call `advance_deploy {id}` until the status is `ready` or `failed`.
   `get_deploy {id}` reads a deploy without running a step; `galon_call get_build_logs {journey_id}` reads the log.
5. Report to the person: the preview address, its end date, and how to open it (see "Previews are private").

## Server app (Python, Node.js, Go, PHP, Dockerfile)

Same tools. The archive root holds `requirements.txt`, `pyproject.toml`, `Pipfile`, `setup.py`, a `Procfile` or a
`Dockerfile`, and the app **listens on the `PORT` environment variable**. Give it a `/health` route that answers 200
quickly. Server-language deploys need an account whose email address is verified (`deploy_email_unverified`: the person
signs in to the console with the email sign-in link). Read `get_pricing` before: a server app may be billed by usage.

## Through the CLI

```bash
galon login                         # browser sign-in, choose the project
galon deploy ./dist                 # same as: galon deploy folder ./dist
galon deploy ./dist --dry-run       # list what would be sent, send nothing
galon deploy list                   # recent previews
galon status djy_...                # one deploy and its steps
galon deploy logs djy_... --follow  # build log
galon promote djy_... --yes         # live project: production (a person approves when signed in by OAuth)
galon rollback --yes                # live project: previous release
```

Exit codes: 0 ok, 3 not signed in, 4 auth, 6 conflict, 7 rate limited, 8 unavailable, 10 deploy failed.

## Through REST

```text
POST /v1/deploy/archives            {"files": {...}} or {"archive_base64": "..."}  (JSON body at most 1 MiB)
                                     or the raw ZIP/tar with Content-Type application/zip (at most 25 MiB)
                                     header Prefer: wait=20 runs the steps inside the request
POST /v1/deploy/journeys/{id}/resume  until status is ready or failed
GET  /v1/deploy/journeys/{id}         read; GET /v1/deploy/journeys/{id}/build-logs
```

## From a GitHub repository

All with `galon_call`: `connect_github` returns an `authorize_url` that **the person** opens and approves on GitHub;
`get_github_connection` shows the connection id and the allowed repositories; `link_github_repository` links one;
then `start_deploy` (MCP) or `galon deploy start --repository owner/name --commit <sha> --installation <id> --domain <d>`.
There is no "deploy this repository" button URL today: do not invent one.

## Previews are private

- A preview answers only with its `preview_access_token`: a program sends `Authorization: Bearer <token>`. A browser
  cannot type it. The person opens the preview from the console (**Deploy > Visit**) or with a share link made there.
  When the answer carries `preview_open_url` (with `preview_open_expires_at`), it is a link the person can open in a
  browser: give it to that person only, like a password.
- Treat the token as a secret: do not paste it in a public place. Never promise "anyone can open this link".
- `mode: simulation` and a `.example` domain in the deploy body are placeholders: the `prv-....galon.page` address
  is real.
- Unknown paths answer `index.html` (single-page apps work without extra config).
- The preview gets Galon's own CSP: the page may connect to its own origin and to `https://*.fn.galon.page` (your
  Galon Functions) only. Calls to other origins (other APIs, Storage transfer addresses) are blocked in a preview.
  Your `_headers` file is reported (`headers_file`) and applied in production, not in the preview.

## Production (a person approves)

- Production lives in a **live** project. Read `get_production` (plan, included sites, usage, current release) and
  `list_plans`. Tell the person what production costs (`get_pricing`, `list_plans`) before asking.
- Readable address: `galon_call check_page_address {slug}` (read only), then `set_page_address` with
  `params.body: {"slug": "<name>"}`. It is public: under OAuth it needs its own approval. Without it, the first
  promotion derives `<name>.galon.page` from the project name.
- Promote: `galon_call promote_production` with `params.body: {"journey_id": "djy_..."}`. Under OAuth the refusal
  `approval_required` carries the ready `request_approval` (action `deploy.promote`). Send it, give the person the
  `console_url`, wait with `get_approval`.
- After `completed`, **verify**: `get_production` shows the new release, and an HTTPS GET of the address answers 200.
- Custom domain: `add_site_domain` (live key or connection, production risk), then `verify_site_domain`.
- Roll back: `rollback_production` (production risk, approval under OAuth).

## Approval model (never skip)

- Read and write actions run directly. **Spend, destructive, public and production** actions wait for a person when the
  app is connected by OAuth: the refusal `approval_required` carries a ready `request_approval`. Send it unchanged,
  give the person its `console_url` (a Galon approval page), then poll `get_approval` until `completed`, `failed`,
  `denied` or `expired`.
- **You never approve.** Do not open the approval page in a browser tool to click it, do not call console routes, do
  not ask the person for a password, a card or a payment detail. If your client shows a confirmation dialog
  (MCP elicitation), only the person answers it.
- An approval can expire (`expires_at`): ask again with a new `request_approval`.
- `completed` is not proof: read the real result (`get_production`, `get_deploy`, an HTTP check). Report a mismatch.
- With an API key the same actions run directly within the key's scopes and spending cap. Still ask the person before
  anything that spends, deletes, publishes or changes production.

## Real limits

| Limit | Value |
|---|---|
| MCP `deploy_archive`: files in `files` | 512 |
| MCP `deploy_archive`: one file in `files`, or the whole `archive_base64` | 524,288 characters |
| REST raw archive uploaded | 25 MiB |
| Files per archive / one file / content in total / decompressed | 512 / 2 MiB / 10 MiB / 40 MiB |
| Free preview deploys per account and UTC day | 100 (`galon_call get_deploy_quotas` shows what is left) |
| Preview builds running at once per account | 1 (the next one waits) |
| Build: install / build / total | 10 min / 15 min / 20 min |
| Build machine | 2 vCPU, 3 GiB |
| Preview lifetime | default 00:00 UTC four days later, at most 7 days |
| Steps run inside one `deploy_archive` call | about 20 s, then `advance_deploy` |

Archives refuse links, devices, absolute paths, `..` and `.git`. A single top-level folder holding `index.html` is
stripped. Big media do not belong in a deploy: put them in Galon Storage (skill `galon-storage`).

## Common errors

| Code | Meaning | Fix |
|---|---|---|
| `scope_missing` | The connection lacks `deploy:create` (or `job:read`) | Give the person `next_action.console_url` to add it; you cannot widen it |
| `approval_required` | A production, public or destructive step under OAuth | Send the carried `request_approval`, wait with `get_approval` |
| `deploy_email_unverified` | Server app on an account without a verified email | The person signs in with the email link in the console |
| `deploy_production_live_key_required` | Production from a test project | Use a live project (`galon_call list_projects`, `switch_project_link`) |
| `deploy_preview_in_production` (409) | Deleting the preview that serves production | Keep it |
| `413` / `422` | Archive too big or invalid | Fix the archive; do not retry it unchanged |
| `429` | Too many writes | Wait, retry with the same `idempotency_key` |
| scan `verdict: PASS` with `counts.secrets > 0` | Possible secrets found; production will ask a confirmation | Read the findings, remove real secrets, say so to the person |

On any error read `structuredContent.error.code` (MCP) or `detail.code` (REST) and follow `next_action`. A
`console_url` means a person must act: give it and wait.

## Connect (once)

- Claude Code: `claude mcp add --transport http galon https://api.galon.ai/v1/mcp`
- Codex: `codex mcp add galon --url https://api.galon.ai/v1/mcp` then `codex mcp login galon`
- Gemini CLI: `gemini mcp add --transport http galon https://api.galon.ai/v1/mcp`
- Claude.ai / Claude Desktop: Customize > Connectors > Add custom connector, URL above, then sign in to Galon.
- Every client: https://cloud.galon.ai/cloud/docs/ai-assistants

Sources of truth: https://cloud.galon.ai/llms-full.txt and the OpenAPI contract https://api.galon.ai/v1/openapi.json.
If they disagree with this skill, trust them and report the mismatch.
