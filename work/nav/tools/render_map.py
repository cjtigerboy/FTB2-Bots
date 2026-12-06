"""Debug render of a nav map: one panel per grid, shaded by height, coloured by connected area."""
import os, sys, collections, colorsys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from navmap import NavMap
from PIL import Image, ImageDraw

def render(map_id, out, scale=3, mode=None):
    nav = NavMap.load(map_id)
    comp = nav._components()
    sizes = collections.Counter(comp.values())
    main = sizes.most_common(1)[0][0]
    panels = []
    for g in nav.grids:
        img = Image.new("RGB", (g.width, g.rows), (0, 0, 40))
        px = img.load()
        hs = [g.h[o] for o in range(g.size) if g.walk[o]]
        lo, hi = (min(hs), max(hs)) if hs else (0, 1)
        for lz in range(g.rows):
            for lx in range(g.width):
                o = lz * g.width + lx
                if g.walk[o]:
                    v = int(70 + 185 * (g.h[o] - lo) / max(1e-6, hi - lo))
                    c = comp[g.base + o]
                    if c == main:
                        px[lx, lz] = (v, v, v)
                    else:
                        r, gg, b = colorsys.hsv_to_rgb((c * 0.381) % 1.0, 0.9, v / 255.0)
                        px[lx, lz] = (int(r * 255), int(gg * 255), int(b * 255))
                elif g.flags[o] & 2:
                    px[lx, lz] = (0, 60, 0)
        img = img.resize((g.width * scale, g.rows * scale), Image.NEAREST)
        d = ImageDraw.Draw(img)
        for a, lst in nav.links.items():
            ga, lx, lz = nav._split(a)
            if ga is g:
                for b, dy, vert in lst:
                    col = (255, 0, 0) if vert else (0, 255, 0)
                    d.rectangle([lx * scale - 1, lz * scale - 1, lx * scale + scale, lz * scale + scale], outline=col)
        if mode:
            for s in nav.spawns(mode):
                if s["grid"] == g.index:
                    lx, lz = s["ix"] - g.ix0, s["iz"] - g.iz0
                    col = (255, 160, 0) if s["side"] else (0, 160, 255)
                    d.point([lx * scale + 1, lz * scale + 1], fill=col)
            for p in nav.points(mode):
                if p["grid"] == g.index:
                    lx, lz = p["ix"] - g.ix0, p["iz"] - g.iz0
                    d.ellipse([lx * scale - 3, lz * scale - 3, lx * scale + 3, lz * scale + 3], outline=(255, 0, 255))
        panels.append(img)
    W = sum(p.width for p in panels) + 6 * (len(panels) - 1)
    H = max(p.height for p in panels)
    canvas = Image.new("RGB", (W, H), (30, 30, 30))
    x = 0
    for p in panels:
        canvas.paste(p, (x, 0)); x += p.width + 6
    canvas.save(out)
    return canvas.size

if __name__ == "__main__":
    print(render(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3, sys.argv[4] if len(sys.argv) > 4 else None))
