"""Screenshot one top-level window of a process without focusing it (PrintWindow).

  python window_shot.py <pid> <out.png>
Dev tool for the hands-on windows (hardware renderer, so VRAM shots are empty).
"""
import ctypes, ctypes.wintypes as wt, sys
from PIL import Image

u32 = ctypes.WinDLL("user32"); g32 = ctypes.WinDLL("gdi32")
u32.GetWindowDC.restype = wt.HDC
g32.CreateCompatibleDC.restype = wt.HDC
g32.CreateCompatibleBitmap.restype = wt.HBITMAP
g32.CreateCompatibleDC.argtypes = (wt.HDC,)
g32.CreateCompatibleBitmap.argtypes = (wt.HDC, ctypes.c_int, ctypes.c_int)
g32.SelectObject.argtypes = (wt.HDC, wt.HGDIOBJ)
g32.GetDIBits.argtypes = (wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT)
g32.DeleteObject.argtypes = (wt.HGDIOBJ,)
g32.DeleteDC.argtypes = (wt.HDC,)
u32.GetWindowDC.argtypes = (wt.HWND,)
u32.ReleaseDC.argtypes = (wt.HWND, wt.HDC)
u32.PrintWindow.argtypes = (wt.HWND, wt.HDC, wt.UINT)
EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def find(pid):
    found = []
    def cb(h, _):
        p = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        buf = ctypes.create_unicode_buffer(64); u32.GetClassNameW(h, buf, 64)
        if p.value == pid and buf.value == "PPSSPPWnd":
            found.append(h)
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    return found[0] if found else None


def shot(hwnd, out):
    r = wt.RECT(); u32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = u32.GetWindowDC(hwnd); mdc = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h); g32.SelectObject(mdc, bmp)
    u32.PrintWindow(hwnd, mdc, 2)  # PW_RENDERFULLCONTENT
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("x", wt.LONG), ("y", wt.LONG), ("c", wt.DWORD), ("i", wt.DWORD)]
    bi = BIH(); bi.biSize = ctypes.sizeof(BIH); bi.biWidth = w; bi.biHeight = -h; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out)
    g32.DeleteObject(bmp); g32.DeleteDC(mdc); u32.ReleaseDC(hwnd, hdc)


if __name__ == "__main__":
    h = find(int(sys.argv[1]))
    if not h:
        sys.exit("no PPSSPP window for that pid")
    shot(h, sys.argv[2])
    print("ok")
