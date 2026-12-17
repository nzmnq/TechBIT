// Опір міді кола між двома групами площадок: сітка 0,1 мм, метод спряжених градієнтів.
// Вхід (stdin):  W H I ;  poly layer rs n x y ... ;  src layer n x y ... ;  dst layer n x y ... ;  via x y ;  end
// Вихід: опір, мОм; спад, мВ; найбільший струм через один перехід, А; найбільша густина струму, А/мм ширини
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define G 0.1
#define NL 3
#define RVIA 1.3                    // мОм між сусідніми сигнальними шарами, отвір 0,3 мм, мідь 20 мкм
static int in(const double *p, int n, double x, double y) { int c = 0; for (int i = 0, j = n-1; i < n; j = i++) if (((p[2*i+1] > y) != (p[2*j+1] > y)) && x < (p[2*j]-p[2*i])*(y-p[2*i+1])/(p[2*j+1]-p[2*i+1])+p[2*i]) c = !c; return c; }
int main(void) {
    double W, H, I; char w[16]; if (scanf("%lf %lf %lf", &W, &H, &I) != 3) return 2;
    int NX = W/G+2, NY = H/G+2, N = NX*NY, T = N*NL; float *rs = calloc(T, 4); char *t = calloc(T, 1); int *via = malloc(4*100000), nv = 0;
    while (scanf("%15s", w) == 1 && strcmp(w, "end")) {
        if (!strcmp(w, "via")) { double x, y; if (scanf("%lf %lf", &x, &y) != 2) return 2; via[nv++] = (int)(y/G+.5)*NX+(int)(x/G+.5); continue; }
        int l, n; double r = 0; if (scanf("%d", &l) != 1) return 2; if (w[0]=='p' && scanf("%lf", &r) != 1) return 2; if (scanf("%d", &n) != 1) return 2;
        double *p = malloc(16*n), x1=1e9,x2=-1e9,y1=1e9,y2=-1e9; for (int i = 0; i < n; i++) { if (scanf("%lf %lf", p+2*i, p+2*i+1) != 2) return 2; x1=fmin(x1,p[2*i]);x2=fmax(x2,p[2*i]);y1=fmin(y1,p[2*i+1]);y2=fmax(y2,p[2*i+1]); }
        for (int y = fmax(0,y1/G); y <= fmin(NY-1,y2/G+1); y++) for (int x = fmax(0,x1/G); x <= fmin(NX-1,x2/G+1); x++) if (in(p, n, x*G+1e-4, y*G+1e-4)) { int i = l*N+y*NX+x; if (w[0]=='p') rs[i] = r; else t[i] = w[0]=='s' ? 1 : 2; }
        free(p);
    }
    for (int i = 0; i < T; i++) if (t[i] && !rs[i]) rs[i] = 0.5;
    // лише клітинки, досяжні від джерела
    char *ok = calloc(T,1); int *q = malloc(4*T), a = 0, b = 0; char *isv = calloc(N,1); for (int i = 0; i < nv; i++) isv[via[i]] = 1;
    for (int i = 0; i < T; i++) if (t[i]==1) { ok[i] = 1; q[b++] = i; }
    int D[4] = {1,-1,NX,-NX};
    while (a < b) { int i = q[a++]; for (int d = 0; d < 4; d++) { int j = i+D[d]; if (j<0||j>=T||j/N!=i/N||ok[j]||!rs[j]) continue; ok[j]=1; q[b++]=j; } if (isv[i%N]) for (int l = 0; l < NL; l++) { int j = l*N+i%N; if (!ok[j] && rs[j]) { ok[j]=1; q[b++]=j; } } }
    int sink = 0; for (int i = 0; i < T; i++) if (t[i]==2 && ok[i]) sink = 1; if (!sink) { printf("NOT CONNECTED\n"); return 1; }
    double *x = calloc(T,8), *r = calloc(T,8), *p = calloc(T,8), *Ap = calloc(T,8), *dg = calloc(T,8);
    #define FREE(i) (ok[i] && !t[i])
    #define EDGE(i,j) (1.0/((rs[i]+rs[j])/2))
    for (int i = 0; i < T; i++) if (t[i]==1) x[i] = 1;
    #define LAP(V,O) for (int i = 0; i < T; i++) { if (!FREE(i)) { O[i] = 0; continue; } double s = 0; for (int d = 0; d < 4; d++) { int j = i+D[d]; if (j>=0&&j<T&&j/N==i/N&&ok[j]) s += EDGE(i,j)*(V[i]-V[j]); } if (isv[i%N]) { int l = i/N; if (l>0 && ok[i-N]) s += (V[i]-V[i-N])/RVIA; if (l<NL-1 && ok[i+N]) s += (V[i]-V[i+N])/RVIA; } O[i] = s; }
    LAP(x, Ap) double rz = 0;
    for (int i = 0; i < T; i++) if (FREE(i)) { double s = 1e-12; for (int d = 0; d < 4; d++) { int j = i+D[d]; if (j>=0&&j<T&&j/N==i/N&&ok[j]) s += EDGE(i,j); } if (isv[i%N]) s += 2/RVIA; dg[i]=s; r[i] = -Ap[i]; p[i] = r[i]/s; rz += r[i]*p[i]; }
    double rz0 = rz; for (int it = 0; it < 20000 && rz > rz0*1e-12; it++) { LAP(p, Ap) double pa = 0; for (int i = 0; i < T; i++) pa += p[i]*Ap[i]; double al = rz/pa, nz = 0; for (int i = 0; i < T; i++) if (FREE(i)) { x[i] += al*p[i]; r[i] -= al*Ap[i]; nz += r[i]*r[i]/dg[i]; } double be = nz/rz; rz = nz; for (int i = 0; i < T; i++) if (FREE(i)) p[i] = r[i]/dg[i]+be*p[i]; }
    double cur = 0; for (int i = 0; i < T; i++) if (t[i]==1) for (int d = 0; d < 4; d++) { int j = i+D[d]; if (j>=0&&j<T&&j/N==i/N&&ok[j]&&t[j]!=1) cur += EDGE(i,j)*(x[i]-x[j]); }
    for (int k = 0; k < nv; k++) for (int l = 0; l < NL-1; l++) { int i = l*N+via[k], j = i+N; if (ok[i]&&ok[j]&&(t[i]==1)!=(t[j]==1)) cur += fabs(x[i]-x[j])/RVIA; }
    double R = 1/cur, sc = I*R, mv = 0, md = 0; int mvx = 0, mdx = 0;
    for (int k = 0; k < nv; k++) for (int l = 0; l < NL-1; l++) { int i = l*N+via[k], j = i+N; if (ok[i]&&ok[j]) { double c = fabs(x[i]-x[j])/RVIA*sc; if (c > mv) mv = c, mvx = i%N; } }
    for (int i = 0; i < T; i++) if (FREE(i)) { double cx=0, cy=0; int j=i+1; if (ok[j]&&j/N==i/N) cx=EDGE(i,j)*(x[i]-x[j])*sc; j=i+NX; if (j<T&&ok[j]&&j/N==i/N) cy=EDGE(i,j)*(x[i]-x[j])*sc; int nb=0; for (int d=0;d<4;d++){int k=i+D[d]; if(k>=0&&k<T&&t[k])nb=1;} double c = hypot(cx,cy)/G*(i/N==1?2:1); if (!nb && !isv[i%N] && c > md) md = c, mdx = i; }
    printf("R=%.1f mOhm  drop=%.0f mV @%.1f A  max via %.2f A at (%.1f,%.1f)  max density %.1f A/mm at L%d (%.1f,%.1f)\n", R, I*R, I, mv, mvx%NX*G, mvx/NX*G, md, mdx/N, mdx%N%NX*G, mdx%N/NX*G);
    return 0;
}
