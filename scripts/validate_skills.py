#!/usr/bin/env python3
"""Validate every skill of this repository (standard library only).

    python3 scripts/validate_skills.py [repo_root]

Checks, for each skills/<name>/SKILL.md:
- YAML frontmatter between the first two '---' lines, with `name` and `description`;
- `name` equals the folder name, 1 to 64 characters, lowercase letters, digits and single hyphens,
  without the reserved words "anthropic" or "claude";
- `description` 1 to 1024 characters, no '<' or '>', and it says when to use the skill ("Use when");
- only known frontmatter keys;
- a body under 500 lines with sections on approvals, limits and errors;
- every relative file the body names under scripts/ or references/ exists.

Repository-wide: plugin manifests are valid JSON and list the skills; no price in any published text file
(no "$<digit>", no "<number> USD"); no API key; English only (no accented Latin letters).
Exit code 0 when everything passes, 1 otherwise.
"""
import json
import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_KEYS = {"name", "description", "license", "allowed-tools", "metadata", "version", "compatibility"}
REQUIRED_SECTIONS = {"approval": re.compile(r"^#+ .*approval", re.I | re.M),
                     "limits": re.compile(r"^#+ .*limit", re.I | re.M),
                     "errors": re.compile(r"^#+ .*error", re.I | re.M)}
PRICE_RE = re.compile(r"(\$\s?\d)|(\b\d[\d.,]*\s?(USD|US dollars)\b)|(\bUSD\s?\d)|(€\s?\d)|(\d\s?€)")
KEY_RE = re.compile(r"gln_(test|live)_[A-Za-z0-9]{12,}")
ACCENT_RE = re.compile(r"[À-ÿŒœ]")
TEXT_EXT = {".md", ".json", ".py", ".js", ".mjs", ".yml", ".yaml", ".txt", ".html", ".css", ".toml"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "dist", ".venv"}


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        return None, "the file must start with a '---' line"
    end = text.find("\n---\n", 4)
    if end < 0:
        return None, "the frontmatter has no closing '---' line"
    meta, key = {}, None
    for raw in text[4:end].split("\n"):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw)
        if m:
            key, value = m.group(1), m.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            meta[key] = value
        elif key and raw.startswith((" ", "\t")):
            meta[key] = (meta[key] + " " + raw.strip()).strip()
        else:
            return None, "cannot read frontmatter line: %r" % raw
    return (meta, text[end + 5:]), None


def check_skill(folder, errors):
    name = os.path.basename(folder)
    path = os.path.join(folder, "SKILL.md")
    where = os.path.relpath(path)
    if not os.path.isfile(path):
        errors.append("%s: missing SKILL.md" % name)
        return None
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    parsed, err = parse_frontmatter(text)
    if err:
        errors.append("%s: %s" % (where, err))
        return None
    meta, body = parsed
    for k in meta:
        if k not in ALLOWED_KEYS:
            errors.append("%s: unknown frontmatter key %r" % (where, k))
    n = meta.get("name", "")
    if not n:
        errors.append("%s: name is required" % where)
    elif n != name:
        errors.append("%s: name %r differs from the folder %r" % (where, n, name))
    elif len(n) > 64 or not NAME_RE.match(n):
        errors.append("%s: name must be 1-64 lowercase letters, digits and hyphens" % where)
    elif "anthropic" in n or "claude" in n:
        errors.append("%s: name uses a reserved word" % where)
    d = meta.get("description", "")
    if not d:
        errors.append("%s: description is required" % where)
    elif len(d) > 1024:
        errors.append("%s: description has %d characters (max 1024)" % (where, len(d)))
    elif "<" in d or ">" in d:
        errors.append("%s: description must not contain '<' or '>'" % where)
    elif "use when" not in d.lower():
        errors.append("%s: description must say when to use the skill ('Use when ...')" % where)
    lines = body.count("\n") + 1
    if not body.strip():
        errors.append("%s: empty body" % where)
    if lines > 500:
        errors.append("%s: body has %d lines (keep it under 500, move details to references/)" % (where, lines))
    for section, rx in REQUIRED_SECTIONS.items():
        if not rx.search(body):
            errors.append("%s: no section about %s" % (where, section))
    for ref in sorted(set(re.findall(r"\b((?:scripts|references)/[A-Za-z0-9_.\-/]+\.(?:py|md|sh|js|json))", body))):
        if not os.path.isfile(os.path.join(folder, ref)):
            errors.append("%s: names %s, which does not exist" % (where, ref))
    return {"name": n, "description_chars": len(d), "body_lines": lines}


def scan_texts(root, errors):
    for base, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if os.path.splitext(f)[1] not in TEXT_EXT or f == "validate_skills.py":
                continue
            p = os.path.join(base, f)
            rel = os.path.relpath(p, root)
            with open(p, encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh, 1):
                    if PRICE_RE.search(line):
                        errors.append("%s:%d: looks like a price (no prices in this repository)" % (rel, i))
                    if KEY_RE.search(line):
                        errors.append("%s:%d: looks like an API key" % (rel, i))
                    if ACCENT_RE.search(line):
                        errors.append("%s:%d: accented letter (this repository is English only)" % (rel, i))


def check_manifests(root, names, errors):
    plugin = os.path.join(root, ".claude-plugin", "plugin.json")
    market = os.path.join(root, ".claude-plugin", "marketplace.json")
    for p in (plugin, market):
        if not os.path.isfile(p):
            errors.append("missing %s" % os.path.relpath(p, root))
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
        except ValueError as err:
            errors.append("%s: invalid JSON (%s)" % (os.path.relpath(p, root), err))
            continue
        if p == plugin:
            for k in ("name", "description", "version"):
                if not data.get(k):
                    errors.append("plugin.json: %s is required" % k)
        else:
            if not data.get("name") or not data.get("plugins"):
                errors.append("marketplace.json: name and plugins are required")
    agents = os.path.join(root, "AGENTS.md")
    if os.path.isfile(agents):
        with open(agents, encoding="utf-8") as fh:
            text = fh.read()
        for n in names:
            if "skills/%s/SKILL.md" % n not in text:
                errors.append("AGENTS.md does not list skills/%s/SKILL.md" % n)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = os.path.abspath(argv[0] if argv else os.path.join(os.path.dirname(__file__), ".."))
    skills_dir = os.path.join(root, "skills")
    errors, report = [], []
    folders = sorted(os.path.join(skills_dir, x) for x in os.listdir(skills_dir)
                     if os.path.isdir(os.path.join(skills_dir, x)))
    if not folders:
        errors.append("no skill under skills/")
    for folder in folders:
        r = check_skill(folder, errors)
        if r:
            report.append(r)
    check_manifests(root, [r["name"] for r in report], errors)
    scan_texts(root, errors)
    for r in report:
        print("skill %-16s description %4d chars, body %3d lines" % (r["name"], r["description_chars"], r["body_lines"]))
    if errors:
        print("\n%d problem(s):" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1
    print("\nOK: %d skills valid" % len(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
