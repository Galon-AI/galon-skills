#!/usr/bin/env python3
"""Pack a site or app folder into the arguments of the Galon MCP tool `deploy_archive`.

Usage:
    python3 pack_site.py <folder> [--mode auto|files|archive] [--out args.json] [--idempotency-key KEY]

It checks the limits before anything is sent:
- static site: index.html at the root; server app: requirements.txt, pyproject.toml, Pipfile, setup.py,
  Procfile or Dockerfile at the root;
- at most 512 files, 2 MiB per file, 10 MiB in total;
- MCP `files`: text files only, each at most 524,288 characters;
- MCP `archive_base64`: at most 524,288 characters (a ZIP of about 384 KiB);
- no symbolic link, no `..`, no `.git`.

The output is JSON: {"idempotency_key": ..., "files": {...}} or {"idempotency_key": ..., "archive_base64": ...}.
The default idempotency key is derived from the content, so packing the same folder twice gives the same key
(a retry of the same deploy), and any change gives a new one. Standard library only. Exit code 2 on a limit.
"""
import argparse
import base64
import hashlib
import io
import json
import os
import sys
import zipfile

MAX_FILES = 512
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 10 * 1024 * 1024
MCP_MAX_CHARS = 524288
SERVER_MARKERS = ("requirements.txt", "pyproject.toml", "Pipfile", "setup.py", "Procfile", "Dockerfile")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", ".galon"}


class PackError(Exception):
    pass


def collect(root):
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise PackError("not a folder: %s" % root)
    found = []
    for base, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for d in dirs:
            if os.path.islink(os.path.join(base, d)):
                raise PackError("symbolic link refused: %s" % os.path.relpath(os.path.join(base, d), root))
        for name in sorted(names):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                raise PackError("symbolic link refused: %s" % rel)
            if name == ".env" or name.startswith(".env."):
                raise PackError("refusing to pack %s: environment files hold secrets; set variables in Galon instead" % rel)
            if ".." in rel.split("/"):
                raise PackError("path with .. refused: %s" % rel)
            with open(full, "rb") as fh:
                found.append((rel, fh.read()))
    return found


def kind_of(files):
    names = {rel for rel, _ in files}
    if "index.html" in names:
        return "static"
    if any(m in names for m in SERVER_MARKERS):
        return "server"
    raise PackError("no index.html (static site) and no %s (server app) at the root" % ", ".join(SERVER_MARKERS))


def check_limits(files):
    if not files:
        raise PackError("the folder is empty")
    if len(files) > MAX_FILES:
        raise PackError("%d files: the limit is %d" % (len(files), MAX_FILES))
    total = 0
    for rel, data in files:
        if len(data) > MAX_FILE_BYTES:
            raise PackError("%s is %d bytes: the limit per file is %d (put big media in Galon Storage)" % (rel, len(data), MAX_FILE_BYTES))
        total += len(data)
    if total > MAX_TOTAL_BYTES:
        raise PackError("%d bytes in total: the limit is %d" % (total, MAX_TOTAL_BYTES))
    return total


def as_text(data):
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def as_files(files):
    out = {}
    for rel, data in files:
        text = as_text(data)
        if text is None:
            return None, "%s is not UTF-8 text" % rel
        if len(text) > MCP_MAX_CHARS:
            return None, "%s has %d characters: the MCP limit per file is %d" % (rel, len(text), MCP_MAX_CHARS)
        out[rel] = text
    return out, None


def as_archive(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, data in files:
            info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    if len(encoded) > MCP_MAX_CHARS:
        return None, ("the base64 archive has %d characters: the MCP limit is %d. Use `galon deploy <folder>` or "
                      "POST /v1/deploy/archives with the raw ZIP (25 MiB), or move big media to Galon Storage"
                      % (len(encoded), MCP_MAX_CHARS))
    return encoded, None


def content_key(files):
    h = hashlib.sha256()
    for rel, data in files:
        h.update(rel.encode() + b"\0" + hashlib.sha256(data).digest())
    return "site-" + h.hexdigest()[:40]


def pack(folder, mode="auto", idempotency_key=None):
    files = collect(folder)
    kind = kind_of(files)
    total = check_limits(files)
    key = idempotency_key or content_key(files)
    if not (16 <= len(key) <= 128):
        raise PackError("idempotency_key must have 16 to 128 characters")
    result = {"idempotency_key": key}
    why = None
    if mode in ("auto", "files") and kind == "static":
        mapped, why = as_files(files)
        if mapped is not None:
            result["files"] = mapped
            return result, {"kind": kind, "files": len(files), "bytes": total, "form": "files"}
        if mode == "files":
            raise PackError(why)
    if mode == "files" and kind == "server":
        raise PackError("a server app is sent as an archive: use --mode archive or auto")
    encoded, err = as_archive(files)
    if encoded is None:
        raise PackError(err)
    result["archive_base64"] = encoded
    return result, {"kind": kind, "files": len(files), "bytes": total, "form": "archive_base64",
                    "reason": why or ("server app" if kind == "server" else "archive requested")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--mode", choices=("auto", "files", "archive"), default="auto")
    ap.add_argument("--out", help="write the arguments here (default: stdout)")
    ap.add_argument("--idempotency-key")
    args = ap.parse_args(argv)
    try:
        result, summary = pack(args.folder, args.mode, args.idempotency_key)
    except PackError as err:
        print("pack_site: %s" % err, file=sys.stderr)
        return 2
    text = json.dumps(result, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text + "\n")
    print("pack_site: %s" % json.dumps(summary), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
