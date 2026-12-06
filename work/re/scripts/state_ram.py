"""Read PSP RAM out of a PPSSPP v1.20 save state (.ppst) and look things up in it.

  python state_ram.py <state.ppst> ptr 0x08D06218          follow the local player pointer
  python state_ram.py <state.ppst> read 0x09C691F0 0x80    hex dump
  python state_ram.py <state.ppst> findf -62.5 -15.15 -250.7 [tol]   find an f32 triple

Dev tool (needs the zstandard package in tools\\venv).
"""
import struct
import sys

import numpy as np
import zstandard

RAM_BASE = 0x08000000
RAM_SIZE = 0x02000000
RAM_OFFSET = 0x48          # PSP 0x08000000 inside the decompressed state


def load_ram(path):
    b = open(path, 'rb').read()
    _, _, csize, usize = struct.unpack_from('<4I', b, 0)
    start = b.find(bytes.fromhex('28b52ffd'))
    raw = zstandard.ZstdDecompressor().decompress(b[start:start + csize], max_output_size=usize)
    return raw[RAM_OFFSET:RAM_OFFSET + RAM_SIZE]


def u32(ram, addr):
    return struct.unpack_from('<I', ram, addr - RAM_BASE)[0]


def main(argv):
    ram = load_ram(argv[0])
    cmd = argv[1]
    if cmd == 'ptr':
        p = u32(ram, int(argv[2], 0))
        print('%#010x -> %#010x' % (int(argv[2], 0), p))
        if RAM_BASE <= p < RAM_BASE + RAM_SIZE:
            x, y, z = struct.unpack_from('<3f', ram, p + 0x18 - RAM_BASE)
            print('net index %d  pos %.3f %.3f %.3f' % (u32(ram, p), x, y, z))
    elif cmd == 'read':
        a, n = int(argv[2], 0), int(argv[3], 0)
        for o in range(0, n, 16):
            print('%08x  %s' % (a + o, ram[a - RAM_BASE + o:a - RAM_BASE + o + 16].hex(' ')))
    elif cmd == 'findf':
        x, y, z = map(float, argv[2:5])
        tol = float(argv[5]) if len(argv) > 5 else 0.05
        f = np.frombuffer(ram, '<f4')
        for i in np.where(np.abs(f[1:-1] - y) < tol)[0] + 1:
            if abs(f[i - 1] - x) < tol and abs(f[i + 1] - z) < tol:
                print('%#010x' % (RAM_BASE + 4 * (i - 1)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
