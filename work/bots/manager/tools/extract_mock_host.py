"""Write data/mock-host.json: the host's messages from a captured 2-player join.

  python tools/extract_mock_host.py [capture.jsonl]   (default work/re/capture/pdp-2-join.jsonl)

Read only on the capture. The mock host (mock_host.py) replays these bytes.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "net"))
from ftb2proto.frames import parse_frame          # noqa: E402
from ftb2proto.messages import parse_messages     # noqa: E402

WANT = {("ObjectUpdate", 4): "gamestate", ("ObjectUpdate", 9): "valve", ("ObjectUpdate", 1): "persona",
        ("ObjectUpdate", 2): "blather", ("ObjectUpdate", 0): "seal", ("ObjectUpdate", 5): "bomb",
        ("UpdateClientStatus", None): "update_status", ("Game Signal", None): "game_signal",
        ("SMMigrateOrder", None): "smmigrate", ("ClientUpdate", None): "client_update",
        ("App34", None): "app34", ("Type10", None): "peer_head"}


def main(argv):
    src = Path(argv[0]) if argv else HERE.parents[1] / "re" / "capture" / "pdp-2-join.jsonl"
    out = {}
    for line in src.open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("ev") != "recv.ret" or "data" not in r:
            continue
        try:
            f = parse_frame(bytes.fromhex(r["data"]))
        except ValueError:
            continue
        for b in f.blocks:
            try:
                msgs = parse_messages(b.payload)
            except ValueError:
                continue
            pos = 0
            for m in msgs:
                n = b.payload[pos]
                raw = b.payload[pos:pos + n]
                pos += n
                key = WANT.get((m.name, m.decoded.cls if m.name == "ObjectUpdate" else None))
                if key and key not in out:
                    out[key] = raw.hex()
    dst = HERE / "data" / "mock-host.json"
    dst.write_text(json.dumps({"source": src.name, "messages": out}, indent=1), encoding="utf-8")
    print("wrote %s (%d messages)" % (dst, len(out)))


if __name__ == "__main__":
    main(sys.argv[1:])
