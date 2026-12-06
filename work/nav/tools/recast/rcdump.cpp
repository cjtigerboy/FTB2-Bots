// Recast voxel layers dump for the 3D map (FTB396). Recast: github.com/recastnavigation/recastnavigation, zlib license (Recast/License.txt).
// in:  binary file: int32 ntris, then ntris * 9 float32 (x y z of 3 vertices), then ntris uint8 area (1 walkable-able, 0 never)
// args: in out cs ch radius_cells climb height slope_deg bminx bminz bmaxx bmaxz
// out: binary: int32 w, h; float bmin[3], cs, ch; for each cell int32 span count; then spans:
//      uint16 y, uint16 room(cells), uint8 area, uint16 dist, uint16 reg, uint32 con
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include "Recast.h"

int main(int argc, char** argv) {
    if (argc < 13) { fprintf(stderr, "args\n"); return 2; }
    FILE* f = fopen(argv[1], "rb");
    int nt = 0;
    if (fread(&nt, 4, 1, f) != 1) return 3;
    std::vector<float> v(nt * 9);
    std::vector<unsigned char> keep(nt);
    if (fread(v.data(), 4, nt * 9, f) != (size_t)nt * 9) return 3;
    if (fread(keep.data(), 1, nt, f) != (size_t)nt) return 3;
    fclose(f);
    float cs = atof(argv[3]), ch = atof(argv[4]);
    int radius = atoi(argv[5]);
    float climb = atof(argv[6]), height = atof(argv[7]), slope = atof(argv[8]);
    float bmin[3] = {(float)atof(argv[9]), 1e9f, (float)atof(argv[10])};
    float bmax[3] = {(float)atof(argv[11]), -1e9f, (float)atof(argv[12])};
    for (int i = 0; i < nt * 3; i++) {
        float y = v[i * 3 + 1];
        if (y < bmin[1]) bmin[1] = y;
        if (y > bmax[1]) bmax[1] = y;
    }
    bmin[1] -= 1; bmax[1] += height + 1;
    int w = 0, h = 0;
    rcCalcGridSize(bmin, bmax, cs, &w, &h);
    rcContext ctx(false);
    rcHeightfield* hf = rcAllocHeightfield();
    if (!rcCreateHeightfield(&ctx, *hf, w, h, bmin, bmax, cs, ch)) return 4;
    std::vector<int> idx(nt * 3);
    for (int i = 0; i < nt * 3; i++) idx[i] = i;
    std::vector<unsigned char> areas(nt, 0);
    rcMarkWalkableTriangles(&ctx, slope, v.data(), nt * 3, idx.data(), nt, areas.data());
    for (int i = 0; i < nt; i++) if (!keep[i]) areas[i] = 0;
    int wh = (int)(height / ch + 0.999f), wc = (int)(climb / ch);
    if (!rcRasterizeTriangles(&ctx, v.data(), nt * 3, idx.data(), areas.data(), nt, *hf, wc)) return 5;
    rcFilterLowHangingWalkableObstacles(&ctx, wc, *hf);
    // no rcFilterLedgeSpans: ledges stay standable (soldiers stand at edges, climb and drop)
    rcFilterWalkableLowHeightSpans(&ctx, wh, *hf);
    rcCompactHeightfield* chf = rcAllocCompactHeightfield();
    if (!rcBuildCompactHeightfield(&ctx, wh, wc, *hf, *chf)) return 6;
    if (radius > 0 && !rcErodeWalkableArea(&ctx, radius, *chf)) return 7;
    if (!rcBuildDistanceField(&ctx, *chf)) return 8;
    if (!rcBuildRegions(&ctx, *chf, 0, 8, 20)) return 9;
    FILE* o = fopen(argv[2], "wb");
    fwrite(&chf->width, 4, 1, o);
    fwrite(&chf->height, 4, 1, o);
    fwrite(chf->bmin, 4, 3, o);
    fwrite(&chf->cs, 4, 1, o);
    fwrite(&chf->ch, 4, 1, o);
    for (int i = 0; i < w * h; i++) { int c = (int)chf->cells[i].count; fwrite(&c, 4, 1, o); }
    for (int i = 0; i < w * h; i++) {
        const rcCompactCell& c = chf->cells[i];
        for (int k = (int)c.index; k < (int)(c.index + c.count); k++) {
            const rcCompactSpan& s = chf->spans[k];
            unsigned short y = s.y, room = s.h, dist = chf->dist[k], reg = s.reg;
            unsigned char a = chf->areas[k];
            unsigned int con = s.con;
            fwrite(&y, 2, 1, o); fwrite(&room, 2, 1, o); fwrite(&a, 1, 1, o);
            fwrite(&dist, 2, 1, o); fwrite(&reg, 2, 1, o); fwrite(&con, 4, 1, o);
        }
    }
    fclose(o);
    printf("%d %d %d\n", w, h, chf->spanCount);
    return 0;
}
