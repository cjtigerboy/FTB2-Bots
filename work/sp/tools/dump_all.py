"""Dump every ZRDR-format chunk of every ZDB to text files under <out>.

dump_all.py <RUN dir> <out dir>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rdr  # noqa: E402
from zdb import Zdb  # noqa: E402

TAGS = ("ZRDR", "VALV", "APAL")


def main(root, out):
    n = 0
    for d, _, files in os.walk(root):
        for f in sorted(files):
            if not f.upper().endswith(".ZDB"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            z = Zdb(p)
            seen = {}
            for e in z.entries:
                if e.tag not in TAGS or e.size < 16:
                    continue
                data = z.data(e)
                if data[:2] not in (b"\x84\x00", b"\x04\x00"):
                    continue
                try:
                    text = rdr.to_text(rdr.parse(data))
                except Exception as ex:  # keep going, note the failure
                    text = ";; parse failed: %r" % (ex,)
                base = "%s__%s__%s" % (rel.replace("/", "__")[:-4], e.tag, e.name.replace("/", "_").replace(".", "_"))
                k = seen.get(base, 0)
                seen[base] = k + 1
                if k:
                    base += "_%d" % k
                os.makedirs(out, exist_ok=True)
                with open(os.path.join(out, base + ".txt"), "w", encoding="utf-8") as fh:
                    fh.write(";; %s %s %s\n%s\n" % (rel, e.tag, e.name, text))
                n += 1
    print("chunks", n)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
