"""Repair Windows paths in text files that an earlier shell heredoc turned into control
characters (\\b -> backspace, \\n -> newline, \\r -> carriage return, \\t -> tab, \\a, \\f, \\v).

  python fix_escapes.py <file> [<file> ...]

Only touches characters that cannot appear in these Markdown files on purpose: backspace,
bell, form feed, vertical tab, a carriage return not followed by a newline, tabs, and a
newline directly after "\\bots" style fragments ("ots" + newline + "et" = "bots\\net").
"""
import io
import sys

BS = chr(92)


def fix(text):
    out = text
    for ch, letter in ((chr(8), "b"), (chr(7), "a"), (chr(12), "f"), (chr(11), "v"), (chr(9), "t")):
        out = out.replace(ch, BS + letter)
    # carriage return not part of CRLF
    fixed = []
    for i, ch in enumerate(out):
        if ch == chr(13) and (i + 1 >= len(out) or out[i + 1] != chr(10)):
            fixed.append(BS + "r")
        else:
            fixed.append(ch)
    out = "".join(fixed)
    # \n inside work\bots\net paths (line break, possibly CRLF, between "bots" and "et")
    for nl in (chr(13) + chr(10), chr(10)):
        out = out.replace(BS + "bots" + nl + "et", BS + "bots" + BS + "net")
    # \r and \n inside work\re\..., \notes, \net-objects, \runner that became line breaks
    import re
    nl = "(?:" + chr(13) + chr(10) + "|" + chr(13) + "|" + chr(10) + ")"
    b = re.escape(BS)
    out = re.sub("work" + nl + "e(" + b + "|" + nl + ")", lambda m: "work" + BS + "re" + (BS if m.group(1) == BS else m.group(1)), out)
    out = re.sub("(" + b + "re)" + nl + "otes", lambda m: m.group(1) + BS + "notes", out)
    out = re.sub("(notes)" + nl + "et", lambda m: m.group(1) + BS + "net", out)
    out = re.sub("(" + b + "net)" + nl + "unner", lambda m: m.group(1) + BS + "runner", out)
    return out


def main(paths):
    for p in paths:
        raw = io.open(p, encoding="utf-8-sig", newline="").read()
        new = fix(raw)
        if new != raw:
            io.open(p, "w", encoding="utf-8-sig", newline="").write(new)
            print("fixed", p)
        else:
            print("clean", p)


if __name__ == "__main__":
    main(sys.argv[1:])
