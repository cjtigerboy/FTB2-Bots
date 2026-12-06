"""Folds the per-change notes (docs/changes/FTB###.md) into docs/changelog.md and
docs/release-notes.md. Run when the package is built:

  python work/launcher/tools/fold_changes.py            fold every note not folded yet
  python work/launcher/tools/fold_changes.py --dry-run  only say what would be folded

A note is one file per change. Its first line is the title ("# FTB131: what (date)"). With a
"## Changelog" and a "## Release notes" part, each part goes to its document. Without parts
the whole text is the changelog entry and its "- Player note: ..." lines are the release
notes. A note counts as folded when the changelog has a heading that starts with its number;
notes whose number is already there are left alone, so the tool can run any number of times.
The note files stay where they are.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"


def read(path):
    raw = path.read_bytes()
    bom = raw[:3] == b"\xef\xbb\xbf"
    text = raw.decode("utf-8-sig")
    crlf = "\r\n" in text
    return text.replace("\r\n", "\n"), bom, crlf


def write(path, text, bom, crlf):
    if crlf:
        text = text.replace("\n", "\r\n")
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


def cap(text):
    return text if "\\" in text.split(" ", 1)[0] else text[:1].upper() + text[1:]


def split_note(text):
    """-> (title, changelog body, release title or None, release body)."""
    lines = text.strip("\n").split("\n")
    title = lines[0].lstrip("# ").strip()
    body = "\n".join(lines[1:]).strip("\n")
    parts = re.split(r"^## +(.+)$", body, flags=re.M)
    if len(parts) == 1:                                   # no parts: one text, player lines picked out
        player, block = [], False
        for ln in body.split("\n"):
            if ln.startswith("- Player note:"):
                player.append("- " + cap(ln.split(":", 1)[1].strip()))
            elif re.match(r"^Player notes?: *$", ln):
                block = True                              # "Player note:" on its own line, bullets below
            elif block and ln.startswith("- "):
                player.append(ln)
            elif block and ln.strip():
                block = False
        return title, body, None, "\n".join(player)
    change, rel_title, release = parts[0].strip("\n"), None, ""
    for head, part in zip(parts[1::2], parts[2::2]):
        part = part.strip("\n")
        if head.lower().startswith("release notes"):
            release = part
            rel_title = head.split(":", 1)[1].strip() if ":" in head else None
        elif head.lower().startswith("changelog"):
            change = (change + "\n\n" + part).strip("\n")
        else:
            change = (change + "\n\n### " + head + "\n\n" + part).strip("\n")
    return title, change, rel_title, release


def number(name):
    m = re.match(r"FTB(\d+)", name)
    return int(m.group(1)) if m else -1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    log, lbom, lcrlf = read(DOCS / "changelog.md")
    rel, rbom, rcrlf = read(DOCS / "release-notes.md")
    notes = sorted((DOCS / "changes").glob("FTB*.md"), key=lambda p: number(p.name))
    folded = []
    for path in notes:
        tag = "FTB%d" % number(path.name)
        if re.search(r"^## %s\b" % tag, log, flags=re.M):
            continue
        title, change, rel_title, release = split_note(read(path)[0])
        folded.append(tag)
        if dry:
            continue
        head_end = log.index("\n\n") + 2                   # after "# Changelog"
        log = log[:head_end] + "## %s\n\n%s\n\n" % (title, change) + log[head_end:]
        if release.strip():
            what, _, date = title.partition(": ")[2].rpartition(" (")
            date = date.rstrip(")") if what else ""
            heading = "%s (%s%s)" % (cap(rel_title or what or title), tag, ", " + date if date else "")
            first = re.search(r"^## ", rel, flags=re.M)
            at = first.start() if first else len(rel)
            rel = rel[:at] + "## %s\n\n%s\n\n" % (heading, release) + rel[at:]
    if folded and not dry:
        write(DOCS / "changelog.md", log, lbom, lcrlf)
        write(DOCS / "release-notes.md", rel, rbom, rcrlf)
    print("%s: %s" % ("would fold" if dry else "folded", ", ".join(folded) if folded else "nothing new"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
