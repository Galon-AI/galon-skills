# Galon Cloud skills for AI agents

[![License: MIT](https://img.shields.io/badge/license-MIT-D9B65C)](LICENSE) [![Agent Skills](https://img.shields.io/badge/Agent%20Skills-SKILL.md-1A1812)](skills) [![MCP](https://img.shields.io/badge/MCP-api.galon.ai%2Fv1%2Fmcp-D9B65C)](https://cloud.galon.ai/mcp.md)

**Teach your AI to build on Galon Cloud correctly.** Ten [Agent Skills](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview)
(one folder, one `SKILL.md` each) that tell Claude, Codex, Cursor, Gemini CLI and other agents how to deploy, add a
backend, sign-in, a database, files, email, search, maps and AI models on [Galon Cloud](https://cloud.galon.ai), through
the Galon MCP server, the `galon` CLI or the REST API, whichever the environment offers.

Every skill states the **approval model** (a person approves paid, destructive, public and production acts on a Galon
page; the AI never approves), the **real limits**, and the **common errors with their fix**. The pitfalls come from
real apps built on the live platform.

| Skill | Use it to |
|---|---|
| [`galon-deploy`](skills/galon-deploy/SKILL.md) | put a static site, an SPA or a server app online: preview, production, rollback |
| [`galon-backend`](skills/galon-backend/SKILL.md) | run server code: Galon Functions, server apps, variables and secrets |
| [`galon-auth`](skills/galon-auth/SKILL.md) | add sign-in for app users (email code, link, password, providers) and per-user data |
| [`galon-database`](skills/galon-database/SKILL.md) | create PostgreSQL databases, migrations, row level security, the data API |
| [`galon-storage`](skills/galon-storage/SKILL.md) | store files, including large files with multipart upload and resume |
| [`galon-email`](skills/galon-email/SKILL.md) | send transactional email from a verified domain, templates, webhooks |
| [`galon-search`](skills/galon-search/SKILL.md) | add full-text search, read web pages and sites as Markdown |
| [`galon-geo`](skills/galon-geo/SKILL.md) | geocode, route, distance matrices, isochrones, map tiles |
| [`galon-ai`](skills/galon-ai/SKILL.md) | call AI models (chat completions, embeddings) with a budget |
| [`galon-fullstack`](skills/galon-fullstack/SKILL.md) | build a complete app end to end, in the right order, verified |

## Install

### Claude Code: plugin (skills and the Galon MCP server together)

```text
/plugin marketplace add Galon-AI/galon-skills
/plugin install galon@galon
```

The plugin adds the ten skills and the Galon MCP server (`https://api.galon.ai/v1/mcp`). The first Galon tool call
asks you to sign in to Galon in the browser and choose the project and its permissions.

### Claude Code: skills folder only

```bash
git clone https://github.com/Galon-AI/galon-skills.git
cp -r galon-skills/skills/* ~/.claude/skills/          # for you, in every project
# or: cp -r galon-skills/skills/* .claude/skills/      # for one project, shared through git
claude mcp add --transport http galon https://api.galon.ai/v1/mcp
```

### Claude.ai and Claude Desktop

1. Build one ZIP per skill: `python3 scripts/export.py zips` (files in `dist/`).
2. In Claude, open **Settings > Capabilities**, make sure code execution and skills are on, then upload the ZIP of each
   skill you want (Skills > Upload skill).
3. Connect Galon: **Customize > Connectors > Add custom connector**, URL `https://api.galon.ai/v1/mcp`, then sign in.

### OpenAI Codex, Cursor and agents that read `AGENTS.md`

Clone this repository into your project (or a folder your agent reads) and keep [`AGENTS.md`](AGENTS.md) at the root:
it indexes the skills and the rules every Galon task follows.

- Codex: `codex mcp add galon --url https://api.galon.ai/v1/mcp`, then `codex mcp login galon`.
- Cursor: Cursor reads `AGENTS.md`. To use Cursor rules instead, run `python3 scripts/export.py cursor` in your project:
  it writes one `.cursor/rules/galon-*.mdc` per skill, attached when its description matches the task.

### Gemini CLI

```bash
gemini extensions install https://github.com/Galon-AI/galon-skills
```

The extension (`gemini-extension.json`) loads `AGENTS.md` as context and adds the Galon MCP server. Without it:
`gemini mcp add --transport http galon https://api.galon.ai/v1/mcp` and import the skills you need from your
`GEMINI.md` (for example `@./galon-skills/skills/galon-deploy/SKILL.md`).

### Any other agent

Each `skills/<name>/SKILL.md` is plain Markdown with a short YAML header (`name`, `description`). Give the agent the
file that matches the task; scripts under `scripts/` need Python 3.9 or later, standard library only.

## What the skills never let an agent do

- approve its own request, click a Galon approval page, or answer a confirmation dialog for the person;
- ask for a password, a card, a payment detail, a provider client secret or a domain transfer code;
- put an API key or a secret in code, a prompt, a log or a repository;
- promise that a private preview is public.

## Validate

```bash
python3 scripts/validate_skills.py      # frontmatter, sections, references, no prices, no keys, English only
python3 -m unittest discover -s tests   # bundled scripts against a local mock of the Galon API
```

## Sources

The skills follow the public product: the OpenAPI contract [api.galon.ai/v1/openapi.json](https://api.galon.ai/v1/openapi.json),
the documentation [cloud.galon.ai/cloud/docs](https://cloud.galon.ai/cloud/docs), the guide for language models
[cloud.galon.ai/llms-full.txt](https://cloud.galon.ai/llms-full.txt) and the MCP tool list served at
`https://api.galon.ai/v1/mcp/full`. When they disagree with a skill, they win: please open an issue.

Prices are never written here: agents read them live with `get_pricing`.

Licence: [MIT](LICENSE), GALON AI LTD. Contact: contact@galon.ai.
