#!/usr/bin/env python3
"""Upload a file to Galon Storage: one PUT, or multipart with resume for large files.

Three ways to use it (standard library only, Python 3.9+):

  1. Arguments for the MCP tool start_upload (no network):
       python3 galon_upload.py checksum ./video.mp4
     prints {"size_bytes": ..., "checksum": "sha256:<hex>"}.

  2. An agent connected by MCP: call start_upload, save its JSON answer (or only its "capability") to a file,
     then send the bytes, then call commit_upload yourself:
       python3 galon_upload.py send --capability receipt.json ./video.mp4
     Exit code 4 means the capability expired: call start_upload again with the SAME idempotency_key
     (same upload, fresh capability), save it, and run the same command: parts already received are skipped.

  3. A server or CI with GALON_API_KEY (scope storage:write and storage:read):
       python3 galon_upload.py upload --bucket bkt_... ./video.mp4 [--key media/video.mp4]
     It reserves, sends, renews the capability when it expires, resumes, and commits.

The capability URL is a bearer secret: this script never prints it. Exit codes: 0 done, 1 API error,
2 usage, 4 capability expired (mode 2 only).
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

API_BASE = os.environ.get("GALON_API_BASE", "https://api.galon.ai/v1").rstrip("/")
DEFAULT_SINGLE = 256 * 1024 * 1024
CHUNK = 4 * 1024 * 1024
RETRIES = 4


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        super().__init__("%s %s %s" % (status, code, message))
        self.status, self.code = status, code


class CapabilityExpired(Exception):
    pass


def log(msg):
    print("galon_upload: " + msg, file=sys.stderr, flush=True)


def sha256_file(path, start=0, length=None):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        fh.seek(start)
        left = length
        while True:
            n = CHUNK if left is None else min(CHUNK, left)
            if n == 0:
                break
            block = fh.read(n)
            if not block:
                break
            h.update(block)
            if left is not None:
                left -= len(block)
    return h.hexdigest()


class Slice:
    """A file-like view of [start, start+length) of a file, for streaming PUT bodies."""

    def __init__(self, path, start, length):
        self.fh = open(path, "rb")
        self.fh.seek(start)
        self.left = length

    def read(self, n=-1):
        if self.left <= 0:
            return b""
        n = self.left if n is None or n < 0 else min(n, self.left)
        data = self.fh.read(n)
        self.left -= len(data)
        return data

    def close(self):
        self.fh.close()


def http(method, url, headers=None, body=None, timeout=600):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
            return res.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = {}
        detail = data.get("detail") if isinstance(data.get("detail"), dict) else (data.get("error") or {})
        return err.code, {"_error": True, "code": detail.get("code") or "http_%d" % err.code,
                          "message": detail.get("message", ""), "next_action": detail.get("next_action")}


def api(method, path, key, body=None, idem=None):
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if idem:
        headers["Idempotency-Key"] = idem
    for attempt in range(RETRIES):
        status, out = http(method, API_BASE + path, headers, data, timeout=120)
        if status in (429, 502, 503, 504) and attempt + 1 < RETRIES:
            time.sleep(2 ** attempt)
            continue
        if out.get("_error"):
            hint = (out.get("next_action") or {}).get("hint", "")
            raise ApiError(status, out["code"], (out.get("message") or "") + (" | " + hint if hint else ""))
        return out
    raise ApiError(status, "retries_exhausted")


def capability_of(doc):
    cap = doc.get("capability") if "capability" in doc else doc
    if not cap or not cap.get("url"):
        if doc.get("commit"):
            return None
        raise ApiError(0, "no_capability", "the receipt has no capability")
    return cap


def cap_call(method, url, headers=None, body=None):
    for attempt in range(RETRIES):
        status, out = http(method, url, headers or {}, body)
        if status in (401, 403, 410) or (status == 404 and out.get("code") in ("storage_capability_expired", "not_found")):
            raise CapabilityExpired()
        if status in (429, 502, 503, 504) and attempt + 1 < RETRIES and body is None:
            time.sleep(2 ** attempt)
            continue
        if out.get("_error"):
            raise ApiError(status, out["code"], out.get("message", ""))
        return status, out
    raise ApiError(status, "retries_exhausted")


def put_range(url, path, start, length, checksum_hex, extra=None):
    headers = {"Content-Length": str(length), "X-Galon-Checksum-Sha256": checksum_hex}
    headers.update(extra or {})
    for attempt in range(RETRIES):
        body = Slice(path, start, length)
        try:
            status, out = http("PUT", url, headers, body)
        finally:
            body.close()
        if status in (401, 403, 410):
            raise CapabilityExpired()
        if status in (429, 500, 502, 503, 504) and attempt + 1 < RETRIES:
            time.sleep(2 ** attempt)
            continue
        if out.get("_error"):
            raise ApiError(status, out["code"], out.get("message", ""))
        return status
    raise ApiError(status, "retries_exhausted")


def send_single(cap, path, size):
    hdr = cap.get("headers") or {}
    checksum = hdr.get("x-galon-checksum-sha256") or sha256_file(path)
    extra = {"If-None-Match": hdr.get("if-none-match", "*")}
    status = put_range(cap["url"], path, 0, size, checksum, extra)
    log("single PUT done (%d bytes, HTTP %d)" % (size, status))


def send_multipart(cap, path, size):
    base = cap["url"].rstrip("/")
    _, opened = cap_call("POST", base + "/multipart")
    part_size = int(opened.get("part_size_bytes") or 0)
    count = int(opened.get("parts_count") or 0)
    if part_size <= 0 or count <= 0:
        raise ApiError(0, "multipart_shape", "unexpected multipart answer")
    _, parts = cap_call("GET", base + "/parts")
    done = set(int(n) for n in (parts.get("uploaded_parts") or opened.get("uploaded_parts") or []))
    log("multipart: %d parts of %d bytes, %d already received" % (count, part_size, len(done)))
    for n in range(1, count + 1):
        if n in done:
            continue
        start = (n - 1) * part_size
        length = min(part_size, size - start)
        put_range(base + "/parts/%d" % n, path, start, length, sha256_file(path, start, length))
        log("part %d/%d sent" % (n, count))
    _, result = cap_call("POST", base + "/complete")
    log("multipart complete: %s" % result.get("status", "ok"))


def send(cap, path, single_limit):
    size = os.path.getsize(path)
    if size <= single_limit:
        send_single(cap, path, size)
    else:
        send_multipart(cap, path, size)


def cmd_checksum(args):
    print(json.dumps({"size_bytes": os.path.getsize(args.file), "checksum": "sha256:" + sha256_file(args.file)}))
    return 0


def cmd_send(args):
    with open(args.capability, encoding="utf-8") as fh:
        doc = json.load(fh)
    cap = capability_of(doc)
    if cap is None:
        log("already committed: nothing to send")
        return 0
    try:
        send(cap, args.file, args.single_limit)
    except CapabilityExpired:
        log("capability expired: call start_upload again with the same idempotency_key, save it, run this again")
        return 4
    log("bytes sent: now call commit_upload with the upload id (upl_...)")
    return 0


def cmd_upload(args):
    key = os.environ.get("GALON_API_KEY")
    if not key:
        log("GALON_API_KEY is not set (a key with storage:write and storage:read)")
        return 2
    path = args.file
    size = os.path.getsize(path)
    digest = sha256_file(path)
    object_key = args.key or os.path.basename(path)
    idem = args.idempotency_key or ("upl-" + hashlib.sha256(("%s|%s|%s" % (args.bucket, object_key, digest)).encode()).hexdigest()[:40])
    try:
        limits = api("GET", "/storage/limits", key)
        single = int(limits.get("single_upload_bytes") or DEFAULT_SINGLE)
        if limits.get("object_max_bytes") and size > int(limits["object_max_bytes"]):
            log("file is larger than object_max_bytes (%s)" % limits["object_max_bytes"])
            return 2
    except ApiError as err:
        log("could not read /storage/limits (%s): using %d bytes for one PUT" % (err.code, DEFAULT_SINGLE))
        single = DEFAULT_SINGLE
    body = {"key": object_key, "size_bytes": size, "checksum": "sha256:" + digest}
    for renewal in range(50):
        try:
            receipt = api("POST", "/storage/buckets/%s/uploads" % args.bucket, key, body, idem)
            upload_id = receipt["upload"]["id"]
            if receipt.get("commit"):
                log("already committed")
                print(json.dumps({"upload_id": upload_id, "object": receipt["commit"].get("object")}))
                return 0
            send(capability_of(receipt), path, single)
            break
        except CapabilityExpired:
            log("capability expired: renewing (same upload, same idempotency key)")
            continue
        except ApiError as err:
            log("error %s" % err)
            return 1
    else:
        log("too many renewals")
        return 1
    try:
        commit = api("POST", "/storage/uploads/%s/commit" % upload_id, key, None, idem + "-commit")
    except ApiError as err:
        log("commit failed: %s" % err)
        return 1
    obj = commit.get("object") or {}
    print(json.dumps({"upload_id": upload_id, "object_id": obj.get("id"), "key": obj.get("key"),
                      "size_bytes": obj.get("size_bytes")}))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Upload a file to Galon Storage (single PUT or multipart with resume).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("checksum", help="size and sha256 for start_upload")
    c.add_argument("file")
    s = sub.add_parser("send", help="send the bytes with a capability saved from start_upload (MCP)")
    s.add_argument("--capability", required=True, help="JSON file: the start_upload answer or its capability")
    s.add_argument("--single-limit", type=int, default=DEFAULT_SINGLE, help="largest single PUT (get_storage_limits single_upload_bytes)")
    s.add_argument("file")
    u = sub.add_parser("upload", help="reserve, send and commit with GALON_API_KEY")
    u.add_argument("--bucket", required=True)
    u.add_argument("--key", help="path in the bucket (default: the file name)")
    u.add_argument("--idempotency-key")
    u.add_argument("file")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.file):
        log("no such file: %s" % args.file)
        return 2
    return {"checksum": cmd_checksum, "send": cmd_send, "upload": cmd_upload}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
