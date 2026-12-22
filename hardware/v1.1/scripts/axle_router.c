// Трасувальник двосторонньої плати під домашнє травлення (TechBIT v1.1).
// Копія hardware/v2/scripts/cab_router.c з такими відмінностями:
//   - доріжки 0,6-1,5 мм, перехід - дріт у площадці 2,0 мм;
//   - шар 1 не існує: по ньому не трасуємо, а його keep означає «тут не можна переходів»;
//   - переходи дорогі (cost), верх лишаємо суцільною землею;
//   - земляні площадки сходяться до спільного переходу, якщо так дешевше, ніж свердлити новий;
//   - th = 2: отвір без металізації, землі на верхньому шарі він не дає.
// Сітка 0,2 мм, шари 0 = F.Cu, 2 = B.Cu; метод PathFinder: кола прокладаються по черзі,
// конфлікти дорожчають з кожним проходом, і кола, що заважають одне одному, перекладаються.
// Вхід і вихід - прості текстові файли, їх пише й читає gen_cab_round_v2_pcb.py.
//
// Вхід:
//   board W H CLR EDGE
//   circle x y r                                  (необов'язково: кругла плата)
//   shape net layermask isTH npts x y x y ...      (net = -1: отвір або чужа мідь без кола)
//   keep layermask x1 y1 x2 y2                     (тут не можна ні трас, ні переходів)
//   net id hw_neck hw plane order                  (plane = 1: кожну площадку вести до переходу на землю)
//   iters N
//   cost VC VG TOP                               (ціна переходу сигналу, переходу на землю, верхнього шару)
//   tidy 1                                        (після трасування вирівняти доріжки)
// Вихід:
//   seg net layer x1 y1 x2 y2 w | via net x y | fail net
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <float.h>

#define G 0.2
#define NL 3
#define NK 5
#define OWN 13                      // 2,6 мм між переходами одного кола, у клітинках
#define VK NK                       // клас переходу
static const double HW[NK + 1] = {0.30, 0.40, 0.50, 0.60, 0.75, 1.00};
static double BW, BH, CLR, EDGE, CX, CY, CR = 0;
static int NX, NY, N;
typedef struct { int net, mask, th, n; double *p; double x1, y1, x2, y2; int *cell, nc; } Shape;
typedef struct { int id, kn, k, plane, ord; int *sh, ns; int *path, np, cap; int *via, nv, vcap; int fail, done; } Net;
static Shape *S; static int nS;
static Net *M; static int nM;
static float *D1, *D2; static int *N1;
static float *Pad[NL]; static float *THd;
static unsigned char *Keep;
static unsigned short *Occ[NK + 1];
static float *Hist;
static int *Mark; static int markId;
static double pres = 0.6;
static double VC = 120, VG = 30, TOP = 1.3;   // ціна сигнального переходу, переходу на землю й верхнього шару

static double segd(double px, double py, double ax, double ay, double bx, double by) {
    double dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy, t = l > 0 ? ((px - ax) * dx + (py - ay) * dy) / l : 0;
    if (t < 0) t = 0; if (t > 1) t = 1;
    return hypot(px - ax - t * dx, py - ay - t * dy);
}
static double polyd(const Shape *s, double x, double y) {       // від'ємна всередині
    double d = DBL_MAX; int in = 0;
    for (int i = 0, j = s->n - 1; i < s->n; j = i++) {
        double xi = s->p[2*i], yi = s->p[2*i+1], xj = s->p[2*j], yj = s->p[2*j+1];
        double q = segd(x, y, xi, yi, xj, yj); if (q < d) d = q;
        if (((yi > y) != (yj > y)) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) in = !in;
    }
    return in ? -d : d;
}
// відстань від точки до краю плати
static inline double edged(double x, double y) { return CR > 0 ? CR - hypot(x - CX, y - CY) : fmin(fmin(x, BW - x), fmin(y, BH - y)); }
#define ID(l, x, y) (((l) * NY + (y)) * NX + (x))

static void fields(void) {
    int T = N * NL;
    D1 = malloc(T * 4); D2 = malloc(T * 4); N1 = malloc(T * 4);
    for (int i = 0; i < T; i++) { D1[i] = D2[i] = 9; N1[i] = -99; }
    for (int l = 0; l < NL; l++) { Pad[l] = malloc(N * 4); for (int i = 0; i < N; i++) Pad[l][i] = 9; }
    THd = malloc(N * 4); for (int i = 0; i < N; i++) THd[i] = 9;
    for (int k = 0; k < nS; k++) {
        Shape *s = &S[k]; double m = 2.6;
        int x0 = fmax(0, (s->x1 - m) / G), x1 = fmin(NX - 1, (s->x2 + m) / G + 1);
        int y0 = fmax(0, (s->y1 - m) / G), y1 = fmin(NY - 1, (s->y2 + m) / G + 1);
        int cap = 64; s->cell = malloc(cap * 4); s->nc = 0;
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            double d = polyd(s, x * G, y * G);
            if (d < -0.02) { if (s->nc == cap) s->cell = realloc(s->cell, (cap *= 2) * 4); s->cell[s->nc++] = y * NX + x; }
            if (d < 0) d = 0;
            for (int l = 0; l < NL; l++) if (s->mask >> l & 1) {
                int i = ID(l, x, y);
                if (s->net == N1[i] && s->net >= 0) { if (d < D1[i]) D1[i] = d; }
                else if (d < D1[i]) { D2[i] = D1[i]; D1[i] = d; N1[i] = s->net; }
                else if (d < D2[i]) D2[i] = d;
                if (d < Pad[l][y * NX + x]) Pad[l][y * NX + x] = d;
            }
            if (s->th && d < THd[y * NX + x]) THd[y * NX + x] = d;
        }
    }
}
static inline double dist(int i, int net) { return N1[i] == net ? D2[i] : D1[i]; }

static unsigned char *Neck;         // біля власних площадок дозволено вужчу доріжку
static void neckmap(Net *n) {
    memset(Neck, 0, N * NL);
    for (int q = 0; q < n->ns; q++) {
        Shape *s = &S[n->sh[q]]; double m = 2.0;
        int x0 = fmax(0, (s->x1 - m) / G), x1 = fmin(NX - 1, (s->x2 + m) / G + 1);
        int y0 = fmax(0, (s->y1 - m) / G), y1 = fmin(NY - 1, (s->y2 + m) / G + 1);
        for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++)
            for (int l = 0; l < NL; l++) if (s->mask >> l & 1) Neck[ID(l, x, y)] = 1;
    }
}
// клас ширини в клітинці: повна ширина, а біля площадок - вужча, якщо повна не проходить
static inline int klass(Net *n, int i) {
    if (dist(i, n->id) >= HW[n->k] + CLR) return n->k;
    if ((Neck[i] || n->kn == n->k) && dist(i, n->id) >= HW[n->kn] + CLR) return n->kn;
    return -1;
}
static int *OwnV, ownvId;
static inline int viaok(Net *n, int c) {
    if (OwnV[c] == ownvId) return 0;
    int x = c % NX, y = c / NX;
    if (edged(x * G, y * G) < EDGE + HW[VK]) return 0;
    for (int l = 0; l < NL; l++) if ((l != 1 && dist(l * N + c, n->id) < HW[VK] + CLR) || Keep[l * N + c]) return 0;
    if (Pad[0][c] < HW[VK] + 0.08 || Pad[2][c] < HW[VK] + 0.08) return 0;     // не в площадці: припій стече
    return THd[c] >= HW[VK] + 0.2;
}
static void stamp(Net *n, int sign) {
    static int RX[NK + 1][NK + 1]; static int init = 0;
    if (!init) { for (int a = 0; a <= NK; a++) for (int b = 0; b <= NK; b++) RX[a][b] = (int)ceil((HW[a] + HW[b] + CLR) / G - 1e-6); init = 1; }
    for (int k = 0; k <= NK; k++) {
        markId++;
        for (int pass = 0; pass < 2; pass++) {
            int cnt = pass ? n->nv : n->np;
            for (int q = 0; q < cnt; q++) {
                if (!pass && n->path[q] < 0) continue;
                int v = pass ? n->via[q] : n->path[q] >> 3, o = pass ? VK : n->path[q] & 7;
                int l0 = pass ? 0 : v / N, l1 = pass ? NL - 1 : l0, c = v % N, cx = c % NX, cy = c / NX;
                double R = HW[o] + HW[k] + CLR; int r = RX[o][k];
                for (int l = l0; l <= l1; l++) for (int dy = -r; dy <= r; dy++) {
                    int y = cy + dy; if (y < 0 || y >= NY) continue;
                    for (int dx = -r; dx <= r; dx++) {
                        int x = cx + dx; if (x < 0 || x >= NX) continue;
                        if ((dx * dx + dy * dy) * G * G >= R * R - 1e-6) continue;
                        int i = ID(l, x, y); if (Mark[i] == markId) continue;
                        Mark[i] = markId; Occ[k][i] += sign;
                    }
                }
            }
        }
    }
}
// --- черга з пріоритетом
typedef struct { float f; int i; } HN;
static HN *Q; static int qn, qcap;
static void push(float f, int i) {
    if (qn == qcap) Q = realloc(Q, (qcap = qcap ? qcap * 2 : 1 << 16) * sizeof(HN));
    int a = qn++; while (a) { int p = (a - 1) / 2; if (Q[p].f <= f) break; Q[a] = Q[p]; a = p; } Q[a].f = f; Q[a].i = i;
}
static HN pop(void) {
    HN r = Q[0], e = Q[--qn]; int a = 0;
    for (;;) { int b = 2 * a + 1; if (b >= qn) break; if (b + 1 < qn && Q[b+1].f < Q[b].f) b++; if (Q[b].f >= e.f) break; Q[a] = Q[b]; a = b; }
    Q[a] = e; return r;
}
static float *Dst; static int *Prev; static int *Stamp; static int stampId;
static int *Goal; static int goalId;      // Goal[i] = goalId*1 -> ціль

static inline float ccost(Net *n, int i, int k) {
    float o = Occ[k][i];
    return (1.0f + Hist[i]) * (1.0f + (float)pres * o) + (k < n->k ? 0.6f : 0.0f);
}
static void addpath(Net *n, int v) { if (n->np == n->cap) n->path = realloc(n->path, (n->cap = n->cap ? n->cap * 2 : 256) * 4); n->path[n->np++] = v; }
// OwnV: поруч із власним переходом другий не свердлимо
static void addvia(Net *n, int c) { for (int i = 0; i < n->nv; i++) if (n->via[i] == c) return;
    for (int dy = -OWN; dy <= OWN; dy++) for (int dx = -OWN; dx <= OWN; dx++) { int x = c % NX + dx, y = c / NX + dy;
        if ((dx || dy) && x >= 0 && y >= 0 && x < NX && y < NY) OwnV[y * NX + x] = ownvId; }
    if (n->nv == n->vcap) n->via = realloc(n->via, (n->vcap = n->vcap ? n->vcap * 2 : 16) * 4); n->via[n->nv++] = c; }

static int *UF;
static int fnd(int a) { while (UF[a] != a) a = UF[a] = UF[UF[a]]; return a; }

static void route(Net *n) {
    n->np = n->nv = 0; n->fail = 0; ownvId++;
    neckmap(n);
    int ns = n->ns;
    UF = realloc(UF, (ns + 1) * 4); for (int i = 0; i < ns; i++) UF[i] = i;
    // площадки, що вже дотикаються (у т.ч. ручними трасами)
    static int *Lab = 0; if (!Lab) Lab = malloc(N * NL * 4);
    static int *LabSt = 0; static int labId = 0; if (!LabSt) { LabSt = calloc(N * NL, 4); }
    labId++;
    for (int q = 0; q < ns; q++) { Shape *s = &S[n->sh[q]];
        for (int c = 0; c < s->nc; c++) for (int l = 0; l < NL; l++) if (s->mask >> l & 1) {
            int i = l * N + s->cell[c];
            if (LabSt[i] == labId) UF[fnd(q)] = fnd(Lab[i]); else { LabSt[i] = labId; Lab[i] = q; } } }
    static const int DX[8] = {1,-1,0,0,1,1,-1,-1}, DY[8] = {0,0,1,-1,1,-1,1,-1};
    int *treeCells = 0, nt = 0, tcap = 0;
    char *onplane = calloc(ns + 1, 1);
    if (n->plane) for (int q = 0; q < ns; q++) if (S[n->sh[q]].th == 1) onplane[fnd(q)] = 1;
    for (int guard = 0; guard < 4000; guard++) {
        int src = -1;
        if (n->plane) { for (int q = 0; q < ns; q++) if (!onplane[fnd(q)]) { src = fnd(q); break; } if (src < 0) break; }
        else { int r0 = fnd(0), multi = 0; for (int q = 1; q < ns; q++) if (fnd(q) != r0) multi = 1; if (!multi) break; src = r0; }
        goalId++; stampId++; qn = 0;
        for (int q = 0; q < ns; q++) { Shape *s = &S[n->sh[q]]; int mine = fnd(q) == src;
            if (n->plane && !mine && !onplane[fnd(q)]) continue;
            for (int c = 0; c < s->nc; c++) for (int l = 0; l < NL; l++) if (s->mask >> l & 1) {
                int i = l * N + s->cell[c];
                if (mine) { if (klass(n, i) >= 0 && !Keep[i]) { if (Stamp[i] != stampId) { Stamp[i] = stampId; Dst[i] = 0; Prev[i] = -1; push(0, i); } } }
                else Goal[i] = goalId; } }
        if (!n->plane) for (int t = 0; t < nt; t++) { int i = treeCells[t]; if (Stamp[i] != stampId) { Stamp[i] = stampId; Dst[i] = 0; Prev[i] = -1; push(0, i); } }
        // земля: чужа площадка може прийти й на вже прокладену доріжку, що дійшла до переходу
        if (n->plane) for (int t = 0; t < nt; t++) Goal[treeCells[t]] = goalId;
        int hit = -1, hitvia = 0, bv = -1; float bf = 1e18f;
        while (qn) {
            HN h = pop(); int i = h.i; if (h.f > Dst[i] + 1e-5f) continue;
            if (bv >= 0 && h.f >= bf) { hit = bv; hitvia = 1; break; }
            if (Goal[i] == goalId) { hit = i; break; }
            int l = i / N, c = i % N, x = c % NX, y = c / NX;
            for (int d = 0; d < 8; d++) {
                int nx = x + DX[d], ny = y + DY[d]; if (nx < 0 || ny < 0 || nx >= NX || ny >= NY) continue;
                int j = ID(l, nx, ny); if (Keep[j]) continue; int k = klass(n, j); if (k < 0) continue;
                if (edged(nx * G, ny * G) < EDGE + HW[k]) continue;
                float f = h.f + ccost(n, j, k) * (d < 4 ? 1.0f : 1.4143f) * (l == 0 ? (float)TOP : 1.0f);
                if (Stamp[j] != stampId || f < Dst[j] - 1e-5f) { Stamp[j] = stampId; Dst[j] = f; Prev[j] = i; push(f, j); }
            }
            if (n->plane && viaok(n, c)) {                // земля: новий дротяний перехід
                float o = Occ[VK][c] + Occ[VK][N + c] + Occ[VK][2 * N + c], f = h.f + VG * (1 + Hist[c]) * (1 + (float)pres * o);
                if (f < bf) { bf = f; bv = i; }
            }
            if (!n->plane && viaok(n, c)) {
                float o = Occ[VK][c] + Occ[VK][N + c] + Occ[VK][2 * N + c];
                float vc = (float)VC * (1 + Hist[c]) * (1 + (float)pres * o);
                for (int m = 0; m < NL; m += 2) if (m != l) { int j = m * N + c; if (klass(n, j) < 0) continue; float f = h.f + vc;
                    if (Stamp[j] != stampId || f < Dst[j] - 1e-5f) { Stamp[j] = stampId; Dst[j] = f; Prev[j] = i; push(f, j); } }
            }
        }
        if (hit < 0 && bv >= 0) { hit = bv; hitvia = 1; }
        if (hit < 0) { n->fail++; if (n->plane) { onplane[src] = 1; continue; }
            // недосяжний кластер: відкладаємо його й пробуємо решту від іншої площадки
            break; }
        if (hitvia) addvia(n, hit % N);
        int grp = -1;
        if (!hitvia) for (int q = 0; q < ns && grp < 0; q++) { if (fnd(q) == src) continue; Shape *s = &S[n->sh[q]]; if (!(s->mask >> (hit / N) & 1)) continue;
            for (int c = 0; c < s->nc; c++) if (s->cell[c] == hit % N) { grp = fnd(q); break; } }
        for (int i = hit; i >= 0; i = Prev[i]) {
            int k = klass(n, i); if (k < 0) k = n->kn;
            addpath(n, i << 3 | k);
            if (nt == tcap) treeCells = realloc(treeCells, (tcap = tcap ? tcap * 2 : 1024) * 4);
            treeCells[nt++] = i;
            int p = Prev[i]; if (p >= 0 && p / N != i / N) addvia(n, i % N);
        }
        addpath(n, -1);                                   // кінець ламаної
        if (n->plane) { onplane[src] = 1; if (grp >= 0) { UF[src] = grp; onplane[grp] = 1; } }
        else if (grp >= 0) UF[grp] = src;
    }
    free(treeCells); free(onplane);
}
static int clean(Net *n, int mode) {     // кількість клітинок, де коло зачіпає чужі траси
    int c = 0;
    for (int q = 0; q < n->np; q++) { if (n->path[q] < 0) continue; int i = n->path[q] >> 3, k = n->path[q] & 7; if (Occ[k][i] > (mode ? 1 : 0)) { c++; if (mode) Hist[i] += 0.35f; } }
    for (int q = 0; q < n->nv; q++) for (int l = 0; l < NL; l++) { int i = l * N + n->via[q]; if (Occ[VK][i] > (mode ? 1 : 0)) { c++; if (mode) Hist[i] += 0.5f; } }
    return c;
}

// --- вирівнювання: шлях між сталими точками замінюємо найпростішою ламаною з відрізків під 0, 45 і 90 градусів
static int tidyOn = 0;
static int dirof(int dx, int dy) { static const int D[3][3] = {{5, 4, 3}, {6, -1, 2}, {7, 0, 1}}; return D[(dx > 0) - (dx < 0) + 1][(dy > 0) - (dy < 0) + 1]; }
static float bend(int a, int b) { static const float B[5] = {0, 3, 9, 40, 80}; if (a < 0 || b < 0) return 0; int d = abs(a - b); if (d > 4) d = 8 - d; return B[d]; }
static float cellc(Net *n, int i) {               // ціна клітинки або -1, якщо сюди не можна
    if (Keep[i]) return -1; int k = klass(n, i); if (k < 0 || Occ[k][i]) return -1;
    int c = i % N; if (edged(c % NX * G, c / NX * G) < EDGE + HW[k]) return -1;
    return k < n->k ? 1.6f : 1.0f;
}
static int run(int *o, int m, int dx, int dy, int len) { for (int q = 0; q < len; q++, m++) o[m] = o[m - 1] + dy * NX + dx; return m; }
// ламана a -> b на одному шарі: t = 0 пряма-діагональ-пряма, t = 1 діагональ-пряма-діагональ; s - частка першої ділянки
static int link8(int a, int b, int t, int s, int S, int *o) {
    int ca = a % N, cb = b % N, dx = cb % NX - ca % NX, dy = cb / NX - ca / NX, ax = abs(dx), ay = abs(dy);
    int sx = (dx > 0) - (dx < 0), sy = (dy > 0) - (dy < 0), g = ax < ay ? ax : ay, r = ax + ay - 2 * g, ux = ax > ay ? sx : 0, uy = ax > ay ? 0 : sy;
    int m = 1; o[0] = a;
    if (!t) { int p = r * s / S; m = run(o, m, ux, uy, p); m = run(o, m, sx, sy, g); m = run(o, m, ux, uy, r - p); }
    else { int p = g * s / S; m = run(o, m, sx, sy, p); m = run(o, m, ux, uy, r); m = run(o, m, sx, sy, g - p); }
    return m;
}
static int stepdir(int a, int b) { int ca = a % N, cb = b % N; return dirof(cb % NX - ca % NX, cb / NX - ca / NX); }
static float pathc(Net *n, int *p, int m, int din, int dout) {
    float s = 0; int d = din;
    for (int q = 1; q < m; q++) { float c = cellc(n, p[q]); if (c < 0) return -1; int e = stepdir(p[q - 1], p[q]); s += c * (e & 1 ? 1.4143f : 1) + bend(d, e); d = e; }
    return s + bend(d, dout);
}
static int straighten(Net *n, int *p, int m) {
    static int *o = 0, *best = 0; if (!o) { o = malloc(N * 4); best = malloc(N * 4); }
    for (int pass = 0; pass < 12; pass++) {
        int changed = 0;
        for (int i = 0; i < m - 1; i++) {
            if (i && i % 8 && stepdir(p[i - 1], p[i]) == stepdir(p[i], p[i + 1])) continue;
            for (int j = m - 1; j > i + 1; j--) {
                if (j < m - 1 && j % 8 && stepdir(p[j - 1], p[j]) == stepdir(p[j], p[j + 1])) continue;
                int din = i ? stepdir(p[i - 1], p[i]) : -1, dout = j < m - 1 ? stepdir(p[j], p[j + 1]) : -1, bm = 0;
                float c0 = pathc(n, p + i, j - i + 1, din, dout), bc = c0 < 0 ? 1e9f : c0 - 0.01f;
                for (int t = 0; t < 2; t++) for (int s = 0; s <= 8; s++) {
                    int k = link8(p[i], p[j], t, s, 8, o); float c = pathc(n, o, k, din, dout);
                    if (c >= 0 && c < bc) { bc = c; bm = k; memcpy(best, o, k * 4); } }
                if (bm) { memmove(p + i + bm, p + j + 1, (m - j - 1) * 4); memcpy(p + i, best, bm * 4); m += bm - (j - i + 1); changed = 1; break; }
            }
        }
        if (!changed) break;
    }
    return m;
}
static void tidy(Net *n) {
    static int *J = 0, *p = 0; if (!J) { J = calloc(N * NL, 4); p = malloc(N * NL * 4); }
    memset(J, 0, N * NL * 4);
    for (int q = 0; q < n->np; q++) if (n->path[q] >= 0 && (!q || n->path[q - 1] < 0 || n->path[q + 1] < 0)) J[n->path[q] >> 3]++;
    for (int q = 0; q < n->nv; q++) for (int l = 0; l < NL; l++) J[l * N + n->via[q]] += 1000;
    int *old = n->path, np = n->np; n->path = 0; n->np = n->cap = 0;
    static unsigned char *Cnt = 0; if (!Cnt) Cnt = malloc(N * NL); memset(Cnt, 0, N * NL);
    for (int q = 0; q < np; q++) if (old[q] >= 0) Cnt[old[q] >> 3]++;
    for (int q = 0; q < np; ) {
        if (old[q] < 0) { q++; continue; }
        int e = q; while (e + 1 < np && old[e + 1] >= 0 && (old[e + 1] >> 3) / N == (old[q] >> 3) / N) { e++; if (J[old[e] >> 3]) break; }
        int m = 0; static int *x = 0; if (!x) x = malloc(N * 4);
        for (int end = 0; end < 2; end++) {               // кінець у площадці ведемо в її середину
            if (end) for (int k = q; k <= e; k++) p[m++] = old[k] >> 3;
            int i = old[end ? e : q] >> 3; if (Cnt[i] != 1 || J[i] >= 1000) continue;
            for (int s = 0; s < n->ns; s++) { Shape *h = &S[n->sh[s]]; int in = 0; if (!(h->mask >> (i / N) & 1)) continue;
                for (int c = 0; c < h->nc; c++) if (h->cell[c] == i % N) { in = 1; break; } if (!in) continue;
                int cx = (int)((h->x1 + h->x2) / 2 / G + .5), cy = (int)((h->y1 + h->y2) / 2 / G + .5), g = ID(i / N, cx, cy);
                if (g == i || polyd(h, cx * G, cy * G) > -0.05) break;
                int k = link8(i, g, 0, 8, 8, x); if (pathc(n, x, k, -1, -1) < 0) break;
                if (end) for (int c = 1; c < k; c++) p[m++] = x[c]; else for (int c = k - 1; c > 0; c--) p[m++] = x[c];
                break; }
        }
        m = straighten(n, p, m);
        for (int k = 0; k < m; k++) { int c = klass(n, p[k]); addpath(n, p[k] << 3 | (c < 0 ? n->kn : c)); }
        addpath(n, -1);
        q = e == q ? q + 1 : (e + 1 < np && old[e + 1] >= 0 && (old[e + 1] >> 3) / N == (old[e] >> 3) / N) ? e : e + 1;
    }
    free(old);
}
static int cmp(const void *a, const void *b) { const Net *x = a, *y = b; return x->ord != y->ord ? x->ord - y->ord : x->id - y->id; }

int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "r"); char w[32]; int iters = 40; int cs = 0, cm = 0;
    typedef struct { int m; double a, b, c, d; } KP; KP *kp = 0; int nk = 0;
    while (fscanf(f, "%31s", w) == 1) {
        if (!strcmp(w, "board")) { if (fscanf(f, "%lf %lf %lf %lf", &BW, &BH, &CLR, &EDGE) != 4) return 2; }
        else if (!strcmp(w, "circle")) { if (fscanf(f, "%lf %lf %lf", &CX, &CY, &CR) != 3) return 2; }
        else if (!strcmp(w, "shape")) {
            if (nS == cs) S = realloc(S, (cs = cs ? cs * 2 : 512) * sizeof(Shape));
            Shape *s = &S[nS++]; memset(s, 0, sizeof *s); s->x1 = s->y1 = 1e9; s->x2 = s->y2 = -1e9;
            if (fscanf(f, "%d %d %d %d", &s->net, &s->mask, &s->th, &s->n) != 4) return 2;
            s->p = malloc(s->n * 16);
            for (int i = 0; i < s->n; i++) { if (fscanf(f, "%lf %lf", &s->p[2*i], &s->p[2*i+1]) != 2) return 2;
                s->x1 = fmin(s->x1, s->p[2*i]); s->x2 = fmax(s->x2, s->p[2*i]); s->y1 = fmin(s->y1, s->p[2*i+1]); s->y2 = fmax(s->y2, s->p[2*i+1]); } }
        else if (!strcmp(w, "keep")) { kp = realloc(kp, ++nk * sizeof(KP)); KP *k = &kp[nk-1]; if (fscanf(f, "%d %lf %lf %lf %lf", &k->m, &k->a, &k->b, &k->c, &k->d) != 5) return 2; }
        else if (!strcmp(w, "net")) {
            if (nM == cm) M = realloc(M, (cm = cm ? cm * 2 : 128) * sizeof(Net));
            Net *n = &M[nM++]; memset(n, 0, sizeof *n); double a, b;
            if (fscanf(f, "%d %lf %lf %d %d", &n->id, &a, &b, &n->plane, &n->ord) != 5) return 2;
            for (int k = 0; k < NK; k++) { if (HW[k] <= a + 1e-6) n->kn = k; if (HW[k] <= b + 1e-6) n->k = k; } }
        else if (!strcmp(w, "tidy")) { if (fscanf(f, "%d", &tidyOn) != 1) return 2; }
        else if (!strcmp(w, "cost")) { if (fscanf(f, "%lf %lf %lf", &VC, &VG, &TOP) != 3) return 2; }
        else if (!strcmp(w, "iters")) { if (fscanf(f, "%d", &iters) != 1) return 2; }
    }
    fclose(f);
    NX = (int)floor(BW / G + 1e-6) + 1; NY = (int)floor(BH / G + 1e-6) + 1; N = NX * NY;
    fields();
    OwnV = calloc(N, 4); Keep = calloc(N * NL, 1); Neck = calloc(N * NL, 1); Hist = calloc(N * NL, 4); Mark = calloc(N * NL, 4);
    for (int k = 0; k <= NK; k++) Occ[k] = calloc(N * NL, 2);
    Dst = malloc(N * NL * 4); Prev = malloc(N * NL * 4); Stamp = calloc(N * NL, 4); Goal = calloc(N * NL, 4);
    for (int q = 0; q < nk; q++) for (int y = 0; y < NY; y++) for (int x = 0; x < NX; x++)
        if (x*G >= kp[q].a && x*G <= kp[q].c && y*G >= kp[q].b && y*G <= kp[q].d) for (int l = 0; l < NL; l++) if (kp[q].m >> l & 1) Keep[ID(l,x,y)] = 1;
    qsort(M, nM, sizeof(Net), cmp);
    for (int m = 0; m < nM; m++) { Net *n = &M[m]; for (int s = 0; s < nS; s++) if (S[s].net == n->id) { n->sh = realloc(n->sh, (n->ns + 1) * 4); n->sh[n->ns++] = s; } }
    int bestBad = 1 << 30;
    for (int it = 0; it < iters; it++) {
        int rer = 0;
        for (int m = 0; m < nM; m++) { Net *n = &M[m]; if (n->ns < 2 && !n->plane) continue;
            if (n->done) { if (!clean(n, 1)) continue; stamp(n, -1); }
            route(n);
            stamp(n, 1); n->done = 1; rer++; }
        int bad = 0, fail = 0; for (int m = 0; m < nM; m++) { if (!M[m].done) continue; if (clean(&M[m], 1)) bad++; fail += M[m].fail; }
        fprintf(stderr, "iter %d: rerouted %d, conflicting nets %d, unreachable %d\n", it, rer, bad, fail);
        if (bad < bestBad) bestBad = bad;
        if (!bad) break;
        pres = fmin(pres * 1.35, 60);
    }
    for (int it = 0; it < 3 && tidyOn; it++) for (int m = 0; m < nM; m++) if (M[m].done && !clean(&M[m], 1)) { stamp(&M[m], -1); tidy(&M[m]); stamp(&M[m], 1); }
    FILE *o = fopen(argv[2], "w");
    for (int m = 0; m < nM; m++) { Net *n = &M[m]; if (!n->done) continue;
        if (n->fail) fprintf(o, "fail %d %d\n", n->id, n->fail);
        if (clean(n, 1)) fprintf(o, "conflict %d\n", n->id);
        for (int q = 0; q < n->nv; q++) fprintf(o, "via %d %.2f %.2f\n", n->id, n->via[q] % NX * G, n->via[q] / NX * G);
        int q = 0;
        while (q < n->np) { if (n->path[q] < 0) { q++; continue; }
            int e = q; while (e + 1 < n->np && n->path[e + 1] >= 0) e++;
            int a = q;
            while (a < e) {
                int ia = n->path[a] >> 3, ib = n->path[a + 1] >> 3;
                if (ia / N != ib / N) { a++; continue; }
                int dx = ib % N % NX - ia % N % NX, dy = ib % N / NX - ia % N / NX;
                int ka = n->path[a] & 7, kb = n->path[a + 1] & 7, kk = ka < kb ? ka : kb, b = a + 1;
                while (b < e) { int i1 = n->path[b] >> 3, i2 = n->path[b + 1] >> 3; if (i1 / N != i2 / N) break;
                    int k1 = n->path[b] & 7, k2 = n->path[b + 1] & 7, kz = k1 < k2 ? k1 : k2;
                    if (i2 % N % NX - i1 % N % NX != dx || i2 % N / NX - i1 % N / NX != dy || kz != kk) break; b++; }
                int c1 = ia % N, c2 = (n->path[b] >> 3) % N;
                fprintf(o, "seg %d %d %.2f %.2f %.2f %.2f %.3f\n", n->id, ia / N, c1 % NX * G, c1 / NX * G, c2 % NX * G, c2 / NX * G, 2 * HW[kk]);
                a = b; }
            q = e + 1; }
    }
    fclose(o); return 0;
}
