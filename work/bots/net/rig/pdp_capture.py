"""Capture FTB2 ad hoc traffic at the PDP API through the PPSSPP debugger.

PPSSPP replaces calls to HLE import stubs, so breakpoints on the stubs never fire.
Instead this breaks inside the game's own SCE-RT transport wrappers, records the
arguments and payload bytes, and resumes. Empty receive polls are only counted.
Writes JSON lines to <out>; stops when <out>.stop exists.

  python pdp_capture.py --port 45001 --out ../../../re/capture/pdp-host.jsonl
"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ppsspp_dbg import Dbg

# FTB2 (UCUS-98645 v1.00). Ghidra addresses (image base 0x08804000); PPSSPP loads the
# module 0x3A00 higher (module base 0x08807A00).
DELTA = 0x3A00
G = {
    0x08B84194: "create.entry",   # FUN_08b84194(int *id_out, mac*, u32 *port_inout, int *cfg, int *ok)
    0x08B84224: "create.ret",     # after jal sceNetAdhocPdpCreate
    0x08C86398: "send.stub",      # PdpSend import stub: catches every caller (jal or jalr)
    0x08B84350: "send.call",      # jal sceNetAdhocPdpSend: a0 id, a1 dstmac*, a2 port, a3 data, t0 len
    0x08B844C0: "recv.call",      # jal sceNetAdhocPdpRecv: a1 srcmac*, a3 buf (one-shot, re-armed after each packet)
    0x08B844C8: "recv.ret",       # after jal sceNetAdhocPdpRecv: v0 result, sp+0 port u16, sp+4 len
}
BPS = {k + DELTA: v for k, v in G.items()}


def regs(d):
    cats = d.call("cpu.getAllRegs")["categories"]
    g = next(c for c in cats if c["name"] == "GPR")
    return dict(zip(g["registerNames"], g["uintValues"]))


def s32(v):
    return v - (1 << 32) if v & 0x80000000 else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=45001)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-payload", type=int, default=4096)
    a = ap.parse_args()
    out = Path(a.out)
    stop = Path(str(out) + ".stop")
    stop.unlink(missing_ok=True)
    d = Dbg(a.port)
    # receive breakpoint only trips when a datagram actually arrived (v0 == 0), so the
    # game is not paused every frame by empty non-blocking polls
    for addr, name in BPS.items():
        if name == "recv.ret":
            d.call("cpu.breakpoint.add", address=addr, enabled=True, condition="v0 == 0")
        elif name == "recv.call":
            d.call("cpu.breakpoint.add", address=addr, enabled=True)
            recv_call_addr = addr
        else:
            d.call("cpu.breakpoint.add", address=addr, enabled=True)
    f = out.open("a")
    recv_ctx = None
    create_ctx = None
    empty_polls = 0
    t0 = time.time()
    f.write(json.dumps({"t": 0, "ev": "start", "epoch": t0, "port": a.port}) + chr(10)); f.flush()
    n = 0
    try:
        while not stop.exists():
            st = d.call("cpu.status")
            if not st.get("stepping"):
                time.sleep(0.002)
                continue
            r = regs(d)
            pc = r["pc"]
            name = BPS.get(pc)
            if name is None:  # not our breakpoint: leave it alone
                time.sleep(0.05)
                continue
            rec = {"t": round(time.time() - t0, 4), "ev": name, "ra": f"0x{r['ra']:08X}"}
            keep = True
            try:
                if name in ("send.call", "send.stub"):
                    ln = r["t0"]
                    rec.update(id=r["a0"], dmac=d.read(r["a1"], 6).hex(), dport=r["a2"] & 0xFFFF, len=ln,
                               data=d.read(r["a3"], min(ln, a.max_payload)).hex() if ln else "")
                elif name == "recv.call":
                    recv_ctx = (r["a0"], r["a1"], r["a3"])
                    d.call("cpu.breakpoint.remove", address=recv_call_addr)
                    keep = False
                elif name == "recv.ret":
                    ret = s32(r["v0"])
                    ln = int.from_bytes(d.read(r["sp"] + 4, 4), "little")
                    # a1/a3 are clobbered by the HLE call: use pointers learned at recv.call
                    sid, smac, buf = recv_ctx or (None, None, None)
                    if ret < 0 or ln == 0 or buf is None:
                        empty_polls += 1
                        keep = False
                    else:
                        rec.update(id=sid, ret=ret, smac=d.read(smac, 6).hex(),
                                   sport=int.from_bytes(d.read(r["sp"], 2), "little"), len=ln,
                                   data=d.read(buf, min(ln, a.max_payload)).hex(), empty_polls_before=empty_polls)
                        empty_polls = 0
                    # re-learn pointers on the next poll
                    d.call("cpu.breakpoint.add", address=recv_call_addr, enabled=True)
                elif name == "create.entry":
                    create_ctx = r["a2"]
                    rec.update(mac=d.read(r["a1"], 6).hex(), port_req=int.from_bytes(d.read(r["a2"], 4), "little"),
                               cfg=d.read(r["a3"], 8).hex())
                elif name == "create.ret":
                    rec.update(ret=s32(r["v0"]))
                    if create_ctx:
                        rec["port_now"] = int.from_bytes(d.read(create_ctx, 4), "little")
            except Exception as e:
                rec["err"] = str(e)
            if keep:
                f.write(json.dumps(rec) + "\n"); f.flush()
                n += 1
            d.send("cpu.resume")
            for _ in range(500):
                if not d.call("cpu.status").get("stepping"):
                    break
                time.sleep(0.001)
    finally:
        for addr in BPS:
            try:
                d.call("cpu.breakpoint.remove", address=addr)
            except Exception:
                pass
        try:
            d.resume()
        except Exception:
            pass
        d.close()
        f.close()
        print(f"captured {n} events, {empty_polls} trailing empty polls")


if __name__ == "__main__":
    main()
