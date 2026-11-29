"""Tests of the bundled scripts against a local mock of the Galon Storage API (no network, no key).

    python3 -m unittest discover -s tests
"""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UPLOAD = os.path.join(ROOT, "skills", "galon-storage", "scripts", "galon_upload.py")
PACK = os.path.join(ROOT, "skills", "galon-deploy", "scripts", "pack_site.py")
VALIDATE = os.path.join(ROOT, "scripts", "validate_skills.py")
SINGLE, PART = 1024, 300


class Mock:
    def __init__(self):
        self.uploads = {}        # idem -> upload
        self.tokens = {}         # token -> [idem, uses_left]
        self.part_puts = {}      # (upload id, n) -> count
        self.expire_after = None
        self.counter = 0


STATE = Mock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def token(self):
        parts = self.path.split("/")
        tok = parts[2]
        entry = STATE.tokens.get(tok)
        if not entry or entry[1] == 0:
            return None, None
        return tok, STATE.uploads[entry[0]]

    def use(self, tok):
        e = STATE.tokens[tok]
        if e[1] is not None:
            e[1] -= 1

    def do_GET(self):
        if self.path == "/v1/storage/limits":
            return self.reply(200, {"single_upload_bytes": SINGLE, "part_size_bytes": PART, "parts_max": 10000,
                                    "object_max_bytes": 10 ** 9})
        if self.path.startswith("/t/") and self.path.endswith("/parts"):
            tok, up = self.token()
            if not up:
                return self.reply(403, {"detail": {"code": "storage_forbidden"}})
            return self.reply(200, self.shape(up))
        self.reply(404, {"detail": {"code": "not_found"}})

    def shape(self, up):
        n = -(-up["size"] // PART)
        return {"schema": "galon.object.multipart.v1", "size_bytes": up["size"], "part_size_bytes": PART,
                "parts_count": n, "uploaded_parts": sorted(up["parts"])}

    def do_POST(self):
        data = self.body()
        if self.path.startswith("/v1/storage/buckets/") and self.path.endswith("/uploads"):
            assert self.headers["Authorization"] == "Bearer test-key"
            idem = self.headers["Idempotency-Key"]
            req = json.loads(data)
            up = STATE.uploads.get(idem)
            if not up:
                STATE.counter += 1
                up = {"id": "upl_%032d" % STATE.counter, "size": req["size_bytes"], "checksum": req["checksum"],
                      "key": req["key"], "parts": {}, "bytes": None, "opened": False, "committed": False}
                STATE.uploads[idem] = up
            STATE.counter += 1
            tok = "tok%d" % STATE.counter
            STATE.tokens[tok] = [idem, STATE.expire_after]
            STATE.expire_after = None
            cap = {"schema": "galon.object.upload-capability.v1", "id": "cap_x", "method": "PUT",
                   "url": "http://127.0.0.1:%d/t/%s" % (self.server.server_port, tok),
                   "headers": {"content-length": str(up["size"]), "if-none-match": "*",
                               "x-galon-checksum-sha256": up["checksum"].split(":", 1)[1]},
                   "expires_at": "2026-01-01T00:05:00Z"}
            return self.reply(201, {"schema": "galon.object.upload.v1.receipt", "upload": {"id": up["id"]},
                                    "capability": cap, "commit": None, "replayed": False})
        if self.path.startswith("/t/") and self.path.endswith("/multipart"):
            tok, up = self.token()
            if not up:
                return self.reply(403, {"detail": {"code": "storage_forbidden"}})
            status = 200 if up["opened"] else 201
            up["opened"] = True
            return self.reply(status, self.shape(up))
        if self.path.startswith("/t/") and self.path.endswith("/complete"):
            tok, up = self.token()
            if not up:
                return self.reply(403, {"detail": {"code": "storage_forbidden"}})
            n = -(-up["size"] // PART)
            if sorted(up["parts"]) != list(range(1, n + 1)):
                return self.reply(409, {"detail": {"code": "storage_multipart_incomplete"}})
            up["bytes"] = b"".join(up["parts"][i] for i in range(1, n + 1))
            return self.reply(200, {"status": "stored"})
        if self.path.startswith("/v1/storage/uploads/") and self.path.endswith("/commit"):
            up = next(u for u in STATE.uploads.values() if u["id"] == self.path.split("/")[4])
            if up["bytes"] is None or "sha256:" + hashlib.sha256(up["bytes"]).hexdigest() != up["checksum"]:
                return self.reply(422, {"detail": {"code": "storage_checksum_mismatch"}})
            up["committed"] = True
            return self.reply(200, {"object": {"id": "obj_1", "key": up["key"], "size_bytes": up["size"]}})
        self.reply(404, {"detail": {"code": "not_found"}})

    def do_PUT(self):
        data = self.body()
        tok, up = self.token()
        if not up:
            return self.reply(403, {"detail": {"code": "storage_forbidden"}})
        if "/parts/" in self.path:
            n = int(self.path.rsplit("/", 1)[1])
            if self.headers["X-Galon-Checksum-Sha256"] != hashlib.sha256(data).hexdigest():
                return self.reply(422, {"detail": {"code": "storage_checksum_mismatch"}})
            up["parts"][n] = data
            STATE.part_puts[(up["id"], n)] = STATE.part_puts.get((up["id"], n), 0) + 1
            self.use(tok)
            return self.reply(200, {"part": n})
        if len(data) != up["size"] or self.headers.get("If-None-Match") != "*":
            return self.reply(412, {"detail": {"code": "storage_precondition_failed"}})
        up["bytes"] = data
        return self.reply(200, {"status": "stored"})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = dict(os.environ, GALON_API_KEY="test-key",
                       GALON_API_BASE="http://127.0.0.1:%d/v1" % cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def run_script(self, *args, env=None):
        return subprocess.run([sys.executable, "-I", *args], capture_output=True, text=True, env=env or self.env, timeout=60)

    def make_file(self, size):
        fd, path = tempfile.mkstemp()
        with os.fdopen(fd, "wb") as fh:
            fh.write(os.urandom(size))
        self.addCleanup(os.remove, path)
        return path


class UploadTests(Base):
    def test_checksum(self):
        p = self.make_file(100)
        r = self.run_script(UPLOAD, "checksum", p)
        out = json.loads(r.stdout)
        with open(p, "rb") as fh:
            self.assertEqual(out["checksum"], "sha256:" + hashlib.sha256(fh.read()).hexdigest())
        self.assertEqual(out["size_bytes"], 100)

    def test_single_put_and_commit(self):
        p = self.make_file(SINGLE)
        r = self.run_script(UPLOAD, "upload", "--bucket", "bkt_" + "0" * 32, p, "--key", "a/small.bin")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["object_id"], "obj_1")
        self.assertIn("single PUT done", r.stderr)
        self.assertNotIn("/t/tok", r.stderr + r.stdout, "the capability URL must never be printed")

    def test_multipart_resume_after_expiry(self):
        p = self.make_file(5 * PART + 17)  # 6 parts
        STATE.expire_after = 2              # the first capability dies after two parts
        r = self.run_script(UPLOAD, "upload", "--bucket", "bkt_" + "1" * 32, p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("capability expired: renewing", r.stderr)
        up = [u for u in STATE.uploads.values() if u["size"] == 5 * PART + 17][0]
        self.assertTrue(up["committed"])
        counts = [STATE.part_puts[(up["id"], n)] for n in range(1, 7)]
        self.assertEqual(counts, [1] * 6, "no part is sent twice after the resume")
        self.assertNotIn("/t/tok", r.stderr + r.stdout)

    def test_mcp_send_mode_exit_4_then_resume(self):
        p = self.make_file(4 * PART)
        size = os.path.getsize(p)
        with open(p, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        import urllib.request
        def start(expire):
            STATE.expire_after = expire
            req = urllib.request.Request(self.env["GALON_API_BASE"] + "/storage/buckets/bkt_2/uploads", method="POST",
                                         data=json.dumps({"key": "k", "size_bytes": size, "checksum": "sha256:" + sha}).encode(),
                                         headers={"Authorization": "Bearer test-key", "Idempotency-Key": "mcp-send-0001",
                                                  "Content-Type": "application/json"})
            with urllib.request.urlopen(req) as res:
                return json.load(res)
        cap_file = os.path.join(tempfile.mkdtemp(), "receipt.json")
        with open(cap_file, "w") as fh:
            json.dump(start(1), fh)
        r = self.run_script(UPLOAD, "send", "--capability", cap_file, "--single-limit", str(SINGLE), p)
        self.assertEqual(r.returncode, 4, r.stderr)
        with open(cap_file, "w") as fh:
            json.dump(start(None), fh)
        r = self.run_script(UPLOAD, "send", "--capability", cap_file, "--single-limit", str(SINGLE), p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("multipart complete", r.stderr)

    def test_no_key(self):
        p = self.make_file(10)
        env = dict(self.env)
        env.pop("GALON_API_KEY")
        r = self.run_script(UPLOAD, "upload", "--bucket", "bkt_x", p, env=env)
        self.assertEqual(r.returncode, 2)


class PackTests(Base):
    def site(self, files):
        d = tempfile.mkdtemp()
        for rel, data in files.items():
            path = os.path.join(d, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
        return d

    def test_text_site_as_files(self):
        d = self.site({"index.html": b"<h1>hi</h1>", "assets/app.js": b"console.log(1)"})
        r = self.run_script(PACK, d)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(set(out["files"]), {"index.html", "assets/app.js"})
        self.assertRegex(out["idempotency_key"], r"^[A-Za-z0-9][A-Za-z0-9._:-]{15,127}$")
        self.assertEqual(out["idempotency_key"], json.loads(self.run_script(PACK, d).stdout)["idempotency_key"])

    def test_binary_site_as_archive(self):
        d = self.site({"index.html": b"<img src=logo.png>", "logo.png": b"\x89PNG\x00\x01" * 10})
        out = json.loads(self.run_script(PACK, d).stdout)
        names = zipfile.ZipFile(io.BytesIO(base64.b64decode(out["archive_base64"]))).namelist()
        self.assertEqual(sorted(names), ["index.html", "logo.png"])

    def test_server_app_is_archive(self):
        d = self.site({"requirements.txt": b"fastapi\n", "main.py": b"print(1)\n", "Procfile": b"web: x\n"})
        out = json.loads(self.run_script(PACK, d).stdout)
        self.assertIn("archive_base64", out)

    def test_refusals(self):
        self.assertEqual(self.run_script(PACK, self.site({"a.txt": b"x"})).returncode, 2)
        self.assertEqual(self.run_script(PACK, self.site({"index.html": b"x", ".env": b"K=V"})).returncode, 2)
        big = self.site({"index.html": b"x", "big.bin": os.urandom(2 * 1024 * 1024 + 1)})
        self.assertIn("limit per file", self.run_script(PACK, big).stderr)
        mcp_big = self.site({"index.html": b"x", "a.bin": os.urandom(600 * 1024)})
        self.assertIn("MCP limit", self.run_script(PACK, mcp_big).stderr)


class ValidatorTest(unittest.TestCase):
    def test_repository_is_valid(self):
        r = subprocess.run([sys.executable, "-I", VALIDATE, ROOT], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
