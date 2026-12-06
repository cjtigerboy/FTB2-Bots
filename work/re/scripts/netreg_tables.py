"""Turn decompiled net-object registration functions (work\\re\\notes\\netreg\\*.c) into field tables.

Pattern (FTB2 v1.00, Ghidra addresses):
  FUN_08ba7720(&fieldId, offset, size, type, count, 0, schedule)   register one field (index = order)
  FUN_088e7354(&obj, fieldId, flag)                                 add field to object (flag 1/0)
  FUN_08ba7b58(&classId, "Name", sizeof)                           register structure
Offsets appear as `auStack_XX + (k - (int)auStack_BASE)`; offset = BASE - XX + k.

  python -I netreg_tables.py <netreg dir> <out.md> <out.json>
"""
import json, re, sys
from pathlib import Path

src, out_md, out_json = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
FIELD = re.compile(r"FUN_08ba7720\(&DAT_([0-9a-f]+),([^,]+),(0x[0-9a-f]+|\d+),(0x[0-9a-f]+|\d+),(0x[0-9a-f]+|\d+),(0x[0-9a-f]+|\d+),uVar1\)")
SCHED = re.compile(r"uVar1 = (FUN_[0-9a-f]+)\(\);")
ADD = re.compile(r"FUN_088e7354\(&DAT_[0-9a-f]+,DAT_([0-9a-f]+),(\d+)\)")
STRUCT = re.compile(r'FUN_08ba7b58\(&DAT_([0-9a-f]+),"([^"]+)",(0x[0-9a-f]+|\d+)\)')
CB = re.compile(r"FUN_088e71c0\(&DAT_([0-9a-f]+),DAT_[0-9a-f]+,(FUN_[0-9a-f]+),(FUN_[0-9a-f]+),(FUN_[0-9a-f]+),(FUN_[0-9a-f]+)\)")
TYPES = {0: "u8", 1: "s8", 2: "u16", 3: "s16", 4: "u32", 5: "s32", 6: "f32"}  # guess from size/usage, verify


def offset(expr, base):
    expr = expr.strip()
    if expr == "0":
        return 0
    m = re.fullmatch(r"auStack_([0-9a-f]+) \+ \(?(?:(0x[0-9a-f]+|\d+) )?-? ?\(int\)auStack_([0-9a-f]+)\)?", expr)
    if m:
        var, k, b = int(m.group(1), 16), int(m.group(2), 0) if m.group(2) else 0, int(m.group(3), 16)
        return b - var + k
    m = re.fullmatch(r"auStack_([0-9a-f]+) \+ -\(int\)auStack_([0-9a-f]+)", expr)
    if m:
        return int(m.group(2), 16) - int(m.group(1), 16)
    return expr


tables = []
for f in sorted(src.glob("*.c")):
    c = f.read_text()
    if "FUN_08ba7720" not in c:
        continue
    lines = c.splitlines()
    fields, sched, flags = [], None, {}
    for ln in lines:
        m = SCHED.search(ln)
        if m:
            sched = m.group(1)
        m = FIELD.search(ln.replace(" ,", ","))
        if m:
            fid, expr, size, typ, cnt, z = m.groups()
            fields.append({"index": len(fields), "fieldvar": "0x" + fid, "offset": offset(expr, None),
                           "size": int(size, 0), "type": int(typ, 0), "count": int(cnt, 0), "schedule": sched})
        m = ADD.search(ln)
        if m:
            flags["0x" + m.group(1)] = int(m.group(2))
    for fd in fields:
        fd["flag"] = flags.get(fd["fieldvar"])
    st = STRUCT.search(c)
    cb = CB.search(c)
    tables.append({"function": f.stem, "struct": st.group(2) if st else "?", "sizeof": int(st.group(3), 0) if st else None,
                   "callbacks": cb.groups()[1:] if cb else None, "fields": fields})

json.dump(tables, out_json.open("w"), indent=1)
with out_md.open("w") as o:
    o.write("# FTB2 net object field tables (from registration code)\n\n")
    o.write("Columns: field index (wire fieldIndex in FieldUpdate), offset in the state struct, size per element, type code, count, flag from the add-to-object call (1/0), schedule function.\n")
    o.write("Type codes seen with sizes: 6 -> 4-byte (float), 5 -> 4-byte int, 3/2 -> 2-byte, 0/1 -> 1-byte. Exact meaning to be confirmed.\n\n")
    for t in tables:
        o.write(f"## {t['struct']} (sizeof 0x{t['sizeof'] or 0:X}) - {t['function']}\n\n")
        if t["callbacks"]:
            o.write(f"Callbacks (create, update, postupdate, destroy): {', '.join(t['callbacks'])}\n\n")
        o.write("| idx | offset | size | type | count | flag | schedule |\n|---|---|---|---|---|---|---|\n")
        for fd in t["fields"]:
            off = f"0x{fd['offset']:02X}" if isinstance(fd["offset"], int) else fd["offset"]
            o.write(f"| {fd['index']} | {off} | {fd['size']} | {fd['type']} | {fd['count']} | {fd['flag']} | {fd['schedule']} |\n")
        o.write("\n")
print(len(tables), "structures:", ", ".join(f"{t['struct']}({len(t['fields'])})" for t in tables))
