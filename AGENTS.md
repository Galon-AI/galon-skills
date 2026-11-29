# Galon Cloud skills: index for coding agents

This file is the entry point for agents that read `AGENTS.md` (Codex, Cursor, Gemini CLI through
`gemini-extension.json`, and others). Read the skill that matches the task before acting on Galon Cloud.

| Task | Read |
|---|---|
| Put a site or web app online, previews, production, rollback | [skills/galon-deploy/SKILL.md](skills/galon-deploy/SKILL.md) |
| Server code: Galon Functions, server apps, variables and secrets | [skills/galon-backend/SKILL.md](skills/galon-backend/SKILL.md) |
| Sign-in for app users, per-user data, agent sign-in to Galon | [skills/galon-auth/SKILL.md](skills/galon-auth/SKILL.md) |
| PostgreSQL databases, migrations, row level security, data API | [skills/galon-database/SKILL.md](skills/galon-database/SKILL.md) |
| Files, large uploads with multipart and resume, links | [skills/galon-storage/SKILL.md](skills/galon-storage/SKILL.md) |
| Transactional email, sending domains, webhooks | [skills/galon-email/SKILL.md](skills/galon-email/SKILL.md) |
| Search indexes, reading web pages and sites | [skills/galon-search/SKILL.md](skills/galon-search/SKILL.md) |
| Geocoding, routes, matrices, isochrones, maps | [skills/galon-geo/SKILL.md](skills/galon-geo/SKILL.md) |
| AI models: chat completions, embeddings | [skills/galon-ai/SKILL.md](skills/galon-ai/SKILL.md) |
| A complete app end to end | [skills/galon-fullstack/SKILL.md](skills/galon-fullstack/SKILL.md) |

## Rules that apply to every Galon task

1. Start with `get_status` (MCP) or `GET https://api.galon.ai/v1/tools` (REST): use only what it lists.
2. Never invent a tool, route or field. Sources of truth: the OpenAPI contract https://api.galon.ai/v1/openapi.json,
   then https://cloud.galon.ai/llms-full.txt. If a skill disagrees with them, trust them and report it.
3. With an app connected by OAuth, spend, destructive, public and production actions wait for a person: send the
   `request_approval` carried by the refusal, give the person its `console_url`, poll `get_approval`.
   **The AI never approves**, never clicks the approval page, never asks for payment details.
4. After an approval, verify the real result (job status, resource, HTTP check).
5. A secret never passes through the AI: the person pastes it on a Galon page (`request_secret`, Variables).
6. On an error, act on `error.code` and follow `next_action`; a `console_url` means a person acts.
7. Send a unique idempotency key with every write and reuse it when retrying the same request.
