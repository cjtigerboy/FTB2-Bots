"""Small helpers for reading SOCOMPSP.PRX (relocatable PSP ELF, image base 0x08804000 in the notes)."""
import struct, sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pydeps"))
import capstone

BASE = 0x08804000
PRX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "re", "SOCOMPSP.PRX")


class Prx:
    def __init__(self, path=PRX):
        self.raw = open(path, "rb").read()
        r = self.raw
        phoff, = struct.unpack_from("<I", r, 0x1c)
        phnum, = struct.unpack_from("<H", r, 0x2c)
        self.segs = []
        for i in range(phnum):
            t, off, va, pa, fsz, msz, fl, al = struct.unpack_from("<8I", r, phoff + 32 * i)
            if t == 1:
                self.segs.append((va, off, fsz, msz))
        size = max(va + msz for va, off, fsz, msz in self.segs)
        self.img = bytearray(size)
        for va, off, fsz, msz in self.segs:
            self.img[va:va + fsz] = r[off:off + fsz]
        self.text_end = self.segs[0][2]
        self.md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)

    def u32(self, a):
        return struct.unpack_from("<I", self.img, a - BASE)[0]

    def dis(self, a, n):
        out = []
        code = bytes(self.img[a - BASE:a - BASE + 4 * n])
        for k in range(n):
            w = code[4 * k:4 * k + 4]
            ins = next(self.md.disasm(w, a + 4 * k), None)
            if ins is None:
                out.append((a + 4 * k, struct.unpack("<I", w)[0], ".word", "%08x" % struct.unpack("<I", w)[0]))
            else:
                out.append((a + 4 * k, struct.unpack("<I", w)[0], ins.mnemonic, ins.op_str))
        return out

    def cstr(self, a):
        o = a - BASE
        e = self.img.index(b"\0", o)
        return self.img[o:e].decode("latin1")


if __name__ == "__main__":
    p = Prx()
    a = int(sys.argv[1], 16); n = int(sys.argv[2])
    for adr, w, m, o in p.dis(a, n):
        print("%08x  %08x  %-8s %s" % (adr, w, m, o))
