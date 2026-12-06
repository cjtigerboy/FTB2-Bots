"""ZDB container reader (SOCOM FTB2, PSP).

Layout (little endian):
  0x00 u32 header size (0xC8)
  0x04 u32 directory entry size (0x58)
  0x08 u32 version (7)
  0x0C u32 1
  0x10 u32 data start offset
  0x14 u32 data size
  0x18 u32 build timestamp
  0xC4 u32 entry count
  0xC8 entries: char name[64], char tag[4], u32 kind, u32 offset (from data start),
       u32 size, u32 hash, u32 pad
"""
import struct
import sys
from collections import namedtuple

Entry = namedtuple("Entry", "index name tag kind offset size hash")


class Zdb:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.raw = f.read()
        r = self.raw
        (self.hdr_size, self.ent_size, self.version, _one,
         self.data_start, self.data_size, self.stamp) = struct.unpack_from("<7I", r, 0)
        self.count = struct.unpack_from("<I", r, self.hdr_size - 4)[0]
        self.entries = []
        for i in range(self.count):
            o = self.hdr_size + i * self.ent_size
            name = r[o:o + 64].split(b"\0")[0].decode("latin1")
            tag = r[o + 64:o + 68].decode("latin1")
            kind, off, size, h, _pad = struct.unpack_from("<5I", r, o + 68)
            self.entries.append(Entry(i, name, tag, kind, off, size, h))

    def data(self, e):
        s = self.data_start + e.offset
        return self.raw[s:s + e.size]

    def find(self, tag):
        return [e for e in self.entries if e.tag == tag]


if __name__ == "__main__":
    for p in sys.argv[1:]:
        z = Zdb(p)
        print("%s  ver=%d data_start=0x%x data_size=0x%x count=%d filesize=0x%x" % (
            p, z.version, z.data_start, z.data_size, z.count, len(z.raw)))
        for e in z.entries:
            print("  %3d %-4s kind=%3d off=0x%07x size=0x%07x hash=%08x  %s" % (
                e.index, e.tag, e.kind, e.offset, e.size, e.hash, e.name))
