#!/usr/bin/env python3
"""Preview, check or copy the three shared reader blocks into explicit v2.2 pages.

    sync_reader.py [--check | --write] page.html [en.html ...]
Exit 1 for drift in check mode, 2 for invalid inputs or I/O errors.
"""
import argparse
import difflib
import os
import re
from html.parser import HTMLParser
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "template.html"
TAGS = {"reader-theme": "script", "reader-style": "style", "reader-script": "script"}


class ReaderBlocks(HTMLParser):
    """Locate real tags, ignoring comments and strings in unrelated scripts."""

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.version = self.pending = None
        self.spans = {}
        self.feed(source)
        self.close()
        if self.version != "2.2":
            raise ValueError('expected <html data-reader="2.2">')
        missing = TAGS.keys() - self.spans.keys()
        if missing:
            raise ValueError("missing or unclosed blocks: " + ", ".join(sorted(missing)))

    def position(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.version = attrs.get("data-reader")
        key = attrs.get("id")
        if key not in TAGS:
            return
        if tag != TAGS[key] or key in self.spans or "src" in attrs:
            raise ValueError(f"invalid or duplicate block: {key}")
        self.pending = (key, self.position())

    def handle_endtag(self, tag):
        if self.pending:
            key, start = self.pending
            pos = self.position()
            if (tag != TAGS[key] or not self.source.startswith("</", pos)
                    or re.search(r"<(?:script|style)\b", self.source[start + 1:pos], re.I)):
                raise ValueError(f"invalid closing tag for {key}")
            self.spans[key] = (start, self.source.index(">", pos) + 1)
            self.pending = None


def read(path):
    if not path.is_file():
        raise ValueError("expected an existing file")
    source = path.read_bytes().decode("utf-8")  # preserve all untouched line endings
    return source, ReaderBlocks(source).spans


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="list stale pages and exit 1")
    mode.add_argument("--write", action="store_true", help="update stale pages in place")
    parser.add_argument("pages", type=Path, nargs="+")
    args = parser.parse_args()

    changes = {}
    path = TEMPLATE
    try:
        template, blocks = read(path)
        for path in args.pages:
            old, spans = read(path)
            new = old
            # Replace from the end so every original offset stays valid.
            for key, (a, b) in sorted(spans.items(), key=lambda item: item[1], reverse=True):
                i, j = blocks[key]
                new = new[:a] + template[i:j] + new[b:]
            if new != old:
                if args.write and not os.access(path, os.W_OK):
                    raise PermissionError("file is not writable")
                changes[path] = (old, new)

        # Only write after the entire batch has passed validation.
        for path, (old, new) in changes.items():
            if args.write:
                path.write_bytes(new.encode("utf-8"))
                print(f"updated {path}")
            elif args.check:
                print(path)
            else:
                name = os.path.relpath(path)
                print(f"diff --git a/{name} b/{name}")
                for line in difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                 f"a/{name}", f"b/{name}"):
                    print(line, end="" if line.endswith("\n") else "\n\\ No newline at end of file\n")
    except (ValueError, OSError) as exc:
        parser.error(f"{path}: {exc}")
    return int(args.check and bool(changes))


if __name__ == "__main__":
    raise SystemExit(main())
