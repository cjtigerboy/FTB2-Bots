"""Debug render: walkable grid (grey), collision walls (red; fences orange) and sample sight lines.

Dev tool (needs Pillow). Usage: python render_los.py map_id out.png [lines]
Lines: green = mesh and grid both see, blue = only the mesh sees, magenta = only the grid sees.
"""
import os, sys, math, random
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..")); sys.path.insert(0, os.path.join(HERE, "..", ".."))
from PIL import Image, ImageDraw
from losmesh import LosMesh, SEE_THROUGH, EYE_STAND
from navmap import NavMap


def render(map_id, out, lines=40, scale=3):
    nav = NavMap.load(map_id); mesh = LosMesh.load(map_id)
    x0, z0 = mesh.x0, mesh.z0
    W, H = int(mesh.nx * mesh.cell / 10 * scale), int(mesh.nz * mesh.cell / 10 * scale)
    img = Image.new("RGB", (W, H), (0, 0, 30)); d = ImageDraw.Draw(img)
    P = lambda x, z: ((x - x0) / 10 * scale, (z - z0) / 10 * scale)
    for g in nav.grids:
        for lz in range(g.rows):
            for lx in range(g.width):
                if g.walk[lz * g.width + lx]:
                    x = g.x_min + (lx + g.ix0) * g.cell; z = g.z_min + (lz + g.iz0) * g.cell
                    a = P(x, z); d.rectangle([a[0], a[1], a[0] + scale - 1, a[1] + scale - 1], fill=(70, 70, 70))
    for k in range(len(mesh.mat)):
        t = mesh.tri[9 * k:9 * k + 9]
        e1, e2 = t[3:6], t[6:9]
        n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
        L = math.sqrt(sum(v * v for v in n)) or 1
        if abs(n[1]) / L > 0.5:
            continue
        col = (255, 150, 0) if mesh.mat[k] & SEE_THROUGH else (220, 40, 40)
        pts = [P(t[0], t[2]), P(t[0] + e1[0], t[2] + e1[2]), P(t[0] + e2[0], t[2] + e2[2])]
        d.polygon(pts, outline=col)
    rng = random.Random(2); n = 0
    while n < lines:
        a, b = nav.pos(nav.random_node(rng)), nav.pos(nav.random_node(rng))
        if (a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2 > 500 ** 2:
            continue
        ea = (a[0], a[1] + EYE_STAND, a[2]); eb = (b[0], b[1] + EYE_STAND, b[2])
        m = mesh.visible(ea, eb); g = nav.line_of_sight(ea, eb, None, None)
        if not (m or g):
            continue
        col = (0, 255, 0) if m and g else ((80, 160, 255) if m else (255, 0, 255))
        d.line([P(a[0], a[2]), P(b[0], b[2])], fill=col, width=1); n += 1
    img.save(out)


if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 40)
