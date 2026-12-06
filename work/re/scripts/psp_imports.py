"""Parse PSP PRX (ELF) module imports, resolve NIDs via PPSSPP HLE sources,
and find raw `jal stub` call sites. Usage:
  python -I psp_imports.py SOCOMPSP.PRX nids/hle out.json [base=0x08804000]
"""
import json, re, struct, sys
from pathlib import Path

prx = Path(sys.argv[1]).read_bytes()
hle_dir = Path(sys.argv[2])
out = Path(sys.argv[3])
BASE = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0x08804000

# --- NID table from PPSSPP: {0xNID, &Wrap..., "name", ...}
nidmap = {}
pat = re.compile(r'\{\s*0[xX]([0-9A-Fa-f]{8})\s*,\s*[^,{}]*,\s*"(\w+)"')
for f in hle_dir.glob("*.cpp"):
    for m in pat.finditer(f.read_text(errors="ignore")):
        nidmap.setdefault(int(m.group(1), 16), m.group(2))

# --- ELF parse
e_shoff, = struct.unpack_from("<I", prx, 0x20)
e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", prx, 0x2E)
e_phoff, = struct.unpack_from("<I", prx, 0x1C)
e_phentsize, e_phnum = struct.unpack_from("<HH", prx, 0x2A)
secs = []
for i in range(e_shnum):
    secs.append(struct.unpack_from("<10I", prx, e_shoff + i * e_shentsize))
shstr = secs[e_shstrndx][4]
def sname(s):
    o = shstr + s[0]; return prx[o:prx.index(b"\0", o)].decode()
sections = {sname(s): s for s in secs}
phdrs = [struct.unpack_from("<8I", prx, e_phoff + i * e_phentsize) for i in range(e_phnum)]
seg0 = phdrs[0]  # p_type,p_offset,p_vaddr,p_paddr,...

def v2o(va):  # vaddr (unrelocated) -> file offset
    for s in secs:
        addr, off, size, typ = s[3], s[4], s[5], s[1]
        if typ != 8 and addr <= va < addr + size and addr != 0 or (addr == 0 and typ == 1 and va < size and s is not secs[0] and False):
            return off + (va - addr)
    return seg0[1] + va - seg0[2]
def cstr(va):
    o = v2o(va); return prx[o:prx.index(b"\0", o)].decode(errors="replace")

if ".rodata.sceModuleInfo" in sections:
    mi_off = sections[".rodata.sceModuleInfo"][4]
else:
    mi_off = seg0[3] & 0x7FFFFFFF  # paddr holds file offset of module info
attr, ver = struct.unpack_from("<HH", prx, mi_off)
modname = prx[mi_off + 4: mi_off + 32].split(b"\0")[0].decode()
gp, ent_top, ent_end, stub_top, stub_end = struct.unpack_from("<5I", prx, mi_off + 32)

imports = []
p = stub_top
while p < stub_end:
    o = v2o(p)
    libname_p, lver, lflags, esize, vcount, fcount, nidtab, stubtab = struct.unpack_from("<IHHBBHII", prx, o)
    lib = cstr(libname_p) if libname_p else "?"
    funcs = []
    for i in range(fcount):
        nid, = struct.unpack_from("<I", prx, v2o(nidtab + 4 * i))
        stub = stubtab + 8 * i
        funcs.append({"nid": f"0x{nid:08X}", "name": nidmap.get(nid, f"{lib}_{nid:08X}"),
                      "stub": stub, "stub_va": f"0x{stub + BASE:08X}", "callers": []})
    imports.append({"lib": lib, "version": lver, "flags": lflags, "funcs": funcs})
    p += esize * 4

# --- raw jal scan over executable sections (targets are unrelocated vaddrs in a PRX)
stub2f = {f["stub"]: f for L in imports for f in L["funcs"]}
for s in secs:
    if s[1] == 1 and (s[2] & 4):  # PROGBITS + EXECINSTR
        addr, off, size = s[3], s[4], s[5]
        for k in range(0, size - 3, 4):
            ins, = struct.unpack_from("<I", prx, off + k)
            if ins >> 26 == 3:
                tgt = (ins & 0x3FFFFFF) << 2
                f = stub2f.get(tgt)
                if f:
                    f["callers"].append(f"0x{addr + k + BASE:08X}")

for L in imports:
    for f in L["funcs"]:
        f.pop("stub")
json.dump({"module": modname, "attr": attr, "gp": f"0x{gp + BASE:08X}", "base": f"0x{BASE:08X}",
           "sections": {n: {"addr": f"0x{s[3] + BASE:08X}", "size": s[5]} for n, s in sections.items() if n},
           "imports": imports}, out.open("w"), indent=1)
print(modname, "libs:", len(imports), "funcs:", len(stub2f), "nid names known:", len(nidmap))
for L in imports:
    unk = sum(1 for f in L["funcs"] if f["name"].startswith(L["lib"] + "_"))
    print(f'  {L["lib"]:28s} {len(L["funcs"]):3d} funcs, {unk} unnamed')
