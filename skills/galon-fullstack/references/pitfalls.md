# Pitfalls found while building real apps on Galon

Each item was observed on the live platform while building and testing real apps (a quiz, a file drive) through the
public MCP server, the way a customer's agent does. Check the current docs: some may be fixed when you read this.

## Deploy

- A preview is private. The address alone answers 401; a program sends `Authorization: Bearer <preview_access_token>`;
  a person opens it from the console (Visit) or with a share link made there.
- A preview's deploy body may show `mode: simulation` and a `.example` domain: placeholders, the `prv-` address is real.
- The scan can say `verdict: PASS` while `counts.secrets` is above zero. Read the counts, not only the verdict.
- In a preview Galon replaces your CSP: the page may connect only to itself and `https://*.fn.galon.page`.
- MCP `deploy_archive` takes at most 524,288 characters per text file or for the whole base64 archive. Bigger builds go
  through the CLI (`galon deploy ./dist`) or the REST raw archive (25 MiB).
- Server-language deploys need a verified account email (`deploy_email_unverified`).

## Functions

- Request bodies above about 10 MiB are refused; between about 4.5 and 9 MiB a 502 can come back before your code runs.
- Responses are buffered and cut at about 20 s (502 with no body).
- `request.url` is internal (`http://127.0.0.1:...`): build public links from a variable or the `Host` header.
- Variables are read at deploy time: set them before the approved deploy, or deploy again.
- Two deploys of the same function requested together can conflict; one fails with `functions_revision_conflict`
  while the approval shows `completed`. Read `get_function_job` every time.
- A function that calls Galon services needs an API key stored as a secret by a person; there is no service binding.

## Database

- One free Starter database per environment of the account.
- The approval of `backend.create` does not return the database id: call `list_databases`.
- `apply_migrations` may not reload the data API schema cache: a newly created SQL function stays invisible to RPC.
  End such migrations with `notify pgrst, 'reload schema';`.
- The data API can answer 429 under light load from a function, with no `Retry-After`. Retry once, then 503.
- A database created by an OAuth app starts with sign-ups closed and no passwords.

## Storage

- Bytes never pass through MCP or a function; PUT them to the capability.
- A capability lives at most 5 minutes; renew it with `start_upload` and the same idempotency key, then resume.
- The SHA-256 of the whole file is required before the first byte.
- Browsers cannot PUT to Storage today (CORS preflight refused, preview CSP).
- Storage `create_object_link` approved under OAuth does not return the URL to the agent.
- Deletion is purged asynchronously; usage can keep counting it for hours.
- `list_objects` has no prefix filter.

## Approvals

- Approvals expire; some acts last 24 h, some less. Read `expires_at` and tell the person.
- Requests made close together can be grouped into one plan; order them as they must run.
- Free actions may still show no price on the approval page or in the agent's answer (`price: null` with
  `price_reason`). Tell the person yourself that it is free when `price_reason` says so.
