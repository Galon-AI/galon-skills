# Galon approval model

Galon classifies every API action by risk: `read`, `write`, `spend`, `destructive`, `public`, `production`.
`galon_actions` shows, for the calling connection, each action's `risk` and `approval` (`required` or `none`).

| Connection | read, write | spend, destructive, public, production |
|---|---|---|
| App connected by OAuth (Claude, ChatGPT, Cursor, VS Code, Codex...) | run directly | refused with `approval_required`; the refusal carries a ready `request_approval`; a person approves on a Galon page |
| API key (`GALON_API_KEY`, servers and CI) | run directly | run directly, within the key's scopes and spending cap |

## The loop

1. Call the action. On `approval_required`, take the `request_approval` it carries.
2. `request_approval {action, input}` returns the pending request and its `console_url`.
3. Give the person the `console_url`. Say what it does and what it costs (`get_pricing`, `list_plans`, the summary).
4. Poll `get_approval {id}`: `pending`, `approved`, `denied`, `completed`, `failed` or `expired`.
5. On `completed`, verify the real result (job, resource, HTTP check). On `failed`, read `error_code` and report it.
   On `expired`, request again.

## `request_approval` actions

| Action | What the person approves | `input` |
|---|---|---|
| `backend.create` | a database | `{name, plan: starter or hosted}` |
| `backend.data_api` | the data API of a database | `{database_id, schema: public or api}` |
| `backend.delete`, `backend.restore` | delete (kept 7 days) or restore a database | `{database_id}` |
| `functions.deploy` | a function deploy | `{name, source_ref, source_sha256}` |
| `functions.delete` | removing a function revision | `{name, revision_sha256}` |
| `functions.address` | the readable address of a function | `{name, address}` |
| `deploy.promote` | a preview becomes production | `{journey_id}` |
| `deploy.plan` | a production plan | `{plan_id}` |
| `storage.bucket_public` | a public bucket | `{bucket_id}` |
| `api.call` | any other action marked approval required (`set_page_address`, `set_database_auth`, `create_object_link`, `delete_object`...) | copy it from the `galon_call` refusal |
| `domain.purchase`, `domain.renew`, `domain.transfer`, `domain.restore` | a domain operation, paid with a payment method | from a quote |
| `plan.checkout`, `wallet.topup` | a Galon plan or a balance top-up, paid by the person on a secure payment page | `{plan, period}` / `{amount}` |
| `compute.create`, `compute.start`, `compute.delete` | a virtual machine and its spend cap | from a quote |

## What the AI never does

- Approve a request, or open the approval page in a browser tool to click it.
- Call console routes (`/api/galon/v1/console/...`) with a person's session.
- Ask for or type a password, a card number, a payment detail, a provider client secret or a domain transfer code.
- Answer a confirmation dialog (MCP elicitation) on the person's behalf.
- Create an API key or widen its own permissions.
