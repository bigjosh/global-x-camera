"""Route the ESP32-P4 beta board: a grid maze router on KiCad's pcbnew module.

No external autorouter can be installed in the build environment, so the board is routed here. The method is
a plain one, chosen to be dependable rather than clever:

- Everything comes from the board file and its project: outline and openings, pads with their exact shapes,
  existing tracks and vias (kept), zones, rule areas, net classes and the design rules. Nothing about this
  board is written into the script.
- Each copper object is turned into a distance function. For each track width in use ("kind") a map per layer
  counts, at every grid point, the foreign objects closer than clearance plus half the track width. A track
  centre line may only pass through points whose count is zero once the net's own objects are taken out, so
  what is routed is clean by construction. Vias have a map of their own that covers all four layers.
- An A* search with bend costs walks those maps: 45 degree steps, no acute turns, vias to the second layer,
  the back only as straight horizontal runs and only when nothing else works.
- Order: differential pairs (as a coupled pair from one centre line, lengths matched with a small bump), the
  RF net, a via beside every ground and 3V3 pad (the planes do the rest), the other supply nets as wide
  trees, then the signals from short to long. A net that cannot be routed pushes through the routed nets in
  its way, those are ripped up and routed again, with a history cost on the contested ground and a bound on
  how often any net may be ripped.
- Afterwards the zones are refilled, the board is saved, kicad-cli runs the design-rule check, and nets named
  in a violation are routed again with a larger margin. Whatever remains is reported, by type and place.

The search runs in a small C routine compiled on first use (gcc or cc); without a compiler the same search
runs in Python, far slower. Both give the same routes.

Run:  python3 tools/route_p4.py [--board hardware/beta/p4/gxb.kicad_pcb] [--out path] [--grid 0.05]
      [--stages pairs,rf,fanout,power,signals] [--time-limit 900] [--restart] [--no-drc]

By default the board is routed in place; a copy of the unrouted board is first saved beside it as
gxb.unrouted.kicad_pcb, and the report is written beside it as gxb.route-report.json.
"""
import argparse
import ctypes
import hashlib
import heapq
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pcbnew

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BOARD = ROOT / 'hardware/beta/p4/gxb.kicad_pcb'

# Costs, in units of 1/100 of a grid step on the front layer.
STEP, DIAG = 100, 141
BEND45, BEND90 = 150, 1500            # a right-angle bend is legal but two 45 degree bends are preferred
INNER_COST, BACK_COST = 250, 600      # per cent of the front layer's step cost
VIA_MM = 3.0                          # a via costs as much as this length of front track
NECK_COST = 60                        # extra per step at the necked-down width
SOFT_MM = 4.0                         # pushing through a routed net costs about this much per crossing
NEW_VIA_MM = 1.0                      # a pad shares a neighbour's plane via if that saves a via within this distance
MAX_RIPS = 4                          # times a net may be ripped up before it becomes immovable
NECK_REACH = 1.5                      # mm from a pad within which a signal track may neck down
FANOUT_REACH = (2.5, 5.0)             # search windows for a plane via beside a pad, mm
PAIR_SKEW = 0.10                      # mm; pairs further apart than this get a bump on the short side

KERNEL_C = r'''
#include <stdlib.h>
#include <limits.h>
typedef struct { int f, g; long s; } HE;
static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static const int DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};
static HE *heap; static long hn, hcap;
static int hpush(int f, int g, long s) {
    if (hn == hcap) { hcap = hcap ? hcap * 2 : 1 << 16; heap = realloc(heap, hcap * sizeof(HE)); if (!heap) return 0; }
    long i = hn++;
    while (i > 0) { long p = (i - 1) / 2; if (heap[p].f < f || (heap[p].f == f && heap[p].g >= g)) break; heap[i] = heap[p]; i = p; }
    heap[i].f = f; heap[i].g = g; heap[i].s = s; return 1;
}
static HE hpop(void) {
    HE top = heap[0], last = heap[--hn]; long i = 0;
    for (;;) { long c = 2 * i + 1; if (c >= hn) break;
        if (c + 1 < hn && (heap[c + 1].f < heap[c].f || (heap[c + 1].f == heap[c].f && heap[c + 1].g > heap[c].g))) c++;
        if (last.f < heap[c].f || (last.f == heap[c].f && last.g >= heap[c].g)) break; heap[i] = heap[c]; i = c; }
    heap[i] = last; return top;
}
long route_astar(int W, int H, int L, const unsigned char *blk, const unsigned char *viab, const unsigned short *hist,
                 const int *tcost, const unsigned char *tdir, const int *src, int nsrc, int ax, int ay,
                 const int *lcost, const unsigned char *ldirs, int via_cost, int bend45, int bend90, int neck_cost,
                 int soft_cost, int soft_via, int stride, int x0, int y0, int x1, int y1, long max_exp, int hweight,
                 int *out, long max_out, long *stats)
{
    long ww = x1 - x0 + 1, wh = y1 - y0 + 1, plane = (long)W * H;
    long nstate = ww * wh * L * 9, i, nexp = 0, goal = -1, n = 0;
    int *g = malloc(nstate * sizeof(int)); unsigned char *par = malloc(nstate);
    int minl = INT_MAX, l;
    if (!g || !par) { free(g); free(par); return -3; }
    for (i = 0; i < nstate; i++) g[i] = INT_MAX;
    for (l = 0; l < L; l++) if (lcost[l] > 0 && lcost[l] < minl) minl = lcost[l];
    hn = 0;
    for (i = 0; i < nsrc; i++) {
        int sl = src[4 * i], sx = src[4 * i + 1], sy = src[4 * i + 2], sc = src[4 * i + 3];
        if (sx < x0 || sx > x1 || sy < y0 || sy > y1 || lcost[sl] <= 0) continue;
        long s = ((sl * wh + (sy - y0)) * ww + (sx - x0)) * 9 + 8;
        if (sc < g[s]) { g[s] = sc; par[s] = 0x0F; hpush(sc, sc, s); }
    }
    while (hn > 0) {
        HE e = hpop(); long s = e.s; int fin = 0;
        if (s < 0) { s = -1 - s; fin = 1; }
        if (e.g > g[s]) continue;
        if (fin) { goal = s; break; }
        int d = s % 9; long c = s / 9; int x = c % ww + x0; c /= ww; int y = c % wh + y0; l = c / wh;
        long cell = (long)l * plane + (long)y * W + x;
        if (tcost[cell] >= 0 && (d == 8 || !tdir || ((tdir[cell] >> d) & 1))) {
            if (tcost[cell] == 0) { goal = s; break; }
            hpush(e.g + tcost[cell], e.g, -1 - s);
        }
        if (++nexp > max_exp) { n = -2; goto done; }
        int nd;
        for (nd = 0; nd < 8; nd++) {
            int turn = 0, k, cost = 0, bad = 0;
            if (!((ldirs[l] >> nd) & 1)) continue;
            if (d != 8) { turn = nd > d ? nd - d : d - nd; if (turn > 4) turn = 8 - turn; if (turn >= 3 || (turn == 2 && bend90 < 0)) continue; }
            int nx = x + DX[nd] * stride, ny = y + DY[nd] * stride;
            if (nx < x0 || nx > x1 || ny < y0 || ny > y1) continue;
            for (k = 1; k <= stride; k++) {
                long cc = (long)l * plane + (long)(y + DY[nd] * k) * W + (x + DX[nd] * k);
                unsigned char b = blk[cc];
                if (b == 3 || (b == 2 && soft_cost < 0)) { bad = 1; break; }
                if (b == 2) cost += soft_cost; else if (b == 1) cost += neck_cost;
                if (hist) cost += hist[cc];
            }
            if (bad) continue;
            cost += ((nd & 1) ? 141 : 100) * stride * lcost[l] / 100 + (turn == 1 ? bend45 : turn == 2 ? bend90 : 0);
            long ns = ((l * wh + (ny - y0)) * ww + (nx - x0)) * 9 + nd; int ng = e.g + cost;
            if (ng < g[ns]) {
                int dx = nx > ax ? nx - ax : ax - nx, dy = ny > ay ? ny - ay : ay - ny, h = 0;
                if (ax >= 0) h = (int)((long)(100 * (dx > dy ? dx : dy) + 41 * (dx > dy ? dy : dx)) * minl / 100 * hweight / 100);
                g[ns] = ng; par[ns] = (unsigned char)d; if (!hpush(ng + h, ng, ns)) { n = -3; goto done; }
            }
        }
        unsigned char vb = viab[(long)y * W + x];
        if (via_cost >= 0 && vb != 3 && !(vb == 2 && soft_via < 0)) {
            int l2;
            for (l2 = 0; l2 < L; l2++) {
                if (l2 == l || lcost[l2] <= 0) continue;
                unsigned char b = blk[(long)l2 * plane + (long)y * W + x];
                if (b == 3 || (b == 2 && soft_cost < 0)) continue;
                int cost = vb == 1 ? via_cost / 20 : via_cost;
                if (vb == 2) cost += soft_via;
                if (b == 2) cost += soft_cost; else if (b == 1) cost += neck_cost;
                long ns = ((l2 * wh + (y - y0)) * ww + (x - x0)) * 9 + 8; int ng = e.g + cost;
                if (ng < g[ns]) {
                    int dx = x > ax ? x - ax : ax - x, dy = y > ay ? y - ay : ay - y, h = 0;
                    if (ax >= 0) h = (int)((long)(100 * (dx > dy ? dx : dy) + 41 * (dx > dy ? dy : dx)) * minl / 100 * hweight / 100);
                    g[ns] = ng; par[ns] = (unsigned char)(0x10 | (l << 5) | d); if (!hpush(ng + h, ng, ns)) { n = -3; goto done; }
                }
            }
        }
    }
    if (goal >= 0) {
        long s = goal; stats[1] = g[goal];
        for (;;) {
            int d = s % 9; long c = s / 9; int x = c % ww + x0; c /= ww; int y = c % wh + y0; l = c / wh;
            unsigned char p = par[s];
            if (n + 1 > max_out) { n = -1; goto done; }
            out[3 * n] = l; out[3 * n + 1] = x; out[3 * n + 2] = y; n++;
            if ((p & 0x0F) == 15) break;
            if (p & 0x10) { int lf = (p >> 5) & 3; s = ((lf * wh + (y - y0)) * ww + (x - x0)) * 9 + (p & 0x0F); continue; }
            int k;
            for (k = 1; k < stride; k++) {
                if (n + 1 > max_out) { n = -1; goto done; }
                out[3 * n] = l; out[3 * n + 1] = x - DX[d] * k; out[3 * n + 2] = y - DY[d] * k; n++;
            }
            s = ((l * wh + (y - DY[d] * stride - y0)) * ww + (x - DX[d] * stride - x0)) * 9 + (p & 0x0F);
        }
    }
done:
    stats[0] = nexp; free(g); free(par); return n;
}
'''


def load_kernel():
    """The compiled search routine, or None when no C compiler is at hand."""
    tag = hashlib.sha1(KERNEL_C.encode()).hexdigest()[:12]
    lib = Path(tempfile.gettempdir()) / f'route_p4_kernel_{tag}.so'
    if not lib.exists():
        cc = shutil.which('gcc') or shutil.which('cc') or shutil.which('clang')
        if not cc:
            return None
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'kernel.c'
            src.write_text(KERNEL_C)
            built = Path(tmp) / 'kernel.so'
            r = subprocess.run([cc, '-O2', '-shared', '-fPIC', '-o', str(built), str(src)], capture_output=True, text=True)
            if r.returncode != 0:
                print('route_p4: C kernel did not compile, using the Python search:', r.stderr[:300], file=sys.stderr)
                return None
            shutil.copy(built, lib)
    try:
        fn = ctypes.CDLL(str(lib)).route_astar
    except OSError:
        return None
    P = ctypes.c_void_p
    I, LG = ctypes.c_int, ctypes.c_long
    fn.argtypes = [I, I, I, P, P, P, P, P, P, I, I, I, P, P, I, I, I, I, I, I, I, I, I, I, I, LG, I, P, LG, P]
    fn.restype = LG
    return fn


DX = (1, 1, 0, -1, -1, -1, 0, 1)
DY = (0, 1, 1, 1, 0, -1, -1, -1)


def py_astar(W, H, L, blk, viab, hist, tcost, tdir, src, ax, ay, lcost, ldirs, via_cost, bend45, bend90, neck_cost,
             soft_cost, soft_via, stride, x0, y0, x1, y1, max_exp, hweight):
    """The search of KERNEL_C, line for line, for machines without a compiler. Returns (path, expansions, cost)."""
    minl = min(c for c in lcost if c > 0)
    g, par, heap = {}, {}, []
    for sl, sx, sy, sc in src:
        if x0 <= sx <= x1 and y0 <= sy <= y1 and lcost[sl] > 0:
            s = (sl, sx, sy, 8)
            if sc < g.get(s, 1 << 60):
                g[s] = sc
                par[s] = None
                heapq.heappush(heap, (sc, -sc, 0, s))
    nexp, goal = 0, None

    def h(x, y):
        if ax < 0:
            return 0
        dx, dy = abs(x - ax), abs(y - ay)
        return (100 * max(dx, dy) + 41 * min(dx, dy)) * minl // 100 * hweight // 100

    while heap:
        f, ng_, fin, s = heapq.heappop(heap)
        gc = -ng_
        if gc > g[s]:
            continue
        if fin:
            goal = s
            break
        l, x, y, d = s
        t = int(tcost[l, y, x])
        if t >= 0 and (d == 8 or tdir is None or (int(tdir[l, y, x]) >> d) & 1):
            if t == 0:
                goal = s
                break
            heapq.heappush(heap, (gc + t, -gc, 1, s))
        nexp += 1
        if nexp > max_exp:
            return None, nexp, 0
        for nd in range(8):
            if not (ldirs[l] >> nd) & 1:
                continue
            turn = 0
            if d != 8:
                turn = abs(nd - d)
                if turn > 4:
                    turn = 8 - turn
                if turn >= 3 or (turn == 2 and bend90 < 0):
                    continue
            nx, ny = x + DX[nd] * stride, y + DY[nd] * stride
            if nx < x0 or nx > x1 or ny < y0 or ny > y1:
                continue
            cost, bad = 0, False
            for k in range(1, stride + 1):
                cx, cy = x + DX[nd] * k, y + DY[nd] * k
                b = blk[l, cy, cx]
                if b == 3 or (b == 2 and soft_cost < 0):
                    bad = True
                    break
                if b == 2:
                    cost += soft_cost
                elif b == 1:
                    cost += neck_cost
                if hist is not None:
                    cost += int(hist[l, cy, cx])
            if bad:
                continue
            cost += (141 if nd & 1 else 100) * stride * lcost[l] // 100 + (bend45 if turn == 1 else bend90 if turn == 2 else 0)
            ns, ng = (l, nx, ny, nd), gc + cost
            if ng < g.get(ns, 1 << 60):
                g[ns] = ng
                par[ns] = s
                heapq.heappush(heap, (ng + h(nx, ny), -ng, 0, ns))
        vb = viab[y, x]
        if via_cost >= 0 and vb != 3 and not (vb == 2 and soft_via < 0):
            for l2 in range(L):
                if l2 == l or lcost[l2] <= 0:
                    continue
                b = blk[l2, y, x]
                if b == 3 or (b == 2 and soft_cost < 0):
                    continue
                cost = via_cost // 20 if vb == 1 else via_cost
                if vb == 2:
                    cost += soft_via
                if b == 2:
                    cost += soft_cost
                elif b == 1:
                    cost += neck_cost
                ns, ng = (l2, x, y, 8), gc + cost
                if ng < g.get(ns, 1 << 60):
                    g[ns] = ng
                    par[ns] = s
                    heapq.heappush(heap, (ng + h(x, y), -ng, 0, ns))
    if goal is None:
        return None, nexp, 0
    path, s = [], goal
    while s is not None:
        p = par[s]
        path.append(s[:3])
        if p is not None and p[0] == s[0]:
            d = s[3]
            for k in range(1, stride):
                path.append((s[0], s[1] - DX[d] * k, s[2] - DY[d] * k))
        s = p
    return path, nexp, g[goal]


# ---------------------------------------------------------------------------------------------- geometry

class Box:
    """A rectangle with rounded corners, turned by an angle: covers rectangles, circles, ovals and round-rects."""

    def __init__(self, cx, cy, hx, hy, r=0.0, deg=0.0):
        self.cx, self.cy, self.hx, self.hy, self.r = cx, cy, hx, hy, min(r, hx, hy)
        a = math.radians(deg)
        self.c, self.s = math.cos(a), math.sin(a)
        ex = abs(hx * self.c) + abs(hy * self.s)
        ey = abs(hx * self.s) + abs(hy * self.c)
        self.bbox = (cx - ex, cy - ey, cx + ex, cy + ey)

    def dist(self, X, Y):
        dx, dy = X - self.cx, Y - self.cy
        u = np.abs(dx * self.c - dy * self.s) - (self.hx - self.r)        # KiCad turns counter-clockwise with y down
        v = np.abs(dx * self.s + dy * self.c) - (self.hy - self.r)
        d = np.hypot(np.maximum(u, 0), np.maximum(v, 0)) + np.minimum(np.maximum(u, v), 0) - self.r
        return np.maximum(d, 0)


class Seg:
    """A track segment: every point within half the width of the line from (x1, y1) to (x2, y2)."""

    def __init__(self, x1, y1, x2, y2, hw=0.0):
        self.x1, self.y1, self.x2, self.y2, self.hw = x1, y1, x2, y2, hw
        self.bbox = (min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw)

    def dist(self, X, Y):
        vx, vy = self.x2 - self.x1, self.y2 - self.y1
        n = vx * vx + vy * vy
        if n == 0:
            return np.maximum(np.hypot(X - self.x1, Y - self.y1) - self.hw, 0)
        t = np.clip(((X - self.x1) * vx + (Y - self.y1) * vy) / n, 0, 1)
        return np.maximum(np.hypot(X - self.x1 - t * vx, Y - self.y1 - t * vy) - self.hw, 0)

    def pieces(self, limit=1.5):
        """The segment cut into pieces no longer than `limit`, so a long diagonal does not stamp a huge box."""
        length = math.hypot(self.x2 - self.x1, self.y2 - self.y1)
        k = max(1, int(math.ceil(length / limit)))
        if k == 1:
            return [self]
        return [Seg(self.x1 + (self.x2 - self.x1) * i / k, self.y1 + (self.y2 - self.y1) * i / k,
                    self.x1 + (self.x2 - self.x1) * (i + 1) / k, self.y1 + (self.y2 - self.y1) * (i + 1) / k, self.hw) for i in range(k)]


class Poly:
    """A filled polygon with holes (even-odd), or with fill=False only its boundary."""

    def __init__(self, rings, fill=True):
        self.rings = [np.asarray(r, dtype=float) for r in rings if len(r) >= 2]
        self.fill = fill
        pts = np.vstack(self.rings)
        self.bbox = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())

    def edges(self):
        for r in self.rings:
            nxt = np.roll(r, -1, axis=0)
            for a, b in zip(r, nxt):
                yield a[0], a[1], b[0], b[1]

    def inside(self, xs, ys):
        """Even-odd fill at the points (xs[i], ys[j]); xs and ys ascending."""
        cnt = np.zeros((len(ys), len(xs) + 1), dtype=np.int32)
        for xa, ya, xb, yb in self.edges():
            if ya == yb:
                continue
            lo, hi = (ya, yb) if ya < yb else (yb, ya)
            j0, j1 = np.searchsorted(ys, lo, 'left'), np.searchsorted(ys, hi, 'left')
            if j1 <= j0:
                continue
            j = np.arange(j0, j1)
            xi = xa + (ys[j] - ya) * (xb - xa) / (yb - ya)
            np.add.at(cnt, (j, np.searchsorted(xs, xi, 'left')), 1)
        return (np.cumsum(cnt, axis=1)[:, :len(xs)] & 1).astype(bool)

    def near(self, xs, ys, r):
        """Mask of the points within r of the polygon (inside counts when filled)."""
        m = self.inside(xs, ys) if self.fill else np.zeros((len(ys), len(xs)), dtype=bool)
        g = xs[1] - xs[0] if len(xs) > 1 else 1.0
        for xa, ya, xb, yb in self.edges():
            for s in Seg(xa, ya, xb, yb).pieces():
                i0, i1 = np.searchsorted(xs, s.bbox[0] - r, 'left'), np.searchsorted(xs, s.bbox[2] + r, 'right')
                j0, j1 = np.searchsorted(ys, s.bbox[1] - r, 'left'), np.searchsorted(ys, s.bbox[3] + r, 'right')
                if i1 > i0 and j1 > j0:
                    m[j0:j1, i0:i1] |= s.dist(xs[None, i0:i1], ys[j0:j1, None]) < r
        return m

    def dist(self, X, Y):
        """Distance for scattered points (used by the exact checker, not for stamping)."""
        X, Y = np.asarray(X, dtype=float), np.asarray(Y, dtype=float)
        d = np.full(X.shape, np.inf)
        odd = np.zeros(X.shape, dtype=bool)
        for xa, ya, xb, yb in self.edges():
            d = np.minimum(d, Seg(xa, ya, xb, yb).dist(X, Y))
            if ya != yb:
                cross = ((ya <= Y) != (yb <= Y)) & (X < xa + (Y - ya) * (xb - xa) / (yb - ya))
                odd ^= cross
        if self.fill:
            d = np.where(odd, 0.0, d)
        return d


class Ob:
    """One obstacle: a shape on one copper layer, with its net and the clearance its own class asks for."""
    __slots__ = ('shape', 'layer', 'net', 'clr', 'what', 'fixed', 'route', 'alive', 'open', 'ref')

    def __init__(self, shape, layer, net, clr, what, fixed=True, route=None, ref=''):
        self.shape, self.layer, self.net, self.clr, self.what = shape, layer, net, clr, what
        self.fixed, self.route, self.alive, self.open, self.ref = fixed, route, True, False, ref


class Grid:
    """The routing grid: cell (i, j) is at (ox + i g, oy + j g) nanometres."""

    def __init__(self, x0, y0, x1, y1, g_nm, ox_nm, oy_nm):
        self.g = g_nm
        self.ox = ox_nm + ((x0 - ox_nm) // g_nm) * g_nm
        self.oy = oy_nm + ((y0 - oy_nm) // g_nm) * g_nm
        self.W = int((x1 - self.ox) // g_nm) + 2
        self.H = int((y1 - self.oy) // g_nm) + 2
        self.gm = g_nm / 1e6
        self.xs = (self.ox + np.arange(self.W) * g_nm) / 1e6
        self.ys = (self.oy + np.arange(self.H) * g_nm) / 1e6

    def cell(self, x_mm, y_mm):
        return int(round((x_mm * 1e6 - self.ox) / self.g)), int(round((y_mm * 1e6 - self.oy) / self.g))

    def nm(self, i, j):
        return self.ox + i * self.g, self.oy + j * self.g

    def mm(self, i, j):
        return (self.ox + i * self.g) / 1e6, (self.oy + j * self.g) / 1e6

    def window(self, bbox, r=0.0):
        """Index ranges (j0, j1, i0, i1), end-exclusive, of the cells inside bbox grown by r; None if empty."""
        i0 = max(0, int(math.ceil((bbox[0] - r - self.xs[0]) / self.gm - 1e-9)))
        i1 = min(self.W, int(math.floor((bbox[2] + r - self.xs[0]) / self.gm + 1e-9)) + 1)
        j0 = max(0, int(math.ceil((bbox[1] - r - self.ys[0]) / self.gm - 1e-9)))
        j1 = min(self.H, int(math.floor((bbox[3] + r - self.ys[0]) / self.gm + 1e-9)) + 1)
        return (j0, j1, i0, i1) if i1 > i0 and j1 > j0 else None

    def mask(self, shape, r):
        """(window, boolean mask) of the cells closer than r to the shape, or (None, None)."""
        win = self.window(shape.bbox, r)
        if win is None:
            return None, None
        j0, j1, i0, i1 = win
        if isinstance(shape, Poly):
            return win, shape.near(self.xs[i0:i1], self.ys[j0:j1], r)
        return win, shape.dist(self.xs[None, i0:i1], self.ys[j0:j1, None]) < r

    def stamp(self, arr, shape, r, delta):
        """Add delta to the cells of arr closer than r to the shape."""
        parts = shape.pieces() if isinstance(shape, Seg) else [shape]
        if len(parts) > 1:                       # pieces overlap at their joints: stamp their union once
            win = self.window(shape.bbox, r)
            if win is None:
                return
            j0, j1, i0, i1 = win
            m = np.zeros((j1 - j0, i1 - i0), dtype=bool)
            for p in parts:
                w2, m2 = self.mask(p, r)
                if w2 is not None:
                    m[w2[0] - j0:w2[1] - j0, w2[2] - i0:w2[3] - i0] |= m2
        else:
            win, m = self.mask(shape, r)
            if win is None:
                return
            j0, j1, i0, i1 = win
        if delta > 0:
            arr[j0:j1, i0:i1] += m.astype(arr.dtype)
        else:
            arr[j0:j1, i0:i1] -= m.astype(arr.dtype)
