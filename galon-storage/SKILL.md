---
name: galon-storage
description: Store files in Galon Cloud Storage - buckets, direct uploads, large files with multipart upload and resume (files of several GiB), signed links, public buckets, versions and usage. Use when an app or the user needs to upload, list, share, restore or delete files on Galon, or when a big upload through a Galon Function fails (413, 502) and the bytes must go straight to Storage. Covers the Galon MCP tools, the galon CLI, the REST API, the bundled upload script and the approval a person gives before a file becomes public or is deleted.
license: MIT
---

# Files on Galon Storage

Files live in **buckets** (stored in Paris, EU). The bytes never travel through the JSON API or MCP: you reserve an
upload, PUT the bytes to a short-lived **capability** address, then commit.

## Upload one file (up to 256 MiB in one PUT)

MCP:
1. `list_buckets` (reuse one) or `create_bucket {idempotency_key, name, placement: "eu"}`.
2. Compute size and SHA-256: `python3 scripts/galon_upload.py checksum <file>` prints
   `{"size_bytes": ..., "checksum": "sha256:<hex>"}`.
3. `start_upload {id: "bkt_...", idempotency_key, key: "path/in/bucket.png", size_bytes, checksum}`. It returns the
   upload (`upl_...`) and a `capability` `{url, headers, expires_at}`, valid 60 to 300 seconds.
4. PUT the exact bytes to `capability.url` with exactly `capability.headers` (`Content-Length`,
   `If-None-Match: *`, `X-Galon-Checksum-Sha256: <hex>`). With a shell: save the start_upload answer to a file and run
   `python3 scripts/galon_upload.py send --capability receipt.json <file>`.
5. `commit_upload {id: "upl_..."}`: Galon checks size and SHA-256 and returns the file (`obj_...`).

An agent without a shell or HTTP client (a chat app) cannot PUT bytes: ask the person to use the console or the CLI.

CLI: `galon storage buckets`, `galon storage create-bucket <name> --placement eu`,
`galon storage put bkt_... ./logo.png --key img/logo.png` (one PUT), `galon storage objects bkt_...`,
`galon storage info obj_...`, `galon storage usage`, `galon storage rm obj_... --yes`.

REST (key with `storage:write`/`storage:read`): `POST /v1/storage/buckets/{bucket_id}/uploads`, PUT to the capability,
`POST /v1/storage/uploads/{upload_id}/commit`. `GET /v1/storage/limits` returns the limits applied to the project.

## Large files: multipart with resume

Above `single_upload_bytes` (256 MiB), send parts of `part_size_bytes` (64 MiB; the last one is smaller). A 5 GiB file
is 80 parts. The same capability address is used:

```text
POST {capability.url}/multipart            201 opened, 200 resumed
                                            -> {"schema":"galon.object.multipart.v1","size_bytes","part_size_bytes",
                                                "parts_count","uploaded_parts":[...]}
GET  {capability.url}/parts                 parts already received (resume)
PUT  {capability.url}/parts/{n}             headers Content-Length and X-Galon-Checksum-Sha256: <hex of the part>
POST {capability.url}/complete              -> {"status":"stored"}
then commit_upload {id: "upl_..."}
DELETE {capability.url}/multipart           abort, and give the reserved space back
```

**Resume**: a capability lives at most 5 minutes, even during a long multipart upload. When it expires, call
`start_upload` again with the **same** `idempotency_key` and the same body: it replays the same upload with a fresh
capability (no second reservation). Open multipart again (200), read `uploaded_parts`, send only the missing parts.

The bundled script does all of this:

```bash
# server or CI, with GALON_API_KEY: reserve, send, renew, resume, commit
python3 scripts/galon_upload.py upload --bucket bkt_... ./backup.tar --key backups/backup.tar
# MCP agent: you call start_upload / commit_upload, the script sends the bytes; exit code 4 = renew and rerun
python3 scripts/galon_upload.py send --capability receipt.json ./backup.tar
```

The SHA-256 of the **whole** file is needed before the first byte (so the file is read twice). The capability URL is a
bearer secret: never print it or put it in a log.

## Where the bytes must come from

- **Not through a Galon Function**: a Function request body is limited to about 10 MiB and answers are cut at about
  20 s. Let the Function reserve (`start_upload`) and confirm (`commit_upload`); the client sends the bytes straight
  to the capability.
- **Not from a browser today**: the transfer address refuses the CORS preflight for `PUT`, and a Galon preview's CSP
  does not allow the transfer origin. Upload from a server, the CLI, a script or an agent with a shell.
- The capability host may be `cloud.galon.ai/api/galon/v1/storage/transfers/...` rather than `api.galon.ai`: use the URL
  you are given, do not rebuild it.

## Share, publish, restore, delete

| Action | How | Approval under OAuth |
|---|---|---|
| Signed link (60 s to 7 days) | `galon_call create_object_link {object_id, body: {expires_in, disposition}}` (`params.body`) | **Yes** (public). The approved result does not return the URL to the agent today: from a server, use an API key |
| Make a bucket public | `set_bucket_access {id, public: true, confirm}` | **Yes** (`storage.bucket_public`) |
| Versions, restore | `galon_call list_object_versions`, `restore_object_version` | No |
| Delete a file / an empty bucket | `delete_object {id}` / `galon_call delete_bucket` | **Yes** (destructive) |

A deleted file is purged asynchronously: `get_storage_usage` may count it as pending deletion for a while.
An unfinished upload keeps its reservation until it expires or you abort the multipart session.

## Approval model (never skip)

- Read and write actions (list, upload, commit, restore) run directly. **Public and destructive** actions (signed link,
  public bucket, delete) wait for a person under OAuth: the refusal `approval_required` carries a ready
  `request_approval`. Send it, give the person its `console_url`, wait with `get_approval`, then re-read the resource.
- **You never approve**, never click the approval page with a browser tool, never ask for payment details.
- Approvals expire (`expires_at`): request again. Ask the person before deleting anything, even with an API key.

## Real limits (from `GET /v1/storage/limits`)

| Limit | Value |
|---|---|
| Buckets per project | 10 (no automatic cleanup: delete empty ones) |
| One PUT | 256 MiB |
| One object (multipart) | 50 GiB |
| Part size / parts per upload | 64 MiB / 10,000 |
| Object key | 1 KiB, no leading `/` |
| Capability lifetime | 60 to 300 s |
| Signed link | 1 min to 7 days |
| Previous versions kept | 30 days |
| Public reads | a daily public bandwidth limit per project |

`list_objects` has no prefix filter: keep your own index (a database table) for per-user folders.
Storage is billed per stored GB from the prepaid balance (`get_pricing`); an upload the balance does not cover is refused.

## Common errors

| Code | Fix |
|---|---|
| `storage_bucket_quota_exceeded` (429) | 10 buckets: delete an empty bucket (approval) instead of retrying |
| `storage_precondition_failed` (412) | Key already reserved, bucket not ready, or `Content-Length` differs from the reserved size |
| `object_too_large` (413) | Use multipart; above 50 GiB split the file |
| `storage_checksum_mismatch` (422 at commit) | The bytes differ from the announced SHA-256: recompute and upload again |
| `storage_multipart_incomplete` | Send the missing parts (`GET .../parts`), then complete |
| capability 401/403/410 | Expired: `start_upload` again with the same idempotency key, then resume |
| `storage_idempotency_conflict` (409) | Same key, different body: new intent, new key |
| `scope_missing` | Needs `storage:write` (upload) or `storage:read` (list, links): give the person the `console_url` |
| `422 Unknown parameter` in `galon_call` | Path ids go in `params` by name (`object_id`), the JSON body in `params.body` |

Sources: https://cloud.galon.ai/llms/storage.txt, https://cloud.galon.ai/llms-full.txt, OpenAPI at
https://api.galon.ai/v1/openapi.json. If they disagree with this skill, trust them and report it.
