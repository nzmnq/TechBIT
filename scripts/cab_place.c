// Розкладач дрібних деталей для плат кабінного пристрою (TechBIT v2): круглих і прямокутної.
// Імітація відпалу: деталі рухаються, повертаються, міняються місцями й переходять на інший бік плати.
// Ціна = накладення корпусів + вихід за коло + довжина кіл + довжина «пружин» (конденсатор біля свого виводу).
// Вхід пише й вихід читає gen_cab_round_v2_pcb.py (і gen_cab_screen_v2_pcb.py через нього).
//
// Вхід:  circle R або box x1 y1 x2 y2 | seed S moves M | net id w | item id fixed nvar x y var
//        var nrect npad, далі rect mask x1 y1 x2 y2 ..., pad net x y ...     (після кожного item - nvar блоків)
//        spring item pad item pad w
// Маски: 1 верх, 2 низ, 4 і 8 - місця, куди не можна високі деталі згори чи знизу.
// Вихід: item id var x y
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
typedef struct { int m; float a, b, c, d; } Rc;
typedef struct { int net; float x, y; } Pd;
typedef struct { int nr, np; Rc *r; Pd *p; float x1, y1, x2, y2; } Var;
typedef struct { int fixed, nv, v; float x, y; Var *var; int *nets, nn; int *spr, ns; } It;
typedef struct { int a, pa, b, pb; float w; } Sp;
static It *I; static int nI; static Sp *Sg; static int nS; static float NW[2048]; static int nN;
static int **NI, *NIn; static float R = 24.5, X1, Y1, X2, Y2; static int box; static double WO = 1;
static unsigned long long s0 = 88172645463325252ULL;
static inline double rnd(void) { s0 ^= s0 << 13; s0 ^= s0 >> 7; s0 ^= s0 << 17; return (s0 >> 11) * (1.0 / 9007199254740992.0); }
static double pairo(It *a, It *b) {
    Var *u = &a->var[a->v], *v = &b->var[b->v]; float dx = b->x - a->x, dy = b->y - a->y; double s = 0;
    if (u->x2 <= v->x1 + dx || v->x2 + dx <= u->x1 || u->y2 <= v->y1 + dy || v->y2 + dy <= u->y1) return 0;
    for (int i = 0; i < u->nr; i++) for (int j = 0; j < v->nr; j++) if (u->r[i].m & v->r[j].m) {
        Rc *p = &u->r[i], *q = &v->r[j];
        float ox = fminf(p->c, q->c + dx) - fmaxf(p->a, q->a + dx), oy = fminf(p->d, q->d + dy) - fmaxf(p->b, q->b + dy);
        if (ox > 0.005f && oy > 0.005f) s += ox * oy + 1.2 * fminf(ox, oy) + 0.15; }
    return s;
}
static double outc(It *a) {
    if (a->fixed) return 0;
    Var *u = &a->var[a->v]; double s = 0;
    for (int i = 0; i < u->nr; i++) { Rc *p = &u->r[i]; if (!(p->m & 3)) continue;
        for (int k = 0; k < 4; k++) { double px = a->x + (k & 1 ? p->a : p->c), py = a->y + (k & 2 ? p->b : p->d);
            double r = box ? fmax(fmax(X1 - px, px - X2), fmax(Y1 - py, py - Y2)) : hypot(px, py) - R; if (r > 0) s += 4 * r + 0.2; } }
    return s;
}
static double body(int i, int skip) { double s = outc(&I[i]); for (int j = 0; j < nI; j++) if (j != i && j != skip) s += pairo(&I[i], &I[j]); return s; }
static double netc(int n) {
    float x1 = 1e9, x2 = -1e9, y1 = 1e9, y2 = -1e9;
    for (int k = 0; k < NIn[n]; k++) { It *a = &I[NI[n][k]]; Var *u = &a->var[a->v];
        for (int q = 0; q < u->np; q++) if (u->p[q].net == n) { float x = a->x + u->p[q].x, y = a->y + u->p[q].y;
            if (x < x1) x1 = x; if (x > x2) x2 = x; if (y < y1) y1 = y; if (y > y2) y2 = y; } }
    return NW[n] * ((x2 - x1) + (y2 - y1));
}
static double sprc(int k) { Sp *s = &Sg[k]; It *a = &I[s->a], *b = &I[s->b]; Pd *p = &a->var[a->v].p[s->pa], *q = &b->var[b->v].p[s->pb];
    double d = hypot(a->x + p->x - b->x - q->x, a->y + p->y - b->y - q->y); return s->w * (d + 0.06 * d * d); }
static int Mk[2048], mk;
static double wire(int i, int j) {
    double s = 0; mk++;
    for (int t = 0; t < 2; t++) { int z = t ? j : i; if (z < 0) continue; for (int k = 0; k < I[z].nn; k++) { int n = I[z].nets[k]; if (Mk[n] != mk) { Mk[n] = mk; s += netc(n); } }
        for (int k = 0; k < I[z].ns; k++) { int q = I[z].spr[k]; if (t && (Sg[q].a == i || Sg[q].b == i)) continue; s += sprc(q); } }
    return s;
}
int main(int c, char **v) {
    FILE *f = fopen(v[1], "r"); char w[16]; double moves = 2e7; long seed = 1; static It store[512]; I = store; Sg = malloc(sizeof(Sp) * 4096);
    while (fscanf(f, "%15s", w) == 1) {
        if (!strcmp(w, "circle")) { if (fscanf(f, "%f", &R) != 1) return 2; }
        else if (!strcmp(w, "box")) { box = 1; if (fscanf(f, "%f %f %f %f", &X1, &Y1, &X2, &Y2) != 4) return 2; }
        else if (!strcmp(w, "seed")) { if (fscanf(f, "%ld %15s %lf", &seed, w, &moves) != 3) return 2; }
        else if (!strcmp(w, "net")) { int n; float a; if (fscanf(f, "%d %f", &n, &a) != 2) return 2; NW[n] = a; if (n >= nN) nN = n + 1; }
        else if (!strcmp(w, "spring")) { Sp *s = &Sg[nS++]; if (fscanf(f, "%d %d %d %d %f", &s->a, &s->pa, &s->b, &s->pb, &s->w) != 5) return 2; }
        else if (!strcmp(w, "item")) { int id; It *a; if (fscanf(f, "%d", &id) != 1) return 2; a = &I[id]; if (id >= nI) nI = id + 1;
            if (fscanf(f, "%d %d %f %f %d", &a->fixed, &a->nv, &a->x, &a->y, &a->v) != 5) return 2; a->var = calloc(a->nv, sizeof(Var));
            for (int k = 0; k < a->nv; k++) { Var *u = &a->var[k]; if (fscanf(f, " var %d %d", &u->nr, &u->np) != 2) return 2; u->r = malloc(u->nr * sizeof(Rc)); u->p = malloc((u->np + 1) * sizeof(Pd)); u->x1 = u->y1 = 1e9; u->x2 = u->y2 = -1e9;
                for (int q = 0; q < u->nr; q++) { Rc *r = &u->r[q]; if (fscanf(f, " rect %d %f %f %f %f", &r->m, &r->a, &r->b, &r->c, &r->d) != 5) return 2; u->x1 = fminf(u->x1, r->a); u->y1 = fminf(u->y1, r->b); u->x2 = fmaxf(u->x2, r->c); u->y2 = fmaxf(u->y2, r->d); }
                for (int q = 0; q < u->np; q++) if (fscanf(f, " pad %d %f %f", &u->p[q].net, &u->p[q].x, &u->p[q].y) != 3) return 2; } }
    }
    for (long k = 0; k < seed * 7919 % 100000 + 10; k++) rnd();
    NI = calloc(nN + 1, sizeof(int *)); NIn = calloc(nN + 1, 4);
    for (int i = 0; i < nI; i++) { It *a = &I[i]; a->nets = malloc(512 * 4); a->spr = malloc(256 * 4);
        for (int q = 0; q < a->var[0].np; q++) { int n = a->var[0].p[q].net; if (n < 0 || NW[n] <= 0) continue; int h = 0; for (int k = 0; k < a->nn; k++) if (a->nets[k] == n) h = 1; if (h) continue; a->nets[a->nn++] = n; NI[n] = realloc(NI[n], (NIn[n] + 1) * 4); NI[n][NIn[n]++] = i; }
        for (int k = 0; k < nS; k++) if (Sg[k].a == i || Sg[k].b == i) a->spr[a->ns++] = k; }
    int mv[512], nm = 0; for (int i = 0; i < nI; i++) if (!I[i].fixed) { mv[nm++] = i; if (I[i].x > 900) { double r = R * 0.8 * sqrt(rnd()), t = rnd() * 6.2832; I[i].x = box ? X1 + (X2 - X1) * rnd() : r * cos(t); I[i].y = box ? Y1 + (Y2 - Y1) * rnd() : r * sin(t); I[i].v = rnd() * I[i].nv; } }
    double T0 = 60, T1 = 0.03;
    for (double m = 0; m < moves; m++) {
        double t = m / moves, T = T0 * pow(T1 / T0, t); WO = 2 + 200 * t * t; double step = 0.15 + 16 * pow(1 - t, 2.2);
        int i = mv[(int)(rnd() * nm)], j = -1; It *a = &I[i]; float ox = a->x, oy = a->y; int ov = a->v; double u = rnd();
        It *b = 0; float bx = 0, by = 0; if (u < 0.12) { j = mv[(int)(rnd() * nm)]; if (j == i) continue; b = &I[j]; bx = b->x; by = b->y; }
        double c0 = WO * (body(i, -1) + (j >= 0 ? body(j, i) : 0)) + wire(i, j);
        if (b) { a->x = bx; a->y = by; b->x = ox; b->y = oy; }
        else if (u < 0.3 && a->nv > 1) { a->v = rnd() * a->nv; a->x += (rnd() - .5) * step * .3; a->y += (rnd() - .5) * step * .3; }
        else { double q = rnd(); if (q < .75) a->x += (rnd() - .5) * 2 * step; if (q > .25) a->y += (rnd() - .5) * 2 * step; }
        a->x = roundf(a->x * 20) / 20; a->y = roundf(a->y * 20) / 20;
        double c1 = WO * (body(i, -1) + (j >= 0 ? body(j, i) : 0)) + wire(i, j);
        if (c1 > c0 && rnd() >= exp((c0 - c1) / T)) { a->x = ox; a->y = oy; a->v = ov; if (b) { b->x = bx; b->y = by; } }
    }
    double O = 0, W = 0; for (int i = 0; i < nI; i++) { O += outc(&I[i]); for (int j = i + 1; j < nI; j++) O += pairo(&I[i], &I[j]); }
    for (int n = 0; n < nN; n++) if (NIn[n] > 1 && NW[n] > 0) W += netc(n); for (int k = 0; k < nS; k++) W += sprc(k);
    printf("cost %.3f %.2f\n", O, W);
    for (int i = 0; i < nI; i++) printf("item %d %d %.3f %.3f\n", i, I[i].v, I[i].x, I[i].y);
    return 0;
}
