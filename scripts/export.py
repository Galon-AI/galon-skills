#!/usr/bin/env python3
"""Package the skills for agents that do not read skills/ directly (standard library only).

    python3 scripts/export.py zips   [--out dist]          one ZIP per skill, for Claude.ai / Claude Desktop upload
    python3 scripts/export.py cursor [--out .cursor/rules]  one Cursor rule (.mdc) per skill

A ZIP holds the skill folder itself (galon-deploy/SKILL.md, galon-deploy/scripts/...), the layout Claude expects.
A Cursor rule carries the skill description as its `description`, so Cursor attaches it when relevant.
"""
import argparse
import os
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SKILLS = os.path.join(ROOT, "skills")


def skills():
    for name in sorted(os.listdir(SKILLS)):
        folder = os.path.join(SKILLS, name)
        if os.path.isfile(os.path.join(folder, "SKILL.md")):
            yield name, folder


def split(text):
    end = text.find("\n---\n", 4)
    head, body = text[4:end], text[end + 5:]
    desc = ""
    for line in head.split("\n"):
        if line.startswith("description:"):
            desc = line.split(":", 1)[1].strip()
    return desc, body


def zips(out):
    os.makedirs(out, exist_ok=True)
    for name, folder in skills():
        target = os.path.join(out, name + ".zip")
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for base, dirs, files in os.walk(folder):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for f in sorted(files):
                    full = os.path.join(base, f)
                    zf.write(full, os.path.join(name, os.path.relpath(full, folder)))
        print(target)


def cursor(out):
    os.makedirs(out, exist_ok=True)
    for name, folder in skills():
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8") as fh:
            desc, body = split(fh.read())
        desc = desc.replace('"', "'")
        target = os.path.join(out, name + ".mdc")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write('---\ndescription: "%s"\nalwaysApply: false\n---\n' % desc)
            fh.write(body)
        print(target)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Package the Galon skills.")
    ap.add_argument("what", choices=("zips", "cursor"))
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    if args.what == "zips":
        zips(args.out or os.path.join(ROOT, "dist"))
    else:
        cursor(args.out or os.path.join(os.getcwd(), ".cursor", "rules"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
