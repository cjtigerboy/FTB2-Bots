"""Minimal client for the PPSSPP WebSocket debugger (ws://127.0.0.1:<port>/debugger).

CLI (one-shot commands, connect -> do -> disconnect):
  python ppsspp_dbg.py --port 45001 status
  python ppsspp_dbg.py --port 45001 shot out.png
  python ppsspp_dbg.py --port 45001 press cross [frames] [repeat] [gap_s]
  python ppsspp_dbg.py --port 45001 hold up 30           (hold for N frames)
  python ppsspp_dbg.py --port 45001 analog x y [left|right] [seconds]
  python ppsspp_dbg.py --port 45001 read 0x08800000 64
  python ppsspp_dbg.py --port 45001 readstr 0x08c96b88
  python ppsspp_dbg.py --port 45001 call <event> '<json params>'
"""
import argparse, base64, ipaddress, json, sys, threading, time, queue
import websocket


def _require_loopback(host):
    if host == "localhost":
        return
    try:
        if ipaddress.ip_address(host).is_loopback:
            return
    except ValueError:
        pass
    raise ValueError(f"Offline loopback address required for PPSSPP debugger, got {host!r}")


class Dbg:
    def __init__(self, port, host="127.0.0.1", timeout=10):
        _require_loopback(host)
        self.ws = websocket.create_connection(f"ws://{host}:{port}/debugger", timeout=timeout)
        self.ticket = 0
        self.events = queue.Queue()
        self.pending = {}
        self.lock = threading.Lock()
        self.alive = True
        self.t = threading.Thread(target=self._reader, daemon=True)
        self.t.start()

    def _reader(self):
        while self.alive:
            try:
                raw = self.ws.recv()
            except Exception:
                break
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            tk = msg.get("ticket")
            if tk is not None and tk in self.pending:
                self.pending.pop(tk).put(msg)
            else:
                self.events.put(msg)
        self.alive = False

    def call(self, event, timeout=15, **params):
        with self.lock:
            self.ticket += 1
            tk = self.ticket
        q = queue.Queue()
        self.pending[tk] = q
        self.ws.send(json.dumps({"event": event, "ticket": tk, **params}))
        try:
            msg = q.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError(event)
        if msg.get("event") == "error":
            raise RuntimeError(f"{event}: {msg.get('message')}")
        return msg

    def send(self, event, **params):
        self.ws.send(json.dumps({"event": event, **params}))

    def wait_event(self, name, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            try:
                m = self.events.get(timeout=max(0.05, end - time.time()))
            except queue.Empty:
                break
            if m.get("event") == name:
                return m
        raise TimeoutError(name)

    def pause(self):
        if not self.call("cpu.status").get("stepping"):
            self.send("cpu.stepping")
            self.wait_event("cpu.stepping")

    def resume(self):
        if self.call("cpu.status").get("stepping"):
            self.send("cpu.resume")
            self.wait_event("cpu.resume")

    def read(self, addr, size):
        return base64.b64decode(self.call("memory.read", address=addr, size=size)["base64"])

    def shot(self, path):
        from PIL import Image
        # screenshots need the CPU stepping: pause, grab, resume
        was_stepping = self.call("cpu.status").get("stepping")
        self.pause()
        try:
            try:
                m = self.call("gpu.buffer.screenshot", type="base64", timeout=20)
            except RuntimeError:
                # minimized window has no output buffer; use the PSP render target instead
                m = self.call("gpu.buffer.renderColor", type="base64", timeout=20)
        finally:
            if not was_stepping:
                self.resume()
        w, h = m["width"], m["height"]
        raw = base64.b64decode(m["base64"])
        mode = "RGBA" if m["format"].startswith("R8G8B8A8") else "BGRA"
        img = Image.frombuffer("RGBA", (w, h), raw, "raw", mode, 0, 1).convert("RGB")
        if m.get("flipped"):
            img = img.transpose(Image.FLIP_TOP_BOTTOM)
        img.save(path)
        return w, h

    def vram_shot(self, path, fmt="565", base=0x04000000):
        """Frame from emulated VRAM (needs SoftwareRenderer = True). Saves both 16-bit
        double buffers side by side; the newer frame is whichever changed."""
        import numpy as np
        from PIL import Image
        raw = self.read(base, 0x88000)
        imgs = []
        for off in (0, 0x44000):
            h = np.frombuffer(raw[off:off + 512 * 272 * 2], dtype=np.uint16).reshape(272, 512)[:, :480].astype(np.uint32)
            if fmt == "565":
                rgb = np.stack([(h & 31) << 3, ((h >> 5) & 63) << 2, ((h >> 11) & 31) << 3], -1)
            elif fmt == "5551":
                rgb = np.stack([(h & 31) << 3, ((h >> 5) & 31) << 3, ((h >> 10) & 31) << 3], -1)
            else:  # 4444
                rgb = np.stack([(h & 15) << 4, ((h >> 4) & 15) << 4, ((h >> 8) & 15) << 4], -1)
            imgs.append(rgb.astype(np.uint8))
        Image.fromarray(np.concatenate(imgs, 1)).save(path)

    def press(self, button, frames=2):
        return self.call("input.buttons.press", button=button, duration=frames, timeout=30)

    def close(self):
        self.alive = False
        try:
            self.ws.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=45001)
    ap.add_argument("cmd")
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    d = Dbg(a.port)
    try:
        c, x = a.cmd, a.args
        if c == "status":
            print(json.dumps(d.call("game.status")), json.dumps(d.call("version")))
        elif c == "shot":
            print(d.shot(x[0]))
        elif c == "vshot":
            d.vram_shot(x[0], x[1] if len(x) > 1 else "565")
            print("ok")
        elif c == "press":
            frames = int(x[1]) if len(x) > 1 else 2
            rep = int(x[2]) if len(x) > 2 else 1
            gap = float(x[3]) if len(x) > 3 else 0.25
            for i in range(rep):
                d.press(x[0], frames)
                time.sleep(gap)
            print("ok")
        elif c == "hold":
            d.press(x[0], int(x[1]))
            print("ok")
        elif c == "analog":
            stick = x[2] if len(x) > 2 else "left"
            d.call("input.analog.send", x=float(x[0]), y=float(x[1]), stick=stick)
            if len(x) > 3:
                time.sleep(float(x[3]))
                d.call("input.analog.send", x=0.0, y=0.0, stick=stick)
            print("ok")
        elif c == "read":
            print(d.read(int(x[0], 0), int(x[1], 0)).hex())
        elif c == "readstr":
            print(d.call("memory.readString", address=int(x[0], 0)).get("value"))
        elif c == "call":
            print(json.dumps(d.call(x[0], **(json.loads(x[1]) if len(x) > 1 else {}))))
        else:
            sys.exit("unknown command")
    finally:
        d.close()


if __name__ == "__main__":
    main()
