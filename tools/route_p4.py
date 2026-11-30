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
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BOARD = ROOT / 'hardware/beta/p4/gxb.kicad_pcb'

# Costs, in units of 1/100 of a grid step on the front layer.
STEP, DIAG = 100, 141
BEND45, BEND90 = 150, 1500            # a right-angle bend is legal but two 45 degree bends are preferred
INNER_COST, BACK_COST = 130, 200      # per cent of the front layer's step cost; the via cost is what keeps tracks in front
PRUNE = 60                            # a point reached this much dearer than from another direction is not explored again
VIA_MM = 3.0                          # a via costs as much as this length of front track
NECK_COST = 60                        # extra per step at the necked-down width
SOFT_MM = 4.0                         # pushing through a routed net costs about this much per crossing
NEW_VIA_MM = 1.0                      # a pad shares a neighbour's plane via if that saves a via within this distance
MAX_RIPS = 4                          # times a net may be ripped up before it becomes immovable
NECK_REACH = 1.5                      # mm from a pad within which a signal track may neck down
FANOUT_REACH = (2.5, 5.0)             # search windows for a plane via beside a pad, mm
HWEIGHT = 130                         # per cent: the search leans this hard toward its goal (100 is exact, slower)
MAX_EXPANSIONS = 8000000              # states one search may expand before it gives up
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
                 int prune, int *out, long max_out, long *stats)
{
    long ww = x1 - x0 + 1, wh = y1 - y0 + 1, plane = (long)W * H;
    long nstate = ww * wh * L * 9, i, nexp = 0, goal = -1, n = 0, clipped = 0;
    int *g = malloc(nstate * sizeof(int)); unsigned char *par = malloc(nstate);
    int *gb = malloc(ww * wh * L * sizeof(int));          /* best cost so far at each point, whatever the direction */
    int minl = INT_MAX, l;
    if (!g || !par || !gb) { free(g); free(par); free(gb); return -3; }
    for (i = 0; i < nstate; i++) g[i] = INT_MAX;
    for (i = 0; i < ww * wh * L; i++) gb[i] = INT_MAX - 100000;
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
            if (nx < x0 || nx > x1 || ny < y0 || ny > y1) { if (nx >= 0 && nx < W && ny >= 0 && ny < H) clipped = 1; continue; }
            for (k = 1; k <= stride; k++) {
                long cc = (long)l * plane + (long)(y + DY[nd] * k) * W + (x + DX[nd] * k);
                unsigned char b = blk[cc];
                if (b == 3 || (b == 2 && soft_cost < 0)) { bad = 1; break; }
                if (b == 2) cost += soft_cost; else if (b == 1) cost += neck_cost;
                if (hist) cost += hist[cc];
            }
            if (bad) continue;
            cost += ((nd & 1) ? 141 : 100) * stride * lcost[l] / 100 + (turn == 1 ? bend45 : turn == 2 ? bend90 : 0);
            long nc = (l * wh + (ny - y0)) * ww + (nx - x0), ns = nc * 9 + nd; int ng = e.g + cost;
            if (ng > gb[nc] + prune) continue;             /* another direction reached this point much more cheaply */
            if (ng < gb[nc]) gb[nc] = ng;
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
                long nc = (l2 * wh + (y - y0)) * ww + (x - x0), ns = nc * 9 + 8; int ng = e.g + cost;
                if (ng > gb[nc] + prune) continue;
                if (ng < gb[nc]) gb[nc] = ng;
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
    stats[0] = nexp; stats[2] = clipped; free(g); free(par); free(gb); return n;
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
    fn.argtypes = [I, I, I, P, P, P, P, P, P, I, I, I, P, P, I, I, I, I, I, I, I, I, I, I, I, LG, I, I, P, LG, P]
    fn.restype = LG
    return fn


DX = (1, 1, 0, -1, -1, -1, 0, 1)
DY = (0, 1, 1, 1, 0, -1, -1, -1)


def py_astar(W, H, L, blk, viab, hist, tcost, tdir, src, ax, ay, lcost, ldirs, via_cost, bend45, bend90, neck_cost,
             soft_cost, soft_via, stride, x0, y0, x1, y1, max_exp, hweight, prune):
    """The search of KERNEL_C, line for line, for machines without a compiler.

    Returns (path, expansions, cost, state) with state 'found', 'none' (nothing reachable is a target), 'clipped'
    (none inside the window, but the window cut the search short) or 'limit' (gave up after max_exp).
    """
    minl = min(c for c in lcost if c > 0)
    info = {'clipped': False}
    gb = {}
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
            return None, nexp, 0, 'limit'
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
                if 0 <= nx < W and 0 <= ny < H:
                    info['clipped'] = True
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
            best = gb.get(ns[:3], 1 << 60)
            if ng > best + prune:
                continue
            if ng < best:
                gb[ns[:3]] = ng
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
                best = gb.get(ns[:3], 1 << 60)
                if ng > best + prune:
                    continue
                if ng < best:
                    gb[ns[:3]] = ng
                if ng < g.get(ns, 1 << 60):
                    g[ns] = ng
                    par[ns] = s
                    heapq.heappush(heap, (ng + h(x, y), -ng, 0, ns))
    if goal is None:
        return None, nexp, 0, 'clipped' if info['clipped'] else 'none'
    path, s = [], goal
    while s is not None:
        p = par[s]
        path.append(s[:3])
        if p is not None and p[0] == s[0]:
            d = s[3]
            for k in range(1, stride):
                path.append((s[0], s[1] - DX[d] * k, s[2] - DY[d] * k))
        s = p
    return path, nexp, g[goal], 'found'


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


# ---------------------------------------------------------------------------------------------- the board

class Net:
    def __init__(self, code, name, cls, w, clr, via_d, via_drill, dp_w, dp_gap):
        self.code, self.name, self.cls = code, name, cls
        self.w, self.clr, self.via_d, self.via_drill, self.dp_w, self.dp_gap = w, clr, via_d, via_drill, dp_w, dp_gap
        self.pads, self.obs, self.routes, self.fixed_cells = [], [], [], []
        self.parent = {}                 # union-find over pad indices and existing-track group ids
        self.rips, self.frozen, self.extra, self.plane = 0, False, 0.0, False
        self.partner, self.stage, self.notes = None, 'signals', []

    def find(self, a):
        p = self.parent
        while p.setdefault(a, a) != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


class Pad:
    def __init__(self, ref, num, net, x, y, layers, smd, bbox, mindim):
        self.ref, self.num, self.net, self.x, self.y, self.layers, self.smd, self.bbox, self.mindim = ref, num, net, x, y, layers, smd, bbox, mindim
        self.obs, self.index, self.plane_ok = [], -1, False

    @property
    def name(self):
        return f'{self.ref}.{self.num}'


class Route:
    """One routed connection: its segments (layer, x1, y1, x2, y2, width; nm), vias (x, y; nm) and grid cells."""

    def __init__(self, net, tag, rippable):
        self.net, self.tag, self.rippable = net, tag, rippable
        self.segs, self.vias, self.obs, self.tcells, self.items = [], [], [], [], []
        self.joins = ()

    def length(self):
        return sum(math.hypot(s[3] - s[1], s[4] - s[2]) for s in self.segs) / 1e6


def rings_of(polyset):
    """A KiCad SHAPE_POLY_SET as a list of polygons, each a list of rings (outline first, then holes), in mm."""
    out = []
    for o in range(polyset.OutlineCount()):
        rings = []
        chains = [polyset.Outline(o)] + [polyset.Hole(o, h) for h in range(polyset.HoleCount(o))]
        for ch in chains:
            rings.append([(ch.CPoint(k).x / 1e6, ch.CPoint(k).y / 1e6) for k in range(ch.PointCount())])
        out.append(rings)
    return out


class Board:
    """Everything the router needs, read from the board file and its project."""

    def __init__(self, path, grid_mm, log):
        self.path, self.log = Path(path), log
        self.b = b = pcbnew.LoadBoard(str(path))
        ds = b.GetDesignSettings()
        self.min_clr = ds.m_MinClearance / 1e6
        self.min_w = ds.m_TrackMinWidth / 1e6
        self.edge_clr = ds.m_CopperEdgeClearance / 1e6
        self.hole_clr = ds.m_HoleClearance / 1e6
        self.hole2hole = ds.m_HoleToHoleMin / 1e6
        self.tented = bool(ds.m_TentViasFront) and bool(ds.m_TentViasBack)
        self.max_err = max(ds.m_MaxError, 1000)
        self.cu = [l for l in b.GetEnabledLayers().CuStack()]             # copper layer ids, front to back
        self.lname = {l: b.GetLayerName(l) for l in self.cu}
        self.rules = self.read_custom_rules()
        self.read_nets(ds)
        self.read_pads()
        self.read_outline()
        self.read_zones()
        self.read_tracks_and_graphics()
        self.choose_layers()
        self.make_grid(grid_mm)

    # -- net classes
    def read_custom_rules(self):
        """Layers on which the project's custom rules forbid tracks ('error') or only frown on them ('warning')."""
        out = {}
        dru = self.path.with_suffix('.kicad_dru')
        if dru.exists():
            text = dru.read_text()
            for m in re.finditer(r'\(rule\s+"([^"]*)"((?:[^()]|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))*)\)', text):
                body = m.group(2)
                layer = re.search(r'\(layer\s+"?([\w.]+)"?\)', body)
                if not layer or not re.search(r'\(constraint\s+disallow\s+[^)]*\btrack\b', body):
                    continue
                cond = re.search(r'\(condition\s+"([^"]*)"\)', body)
                if cond and cond.group(1).strip() not in ("A.Type == 'Track'", "A.Type=='Track'"):
                    continue
                sev = re.search(r'\(severity\s+(\w+)\)', body)
                out[layer.group(1)] = sev.group(1) if sev else 'error'
        return out

    def read_nets(self, ds):
        ns = ds.m_NetSettings
        pro = {}
        try:                                               # the project file, in case the Python binding hides a class
            j = json.loads(self.path.with_suffix('.kicad_pro').read_text())
            pro = {c['name']: c for c in j.get('net_settings', {}).get('classes', [])}
        except (OSError, ValueError):
            self.log('warning: no project file beside the board; net classes come from the board alone')
        dflt = pro.get('Default', {})
        self.nets, self.by_name = {}, {}
        for name, ni in self.b.GetNetsByName().items():
            name, code = str(name), ni.GetNetCode()
            if code <= 0:
                continue
            cls = ni.GetNetClassName()
            try:
                nc = ns.GetEffectiveNetClass(name)
                vals = [nc.GetTrackWidth(), nc.GetClearance(), nc.GetViaDiameter(), nc.GetViaDrill(), nc.GetDiffPairWidth(), nc.GetDiffPairGap()]
                vals = [v / 1e6 for v in vals]
            except Exception:
                c = pro.get(cls, dflt)
                vals = [c.get(k, dflt.get(k, v)) for k, v in (('track_width', 0.2), ('clearance', 0.2), ('via_diameter', 0.6),
                                                             ('via_drill', 0.3), ('diff_pair_width', 0.2), ('diff_pair_gap', 0.25))]
            c = pro.get(cls)
            if c is not None and 'diff_pair_width' not in c:      # a class without pair figures: use its own track width
                vals[4], vals[5] = vals[0], max(vals[1], vals[5] if cls == 'Default' else vals[1])
            n = Net(code, name, cls, *vals)
            n.w = max(n.w, self.min_w)
            self.nets[code] = n
            self.by_name[name] = n

    # -- pads
    def pad_shape(self, pad, layer):
        size, c = pad.GetSize(layer), pad.ShapePos(layer)
        hx, hy, cx, cy = size.x / 2e6, size.y / 2e6, c.x / 1e6, c.y / 1e6
        deg = pad.GetOrientation().AsDegrees()
        sh = pad.GetShape(layer)
        box = None
        if sh == pcbnew.PAD_SHAPE_CIRCLE:
            box = Box(cx, cy, hx, hx, hx)
        elif sh == pcbnew.PAD_SHAPE_RECT:
            box = Box(cx, cy, hx, hy, 0.0, deg)
        elif sh == pcbnew.PAD_SHAPE_OVAL:
            box = Box(cx, cy, hx, hy, min(hx, hy), deg)
        elif sh == pcbnew.PAD_SHAPE_ROUNDRECT:
            box = Box(cx, cy, hx, hy, pad.GetRoundRectCornerRadius(layer) / 1e6, deg)
        poly = pad.GetEffectivePolygon(layer, pcbnew.ERROR_OUTSIDE)
        bb = poly.BBox()
        ref = (bb.GetLeft() / 1e6, bb.GetTop() / 1e6, bb.GetRight() / 1e6, bb.GetBottom() / 1e6)
        if box is not None and max(abs(a - c) for a, c in zip(box.bbox, ref)) < 0.012:
            return box
        rings = rings_of(poly)
        return Poly(rings[0]) if rings else Box(cx, cy, hx, hy, 0.0, deg)

    def read_pads(self):
        self.pads, self.holes, self.obs = [], [], []
        for fp in self.b.GetFootprints():
            ref = fp.GetReference()
            for pad in fp.Pads():
                layers = [l for l in self.cu if pad.IsOnLayer(l)]
                pos, drill = pad.GetPosition(), pad.GetDrillSize()
                code = pad.GetNetCode()
                net = self.nets.get(code)
                hole = None
                if drill.x > 0 and drill.y > 0:
                    hole = Box(pos.x / 1e6, pos.y / 1e6, drill.x / 2e6, drill.y / 2e6, min(drill.x, drill.y) / 2e6, pad.GetOrientation().AsDegrees())
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or not layers:
                    if hole is not None:
                        self.holes.append(hole)
                    if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                        continue
                if not layers:
                    continue
                shapes = {l: self.pad_shape(pad, l) for l in layers}
                bb = shapes[layers[0]].bbox
                size = pad.GetSize(layers[0])
                p = Pad(ref, pad.GetNumber(), net, pos.x, pos.y, layers, len(layers) == 1, bb, min(size.x, size.y) / 1e6)
                for l in layers:
                    try:
                        clr = pad.GetOwnClearance(l) / 1e6
                    except Exception:
                        clr = net.clr if net else self.min_clr
                    shape = shapes[l]
                    if hole is not None and isinstance(shape, Box):      # keep copper away from the hole wall as well
                        need = max(hole.hx, hole.hy) + self.hole_clr - clr
                        if need > min(shape.hx, shape.hy):
                            self.obs.append(Ob(Box(hole.cx, hole.cy, need, need, need), l, code, clr, 'pad', ref=p.name))
                    o = Ob(shape, l, code, clr, 'pad', ref=p.name)
                    p.obs.append(o)
                    self.obs.append(o)
                if net is not None:
                    p.index = len(net.pads)
                    net.pads.append(p)
                self.pads.append(p)

    # -- outline
    def polys_of(self, item, layer, fill=True):
        ps = pcbnew.SHAPE_POLY_SET()
        try:
            item.TransformShapeToPolygon(ps, layer, 0, 2000, pcbnew.ERROR_OUTSIDE)
        except Exception:
            return []
        return [Poly(r, fill) for r in rings_of(ps) if r and len(r[0]) >= 2]

    def read_outline(self):
        self.edges = []
        items = [d for d in self.b.GetDrawings()]
        for fp in self.b.GetFootprints():
            items += [g for g in fp.GraphicalItems()]
        self.graphics = [d for d in items if d.GetLayer() in self.cu]
        for d in items:
            if d.GetLayer() == pcbnew.Edge_Cuts:
                self.edges += self.polys_of(d, pcbnew.Edge_Cuts, fill=False)
        ps = pcbnew.SHAPE_POLY_SET()
        try:
            ok = self.b.GetBoardPolygonOutlines(ps, True)
        except TypeError:
            ok = self.b.GetBoardPolygonOutlines(ps)
        self.outline = [Poly(r) for r in rings_of(ps)] if ok else []
        if not self.outline:
            raise SystemExit('route_p4: the board has no closed outline on Edge.Cuts')
        bbs = [p.bbox for p in self.outline]
        self.bbox = (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs))

    # -- zones and rule areas
    def read_zones(self):
        self.zones, self.areas = [], []
        for z in self.b.Zones():
            layers = [l for l in self.cu if z.IsOnLayer(l)]
            polys = [Poly(r) for r in rings_of(z.Outline()) if r and len(r[0]) >= 3]
            if not layers or not polys:
                continue
            name = str(z.GetZoneName())
            if z.GetIsRuleArea():
                low = name.lower()
                a = dict(name=name, layers=layers, polys=polys, tracks=bool(z.GetDoNotAllowTracks()), vias=bool(z.GetDoNotAllowVias()),
                         pour=bool(z.GetDoNotAllowZoneFills()), parts=bool(z.GetDoNotAllowFootprints()))
                # A part-free area named for the cell is where the battery lies against the board: a via there is
                # only acceptable if the board tents its vias (or the area's name says vias are allowed).
                a['battery'] = bool(re.search(r'batt|cell', low)) and not a['vias']
                if a['battery'] and not (self.tented or re.search(r'via.{0,12}(ok|allowed)|tented', low)):
                    a['vias'] = True
                    self.log(f"rule area '{name}': vias are not tented by the board's rules, so none are placed in it")
                if re.search(r'no.?via', low):
                    a['vias'] = True
                self.areas.append(a)
            else:
                self.zones.append(dict(name=name, net=z.GetNetCode(), layers=layers, polys=polys))

    def read_tracks_and_graphics(self):
        """Existing copper: tracks and vias (kept, with their nets), and drawings on copper layers (no net)."""
        self.existing = []                                  # (net code, layer, x1, y1, x2, y2, width) in nm; vias have layer None
        for t in self.b.GetTracks():
            code = t.GetNetCode()
            net = self.nets.get(code)
            clr = net.clr if net else self.min_clr
            kind = t.GetClass()
            if kind == 'PCB_VIA':
                pos, drill = t.GetPosition(), t.GetDrill() / 1e6
                for l in self.cu:
                    if t.IsOnLayer(l):
                        r = max(t.GetWidth(l) / 2e6, drill / 2 + self.hole_clr - clr)
                        self.obs.append(Ob(Box(pos.x / 1e6, pos.y / 1e6, r, r, r), l, code, clr, 'via'))
                self.existing.append((code, None, pos.x, pos.y, pos.x, pos.y, t.GetWidth(self.cu[0])))
            elif kind == 'PCB_ARC':
                for p in self.polys_of(t, t.GetLayer()):
                    self.obs.append(Ob(p, t.GetLayer(), code, clr, 'track'))
                s, e = t.GetStart(), t.GetEnd()
                self.existing.append((code, t.GetLayer(), s.x, s.y, e.x, e.y, t.GetWidth()))
            else:
                s, e, w = t.GetStart(), t.GetEnd(), t.GetWidth()
                self.obs.append(Ob(Seg(s.x / 1e6, s.y / 1e6, e.x / 1e6, e.y / 1e6, w / 2e6), t.GetLayer(), code, clr, 'track'))
                self.existing.append((code, t.GetLayer(), s.x, s.y, e.x, e.y, w))
        for d in self.graphics:
            for p in self.polys_of(d, d.GetLayer()):
                self.obs.append(Ob(p, d.GetLayer(), 0, self.min_clr, 'drawing'))
        for o in self.obs:
            if o.net in self.nets:
                self.nets[o.net].obs.append(o)

    # -- which layers carry tracks
    def choose_layers(self):
        """Front first; inner layers that are not a solid ground plane next; the back last and one-directional."""
        ground = max(self.nets.values(), key=lambda n: len(n.pads)).code if self.nets else 0
        self.ground = ground
        front, back = self.cu[0], self.cu[-1]
        self.rlayers, self.lcost, self.ldirs, self.last_resort = [front], [100], [0xFF], []
        for l in self.cu[1:-1]:
            zs = [z for z in self.zones if l in z['layers']]
            rule = self.rules.get(self.lname[l])
            if rule == 'error' or (zs and all(z['net'] == ground for z in zs)):
                continue                                    # a ground plane, or forbidden by a custom rule: no tracks
            self.rlayers.append(l)
            self.lcost.append(INNER_COST)
            self.ldirs.append(0xFF)
            if rule == 'warning':
                self.last_resort.append(l)
        if len(self.cu) > 1 and self.rules.get(self.lname[back]) != 'error':
            self.rlayers.append(back)
            self.lcost.append(BACK_COST)
            self.ldirs.append(0x11)                         # east and west only: straight horizontal runs
            self.last_resort.append(back)
        self.lindex = {l: k for k, l in enumerate(self.rlayers)}
        for n in self.nets.values():
            planes = [z for z in self.zones if z['net'] == n.code and any(l != front for l in z['layers'])]
            n.plane = bool(planes) and len(n.pads) > 2

    def make_grid(self, grid_mm):
        g = int(round(grid_mm * 1e6))
        # Put the grid where most pad centres fall on it, the narrow pads counting most.
        best = []
        for axis in (0, 1):
            votes = {}
            for p in self.pads:
                r = (p.x if axis == 0 else p.y) % g
                votes[r] = votes.get(r, 0.0) + 1.0 / max(p.bbox[2 + axis] - p.bbox[axis], 0.1) ** 2
            best.append(max(votes, key=votes.get) if votes else 0)
        m = 1.0
        self.grid = Grid(int((self.bbox[0] - m) * 1e6), int((self.bbox[1] - m) * 1e6), int((self.bbox[2] + m) * 1e6),
                         int((self.bbox[3] + m) * 1e6), g, best[0], best[1])
        on = sum(1 for p in self.pads if (p.x - self.grid.ox) % g == 0 and (p.y - self.grid.oy) % g == 0)
        self.log(f'grid {grid_mm} mm, {self.grid.W} x {self.grid.H} cells; {on} of {len(self.pads)} pad centres on grid')


# ---------------------------------------------------------------------------------------------- obstacle maps

class Kind:
    """The maps for one track width (or one via size): where its centre may not be."""

    def __init__(self, hw, clr, via, drill, L, H, W):
        self.hw, self.clr, self.via, self.drill = hw, clr, via, drill
        shape = (H, W) if via else (L, H, W)
        self.fixed = np.zeros(shape, dtype=np.uint8)        # count of immovable foreign objects too close
        self.route = np.zeros(shape, dtype=np.uint8)        # the same for nets that may still be ripped up
        self.static = np.zeros(shape, dtype=bool)           # outside the board, near an edge or hole, in a keep-out


DIRS = {(1, 0): 0, (1, 1): 1, (0, 1): 2, (-1, 1): 3, (-1, 0): 4, (-1, -1): 5, (0, -1): 6, (1, -1): 7}


def sign(v):
    return (v > 0) - (v < 0)


class Maps:
    """The grid, the obstacle registry and the per-kind maps, with nets opened and closed around a search."""

    def __init__(self, board, kernel):
        self.B, self.G, self.kernel = board, board.grid, kernel
        G = self.G
        self.L = len(board.rlayers)
        self.slack = 0.004 + (0.225 - math.sqrt(0.225 ** 2 - (G.gm * 0.7072) ** 2))     # grid rounding, see search()
        self.kinds = {}
        self.obs = list(board.obs)
        self.opened = None                                   # (net code, set of kinds)
        inside = np.zeros((G.H, G.W), dtype=bool)
        for p in board.outline:
            inside |= p.inside(G.xs, G.ys)
        self.outside = ~inside
        self.blk = np.full((self.L, G.H, G.W), 3, dtype=np.uint8)
        self.viab = np.full((G.H, G.W), 3, dtype=np.uint8)
        self.tcost = np.full((self.L, G.H, G.W), -1, dtype=np.int32)
        self.tdir = np.zeros((self.L, G.H, G.W), dtype=np.uint8)
        self.hist = np.zeros((self.L, G.H, G.W), dtype=np.uint16)
        self.hist_used = False
        self.out = np.zeros(3 * 200000, dtype=np.int32)
        self.stats = np.zeros(3, dtype=np.int64)
        self.state = 'none'
        self.expansions = 0
        self.plane_masks = {}

    # -- kinds
    def kind(self, hw, clr, via=False, drill=0.0):
        key = (round(hw * 2000), round(clr * 2000), via, round(drill * 2000))
        K = self.kinds.get(key)
        if K is None:
            G, B = self.G, self.B
            K = self.kinds[key] = Kind(hw, clr, via, drill, self.L, G.H, G.W)
            planes = [K.static] if via else [K.static[k] for k in range(self.L)]
            for pl in planes:
                pl |= self.outside
            for e in B.edges:
                win, m = G.mask(e, hw + B.edge_clr + self.slack)
                if win is not None:
                    for pl in planes:
                        pl[win[0]:win[1], win[2]:win[3]] |= m
            for h in B.holes:
                r = max(hw + B.hole_clr, drill / 2 + B.hole2hole) + self.slack
                win, m = G.mask(h, r)
                if win is not None:
                    for pl in planes:
                        pl[win[0]:win[1], win[2]:win[3]] |= m
            for a in B.areas:
                if not (a['vias'] if via else a['tracks']):
                    continue
                for p in a['polys']:
                    win, m = G.mask(p, hw + 0.01)
                    if win is None:
                        continue
                    for k, pl in enumerate(planes):
                        if via or B.rlayers[k] in a['layers']:
                            pl[win[0]:win[1], win[2]:win[3]] |= m
            for o in self.obs:
                if o.alive and not self.is_open(o, K):
                    self.stamp(K, o, 1)
        return K

    def radius(self, K, o):
        return K.hw + max(K.clr, o.clr) + self.slack

    def stamp(self, K, o, delta):
        if K.via:
            arr = K.fixed if o.fixed else K.route
        else:
            k = self.B.lindex.get(o.layer)
            if k is None:
                return
            arr = (K.fixed if o.fixed else K.route)[k]
        self.G.stamp(arr, o.shape, self.radius(K, o), delta)

    def is_open(self, o, K):
        if self.opened is None or o.net != self.opened[0] or K not in self.opened[1]:
            return False
        return o.what == 'track' if K.via else True          # a via still keeps off its own net's pads and vias

    def add(self, o):
        self.obs.append(o)
        if o.net in self.B.nets:
            self.B.nets[o.net].obs.append(o)
        for K in self.kinds.values():
            if not self.is_open(o, K):
                self.stamp(K, o, 1)

    def remove(self, o):
        if not o.alive:
            return
        for K in self.kinds.values():
            if not self.is_open(o, K):
                self.stamp(K, o, -1)
        o.alive = False
        if o.net in self.B.nets:
            self.B.nets[o.net].obs.remove(o)

    def set_fixed(self, o, fixed):
        if o.fixed == fixed or not o.alive:
            o.fixed = fixed
            return
        for K in self.kinds.values():
            if not self.is_open(o, K):
                self.stamp(K, o, -1)
        o.fixed = fixed
        for K in self.kinds.values():
            if not self.is_open(o, K):
                self.stamp(K, o, 1)

    def open(self, net, kinds):
        assert self.opened is None
        kinds = set(k for k in kinds if k is not None)
        for o in net.obs:
            for K in kinds:
                if o.what == 'track' or not K.via:
                    self.stamp(K, o, -1)
        self.opened = (net.code, kinds)

    def close(self):
        code, kinds = self.opened
        self.opened = None
        for o in self.B.nets[code].obs:
            for K in kinds:
                if o.what == 'track' or not K.via:
                    self.stamp(K, o, 1)

    # -- maps for one search
    def code(self, K, k, win):
        j0, j1, i0, i1 = win
        f, r, s = K.fixed[k, j0:j1, i0:i1], K.route[k, j0:j1, i0:i1], K.static[k, j0:j1, i0:i1]
        return np.where((f > 0) | s, 3, np.where(r > 0, 2, 0)).astype(np.uint8)

    def fill_blk(self, K, Kn, win, layers, neck_mask=None, own_pads=()):
        """Write the block codes for the window: 0 free, 1 free at the necked width only, 2 a rippable net, 3 hard."""
        j0, j1, i0, i1 = win
        for k in range(self.L):
            if k not in layers:
                self.blk[k, j0:j1, i0:i1] = 3
                continue
            c = self.code(K, k, win)
            if Kn is not None and Kn is not K:
                cn = self.code(Kn, k, win)
                neck = (c > 0) & (cn < c)
                if neck_mask is not None:
                    neck &= neck_mask
                c = np.where(neck, np.where(cn == 0, 1, cn), c)
            self.blk[k, j0:j1, i0:i1] = c
        # A pad of this net inside a no-track area can still be reached, but only on its own copper.
        for p in own_pads:
            for o in p.obs:
                k = self.B.lindex.get(o.layer)
                if k is None or k not in layers:
                    continue
                w2, m = self.G.mask(o.shape, 1e-6)
                if w2 is None:
                    continue
                a0, a1, b0, b1 = max(w2[0], j0), min(w2[1], j1), max(w2[2], i0), min(w2[3], i1)
                if a1 <= a0 or b1 <= b0:
                    continue
                m = m[a0 - w2[0]:a1 - w2[0], b0 - w2[2]:b1 - w2[2]]
                for KK in (Kn, K):
                    if KK is None:
                        continue
                    keep = KK.static[k, a0:a1, b0:b1] & ~self.outside[a0:a1, b0:b1] & m & (KK.fixed[k, a0:a1, b0:b1] == 0) & \
                        (KK.route[k, a0:a1, b0:b1] == 0)
                    if keep.any():
                        sub = self.blk[k, a0:a1, b0:b1]
                        sub[keep & (sub == 3)] = 0 if KK is K else 1

    def fill_viab(self, Kv, win, own_vias=()):
        """Via codes for the window: 0 a via may go here, 1 one of this net is here already, 2 rippable, 3 no."""
        j0, j1, i0, i1 = win
        if Kv is None:
            self.viab[j0:j1, i0:i1] = 3
            return
        f, r, s = Kv.fixed[j0:j1, i0:i1], Kv.route[j0:j1, i0:i1], Kv.static[j0:j1, i0:i1]
        self.viab[j0:j1, i0:i1] = np.where((f > 0) | s, 3, np.where(r > 0, 2, 0))
        for (i, j) in own_vias:
            if i0 <= i < i1 and j0 <= j < j1:
                self.viab[j, i] = 1

    def plane_mask(self, net):
        """Where a via of a plane net lands on its pour: inside a zone of the net on a layer other than the front."""
        m = self.plane_masks.get(net.code)
        if m is None:
            G, B = self.G, self.B
            m = np.zeros((G.H, G.W), dtype=bool)
            for z in B.zones:
                if z['net'] != net.code:
                    continue
                for l in z['layers']:
                    if l == B.cu[0]:
                        continue
                    zm = np.zeros((G.H, G.W), dtype=bool)
                    for p in z['polys']:
                        zm |= p.inside(G.xs, G.ys)
                    for a in B.areas:
                        if a['pour'] and l in a['layers']:
                            for p in a['polys']:
                                win, am = G.mask(p, 0.3)
                                if win is not None:
                                    zm[win[0]:win[1], win[2]:win[3]] &= ~am
                    m |= zm
            self.plane_masks[net.code] = m
        return m

    # -- the search
    def search(self, src, aim, win, lcost, ldirs, via_cost, soft=False, stride=1, bend45=BEND45, bend90=BEND90,
               max_exp=4000000, hweight=100, use_tdir=True):
        """Run the search inside the window. src is a list of (layer index, i, j, cost); targets are in self.tcost.

        Returns the path as a list of (layer index, i, j) from source to target, or None. The step from one grid
        point to the next is legal when both ends are: self.slack covers what a diagonal step can lose.
        """
        G = self.G
        j0, j1, i0, i1 = win
        soft_cost = int(SOFT_MM / G.gm * STEP / max(3, round(0.45 / G.gm))) if soft else -1
        soft_via = int(SOFT_MM / G.gm * STEP) if soft else -1
        hist = self.hist if self.hist_used else None
        if self.kernel is not None:
            s = np.asarray(src, dtype=np.int32).reshape(-1)
            lc = np.asarray(lcost, dtype=np.int32)
            ld = np.asarray(ldirs, dtype=np.uint8)
            ptr = lambda a: a.ctypes.data_as(ctypes.c_void_p)
            n = self.kernel(G.W, G.H, self.L, ptr(self.blk), ptr(self.viab), ptr(hist) if hist is not None else None, ptr(self.tcost),
                            ptr(self.tdir) if use_tdir else None, ptr(s), len(src), aim[0], aim[1], ptr(lc), ptr(ld), via_cost,
                            bend45, bend90, NECK_COST, soft_cost, soft_via, stride, i0, j0, i1 - 1, j1 - 1, max_exp, hweight,
                            PRUNE, ptr(self.out), len(self.out) // 3, ptr(self.stats))
            self.expansions += int(self.stats[0])
            self.last_cost = int(self.stats[1])
            self.state = 'found' if n > 0 else 'limit' if n < 0 else 'clipped' if self.stats[2] else 'none'
            if n <= 0:
                return None
            path = self.out[:3 * n].reshape(-1, 3)[::-1]
            return [(int(a), int(b), int(c)) for a, b, c in path]
        path, nexp, cost, self.state = py_astar(G.W, G.H, self.L, self.blk, self.viab, hist, self.tcost, self.tdir if use_tdir else None,
                                                src, aim[0], aim[1], lcost, ldirs, via_cost, bend45, bend90, NECK_COST, soft_cost,
                                                soft_via, stride, i0, j0, i1 - 1, j1 - 1, max_exp, hweight, PRUNE)
        self.expansions += nexp
        self.last_cost = cost
        return path[::-1] if path else None


# ---------------------------------------------------------------------------------------------- routing

def junction_cells(path):
    """The cells of a path with, for each, the directions from which another track of the net may join it.

    A joining track must make at least a right angle with every piece of track already at the cell.
    """
    out, n = [], len(path)
    for a, (k, i, j) in enumerate(path):
        ex = []
        for b in (a - 1, a + 1):
            if 0 <= b < n and path[b][0] == k and (path[b][1], path[b][2]) != (i, j):
                ex.append(DIRS[(sign(path[b][1] - i), sign(path[b][2] - j))])
        mask = 0
        for arrive in range(8):
            leave = (arrive + 4) % 8
            if all(min((leave - e) % 8, (e - leave) % 8) >= 2 for e in ex):
                mask |= 1 << arrive
        out.append((k, i, j, mask))
    return out


class Router:
    def __init__(self, board, maps, args, log):
        self.B, self.M, self.G, self.args, self.log = board, maps, board.grid, args, log
        self.t0 = time.time()
        self.deadline = self.t0 + args.time_limit
        self.unrouted = {}                  # net code -> list of (pad name, pad name, reason)
        self.notes = []
        self.route_id = 0
        self.thin_w = max(board.min_w, min([n.w for n in board.nets.values()] + [1.0]))
        self.full = (0, self.G.H, 0, self.G.W)
        self.via_mm = VIA_MM
        self.via_users = {}                 # (net code, i, j) -> number of pads sharing that plane via
        self.pair_report = []
        for n in board.nets.values():
            n.plane_done = set()
        self.connect_existing()

    # -- small helpers
    def time_up(self):
        return time.time() > self.deadline

    def tk(self, net, w=None):
        return self.M.kind((w or net.w) / 2, net.clr + net.extra)

    def vk(self, net):
        return self.M.kind(net.via_d / 2, net.clr + net.extra, True, net.via_drill)

    def nk(self, net):
        """The narrower width a net may neck down to beside a pad, or None."""
        w = self.B.min_w if net.w <= self.thin_w + 1e-6 else self.thin_w
        return self.M.kind(w / 2, net.clr + net.extra) if w < net.w - 1e-6 else None

    def layers(self, back=False, vias=True):
        if not vias:
            return {0}
        return {k for k, l in enumerate(self.B.rlayers) if back or l not in self.B.last_resort}

    def connect_existing(self):
        """Join pads that tracks already on the board connect, and note those tracks as places to join a net."""
        G = self.G
        per = {}
        for n, e in enumerate(self.B.existing):
            per.setdefault(e[0], []).append((n, e))
        for code, items in per.items():
            net = self.B.nets.get(code)
            if net is None:
                continue
            for n, (_, layer, x1, y1, x2, y2, w) in items:
                key = ('t', n)
                ends = ((x1, y1), (x2, y2))
                for p in net.pads:
                    if layer is None or layer in p.layers:
                        o = next((o for o in p.obs if layer is None or o.layer == layer), p.obs[0])
                        if any(float(o.shape.dist(np.array(x / 1e6), np.array(y / 1e6))) <= 0 for x, y in ends):
                            net.union(key, p.index)
                for m, (_, layer2, a1, b1, a2, b2, w2) in items:
                    if m <= n or not (layer is None or layer2 is None or layer == layer2):
                        continue
                    s2 = Seg(a1 / 1e6, b1 / 1e6, a2 / 1e6, b2 / 1e6)
                    s1 = Seg(x1 / 1e6, y1 / 1e6, x2 / 1e6, y2 / 1e6)
                    touch = any(float(s2.dist(np.array(x / 1e6), np.array(y / 1e6))) <= (w + w2) / 4e6 for x, y in ends) or \
                        any(float(s1.dist(np.array(x / 1e6), np.array(y / 1e6))) <= (w + w2) / 4e6 for x, y in ((a1, b1), (a2, b2)))
                    if touch:
                        net.union(key, ('t', m))
                ks = range(self.M.L) if layer is None else [self.B.lindex[layer]] if layer in self.B.lindex else []
                steps = max(1, int(math.hypot(x2 - x1, y2 - y1) / (G.g / 2)))
                cells = {G.cell((x1 + (x2 - x1) * t / steps) / 1e6, (y1 + (y2 - y1) * t / steps) / 1e6) for t in range(steps + 1)}
                net.fixed_cells.append((key, [(k, i, j, 0xFF) for k in ks for (i, j) in cells if 0 <= i < G.W and 0 <= j < G.H]))
            net.base_parent = dict(net.parent)

    def pad_cells(self, pad, layers, soft=False):
        """Grid points on the pad's own copper from which a track may start: the centre if it is free."""
        G, M = self.G, self.M
        i, j = G.cell(pad.x / 1e6, pad.y / 1e6)
        limit, out = (3 if soft else 2), []
        for o in pad.obs:
            k = self.B.lindex.get(o.layer)
            if k is None or k not in layers:
                continue
            if 0 <= i < G.W and 0 <= j < G.H and M.blk[k, j, i] < limit:
                out.append((k, i, j, 0))
                continue
            win, m = G.mask(o.shape, 1e-6)
            if win is None:
                continue
            js, is_ = np.nonzero(m & (M.blk[k, win[0]:win[1], win[2]:win[3]] < limit))
            cand = sorted((abs(a + win[2] - i) + abs(b + win[0] - j), int(a + win[2]), int(b + win[0])) for b, a in zip(js, is_))[:8]
            out += [(k, a, b, int(d) * STEP * 3) for d, a, b in cand]
        return out

    def neck_mask(self, net, win, reach):
        j0, j1, i0, i1 = win
        m = np.zeros((j1 - j0, i1 - i0), dtype=bool)
        for p in net.pads:
            for o in p.obs[:1]:
                w2, m2 = self.G.mask(o.shape, reach)
                if w2 is None:
                    continue
                a0, a1, b0, b1 = max(w2[0], j0), min(w2[1], j1), max(w2[2], i0), min(w2[3], i1)
                if a1 > a0 and b1 > b0:
                    m[a0 - j0:a1 - j0, b0 - i0:b1 - i0] |= m2[a0 - w2[0]:a1 - w2[0], b0 - w2[2]:b1 - w2[2]]
        return m

    def own_vias(self, net):
        out = []
        for r in net.routes:
            for (x, y) in r.vias:
                if (x - self.G.ox) % self.G.g == 0 and (y - self.G.oy) % self.G.g == 0:
                    out.append(((x - self.G.ox) // self.G.g, (y - self.G.oy) // self.G.g))
        return out

    def set_targets(self, targets):
        M = self.M
        for k, i, j, mask, *cost in targets:
            c = cost[0] if cost else 0
            if M.tcost[k, j, i] < 0:
                M.tcost[k, j, i], M.tdir[k, j, i] = c, mask
            else:
                M.tcost[k, j, i] = min(M.tcost[k, j, i], c)
                M.tdir[k, j, i] &= mask

    def clear_targets(self, targets):
        for k, i, j, *_ in targets:
            self.M.tcost[k, j, i] = -1
            self.M.tdir[k, j, i] = 0

    def reachable(self, src, targets, win, layers, soft):
        """Whether free grid joins any source to any target inside the window (turn rules aside): a quick, exact no."""
        M, B = self.M, self.B
        j0, j1, i0, i1 = win
        limit = 3 if soft else 2
        labels, total = {}, 0
        for k in sorted(layers):
            st = np.ones((3, 3), dtype=bool) if B.ldirs[k] == 0xFF else np.array([[0, 0, 0], [1, 1, 1], [0, 0, 0]], dtype=bool)
            lab, n = ndimage.label(M.blk[k, j0:j1, i0:i1] < limit, structure=st)
            lab = lab.astype(np.int64)
            lab[lab > 0] += total
            total += n
            labels[k] = lab
        parent = list(range(total + 1))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        ks = sorted(layers)
        if len(ks) > 1:
            vb = M.viab[j0:j1, i0:i1]
            vok = (vb < 2) | ((vb == 2) & soft)
            for a in range(len(ks) - 1):                     # a via joins every layer at its point: chain them
                la, lb = labels[ks[a]], labels[ks[a + 1]]
                m = vok & (la > 0) & (lb > 0)
                for code in np.unique(la[m] * (total + 1) + lb[m]):
                    ra, rb = find(int(code) // (total + 1)), find(int(code) % (total + 1))
                    if ra != rb:
                        parent[ra] = rb
        want = {find(int(labels[t[0]][t[2] - j0, t[1] - i0])) for t in targets if t[0] in labels}
        want.discard(0)
        return any(find(int(labels[c[0]][c[2] - j0, c[1] - i0])) in want for c in src if c[0] in labels)

    def connect(self, net, src_pad, targets, K, Kn, Kv, layers, soft=False, neck_reach=NECK_REACH, margins=(3.0, 10.0, None),
                src_cells=None, bend45=BEND45):
        """Search from a pad (or given cells) to any of the target cells. Returns the path or None."""
        G, M, B = self.G, self.M, self.B
        if not targets:
            return None
        sx, sy = (src_pad.x / 1e6, src_pad.y / 1e6) if src_pad is not None else G.mm(src_cells[0][1], src_cells[0][2])
        si, sj = G.cell(sx, sy)
        aim = min(targets, key=lambda t: max(abs(t[1] - si), abs(t[2] - sj)))
        ax, ay = G.mm(aim[1], aim[2])
        lcost = [c if k in layers else 0 for k, c in enumerate(B.lcost)]
        via_cost = int(self.via_mm / G.gm * STEP) if (Kv is not None and len(layers) > 1) else -1
        own_pads = [p for p in net.pads]
        vias = self.own_vias(net) if Kv is not None else ()
        for margin in margins:
            if margin is None:
                win = self.full
            else:
                win = G.window((min(sx, ax), min(sy, ay), max(sx, ax), max(sy, ay)), margin)
            j0, j1, i0, i1 = win
            nm = self.neck_mask(net, win, neck_reach) if (Kn is not None and neck_reach is not None) else None
            M.fill_blk(K, Kn, win, layers, nm, own_pads)
            M.fill_viab(Kv if len(layers) > 1 else None, win, vias)
            src = self.pad_cells(src_pad, layers, soft) if src_pad is not None else src_cells
            tin = [t for t in targets if i0 <= t[1] < i1 and j0 <= t[2] < j1 and M.blk[t[0], t[2], t[1]] < (3 if soft else 2)]
            if not src or not tin:
                continue
            if not self.reachable(src, tin, win, layers, soft):
                if margin is None:
                    return None
                continue
            self.set_targets(tin)
            path = M.search(src, (aim[1], aim[2]), win, lcost, B.ldirs, via_cost, soft=soft, bend45=bend45,
                            max_exp=min(MAX_EXPANSIONS, (j1 - j0) * (i1 - i0) * len(layers) * 4), hweight=HWEIGHT)
            self.clear_targets(tin)
            if os.environ.get('ROUTE_P4_DEBUG') in (net.name, 'ALL') and (M.stats[0] > 500000 or os.environ.get('ROUTE_P4_DEBUG') == net.name):
                self.log(f'    {net.name} from {src_pad.name if src_pad else src_cells[0]} margin {margin} soft {soft}: {M.state}, '
                         f'{int(M.stats[0])} expansions, {len(src)} sources, {len(tin)} of {len(targets)} targets')
            if path:
                return path
            if M.state == 'none':                            # every reachable point was tried: a larger window cannot help
                return None
        return None

    # -- from a path to copper
    def build_route(self, net, path, K, Kn, tag, rippable, src_pad=None, end_pad=None):
        """Turn a path of grid points into segments and vias. Must be called while the search maps still stand."""
        G, M, B = self.G, self.M, self.B
        r = Route(net, tag, rippable and not net.frozen)
        wide = int(round(K.hw * 2e6))
        narrow = int(round(Kn.hw * 2e6)) if Kn is not None else wide
        wn = [narrow if M.blk[k, j, i] == 1 else wide for (k, i, j) in path]
        pts = [G.nm(i, j) for (_, i, j) in path]
        n = len(path)
        if src_pad is not None and (src_pad.x, src_pad.y) != pts[0]:
            r.segs.append((B.rlayers[path[0][0]], src_pad.x, src_pad.y, pts[0][0], pts[0][1], wn[0]))
        a = 0
        while a < n - 1:
            if path[a][0] != path[a + 1][0]:
                if pts[a] not in r.vias:
                    r.vias.append(pts[a])
                a += 1
                continue
            d = (sign(path[a + 1][1] - path[a][1]), sign(path[a + 1][2] - path[a][2]))
            w = min(wn[a], wn[a + 1])
            b = a + 1
            while b < n - 1 and path[b + 1][0] == path[b][0] and min(wn[b], wn[b + 1]) == w and \
                    (sign(path[b + 1][1] - path[b][1]), sign(path[b + 1][2] - path[b][2])) == d:
                b += 1
            r.segs.append((B.rlayers[path[a][0]], pts[a][0], pts[a][1], pts[b][0], pts[b][1], w))
            a = b
        if end_pad is not None and (end_pad.x, end_pad.y) != pts[-1]:
            r.segs.append((B.rlayers[path[-1][0]], pts[-1][0], pts[-1][1], end_pad.x, end_pad.y, wn[-1]))
        r.tcells = junction_cells(path)
        r.path = path
        self.finish_route(r)
        return r

    def finish_route(self, r):
        """Make the obstacles for a route's copper."""
        net, B = r.net, self.B
        fixed = not r.rippable
        r.obs = []
        for (layer, x1, y1, x2, y2, w) in r.segs:
            r.obs.append(Ob(Seg(x1 / 1e6, y1 / 1e6, x2 / 1e6, y2 / 1e6, w / 2e6), layer, net.code, net.clr, 'track', fixed, r))
        for (x, y) in r.vias:
            rad = max(net.via_d / 2, net.via_drill / 2 + B.hole_clr - net.clr)
            for l in B.cu:
                r.obs.append(Ob(Box(x / 1e6, y / 1e6, rad, rad, rad), l, net.code, net.clr, 'via', fixed, r))

    def commit(self, r, a=None, b=None):
        net = r.net
        self.route_id += 1
        r.key = ('r', self.route_id)
        r.joins = (a, b)
        net.routes.append(r)
        for o in r.obs:
            self.M.add(o)
        for x in (a, b):
            if x is not None:
                net.union(r.key, x)

    def rip(self, net):
        """Take a net's rippable routes off the board."""
        for r in [r for r in net.routes if r.rippable]:
            for o in r.obs:
                self.M.remove(o)
            net.routes.remove(r)
        net.parent = dict(getattr(net, 'base_parent', {}))
        for r in net.routes:
            for x in r.joins:
                if x is not None:
                    net.union(r.key, x)
        net.rips += 1
        if net.rips >= MAX_RIPS:
            net.frozen = True

    def victims(self, path, net, K, Kv):
        """The nets whose rippable copper a soft path pushes through."""
        G, M = self.G, self.M
        by_layer, vias = {}, []
        for a, (k, i, j) in enumerate(path):
            if M.blk[k, j, i] == 2:
                by_layer.setdefault(self.B.rlayers[k], []).append(G.mm(i, j))
            if a + 1 < len(path) and path[a + 1][0] != k and M.viab[j, i] == 2:
                vias.append(G.mm(i, j))
        out = set()
        if not by_layer and not vias:
            return out
        arr = {l: np.array(v) for l, v in by_layer.items()}
        va = np.array(vias) if vias else None
        for o in M.obs:
            if not o.alive or o.fixed or o.net == net.code or o.net in out:
                continue
            p = arr.get(o.layer)
            if p is not None and (o.shape.dist(p[:, 0], p[:, 1]) < M.radius(K, o)).any():
                out.add(o.net)
            elif va is not None and Kv is not None and (o.shape.dist(va[:, 0], va[:, 1]) < M.radius(Kv, o)).any():
                out.add(o.net)
        if by_layer:                                         # remember the contested ground
            for a, (k, i, j) in enumerate(path):
                if M.blk[k, j, i] == 2:
                    sub = M.hist[k, max(0, j - 3):j + 4, max(0, i - 3):i + 4]
                    np.minimum(sub + 15, 600, out=sub)
            M.hist_used = True
        return out

    def comp_targets(self, net, root, layers):
        """Every place a track may join the component: pad centres, routed track, existing track."""
        G = self.G
        out = []
        for p in net.pads:
            if net.find(p.index) == root:
                i, j = G.cell(p.x / 1e6, p.y / 1e6)
                for o in p.obs:
                    k = self.B.lindex.get(o.layer)
                    if k is not None and k in layers and 0 <= i < G.W and 0 <= j < G.H:
                        out.append((k, i, j, 0xFF))
        for r in net.routes:
            if net.find(r.key) == root:
                out += [t for t in r.tcells if t[0] in layers]
        for key, cells in net.fixed_cells:
            if net.find(key) == root:
                out += [t for t in cells if t[0] in layers]
        return out

    def end_pad(self, net, path, root):
        """The pad of the component whose centre cell the path ends on, if any."""
        k, i, j = path[-1]
        for p in net.pads:
            if net.find(p.index) == root and self.G.cell(p.x / 1e6, p.y / 1e6) == (i, j) and self.B.rlayers[k] in p.layers:
                return p
        return None

    def route_tree(self, net, layers, soft=False, tag='signals', rippable=True, vias=True, neck_reach=NECK_REACH, queue=None,
                   anywhere=False):
        """Join the net's pads by tracks, nearest pair first. Returns the pad pairs that stay apart."""
        K, Kn = self.tk(net), self.nk(net)
        Kv = self.vk(net) if vias else None
        failed = set()
        self.M.open(net, [K, Kn, Kv])
        try:
            while True:
                comps = {}
                for p in net.pads:
                    comps.setdefault(net.find(p.index), []).append(p)
                if len(comps) < 2:
                    break
                best = None
                roots = list(comps)
                for a in range(len(roots)):
                    for b in range(a + 1, len(roots)):
                        key = frozenset((tuple(sorted(p.index for p in comps[roots[a]])), tuple(sorted(p.index for p in comps[roots[b]]))))
                        if key in failed:
                            continue
                        for p in comps[roots[a]]:
                            for q in comps[roots[b]]:
                                d = math.hypot(p.x - q.x, p.y - q.y)
                                if best is None or d < best[0]:
                                    best = (d, p, q, key)
                if best is None:
                    break
                _, p, q, key = best
                if len(comps[net.find(p.index)]) > len(comps[net.find(q.index)]):
                    p, q = q, p
                path = None
                for src, dst in ((p, q), (q, p)):
                    root = net.find(dst.index)
                    targets = self.comp_targets(net, root, layers)
                    path = self.connect(net, src, targets, K, Kn, Kv, layers, soft, None if anywhere else neck_reach)
                    if path:
                        break
                if not path:
                    failed.add(key)
                    continue
                if soft:
                    for code in self.victims(path, net, K, Kv):
                        v = self.B.nets[code]
                        self.rip(v)
                        if queue is not None and v not in queue:
                            queue.append(v)
                r = self.build_route(net, path, K, Kn, tag, rippable, src_pad=src, end_pad=self.end_pad(net, path, root))
                self.commit(r, src.index, root)
        finally:
            self.M.close()
        return self.apart(net)

    def apart(self, net):
        """The connections a net still lacks: for each loose group of pads, its nearest pad pair to the main group."""
        comps = {}
        for p in net.pads:
            comps.setdefault(net.find(p.index), []).append(p)
        if len(comps) < 2:
            return []
        groups = sorted(comps.values(), key=len, reverse=True)
        out = []
        for g in groups[1:]:
            d, p, q = min(((math.hypot(p.x - q.x, p.y - q.y), p, q) for p in g for q in groups[0]), key=lambda t: t[0])
            out.append((p.name, q.name))
        return out

    # -- planes: a via beside each pad
    def fanout(self, pads, extra=0.0):
        """Give each surface pad in `pads` (net, pad) a via to its net's pour, sharing one between close neighbours."""
        G, M, B = self.G, self.M, self.B
        jobs = []
        for net, p in pads:
            if p.smd and p.layers[0] == B.cu[0]:
                jobs.append((not p.ref.startswith('C'), net.code, p.mindim, p.index, net, p))
            else:
                net.plane_done.add(p.index)                  # a through-hole pad reaches the pour itself
        jobs.sort(key=lambda t: t[:4])
        users, left = self.via_users, []
        lcost = [100] + [0] * (M.L - 1)
        new_cost = int(NEW_VIA_MM / G.gm * STEP)
        current = None
        for _, _, _, _, net, p in jobs:
            if current is not net:
                if current is not None:
                    M.close()
                widths = sorted({self.fan_width(net, q) for q in net.pads})
                Kn, Kv = M.kind(self.thin_w / 2, net.clr + extra), M.kind(net.via_d / 2, net.clr + extra, True, net.via_drill)
                kinds = {w: M.kind(w / 2, net.clr + extra) for w in widths}
                M.open(net, list(kinds.values()) + [Kn, Kv])
                current = net
                plane = M.plane_mask(net)
            K = kinds[self.fan_width(net, p)]
            cap = p.ref.startswith('C')
            done = False
            for reach in FANOUT_REACH:
                win = G.window(p.bbox, reach)
                j0, j1, i0, i1 = win
                M.fill_blk(K, Kn, win, {0}, None, [p])
                M.fill_viab(Kv, win)
                site = (M.viab[j0:j1, i0:i1] == 0) & plane[j0:j1, i0:i1] & (M.blk[0, j0:j1, i0:i1] < 2)
                M.tcost[0, j0:j1, i0:i1] = np.where(site, new_cost, -1)
                for (code, i, j), n in users.items():
                    if code == net.code and i0 <= i < i1 and j0 <= j < j1 and n < (2 if cap else 3):
                        M.tcost[0, j, i] = 0
                src = self.pad_cells(p, {0})
                path = M.search(src, (-1, -1), win, lcost, B.ldirs, -1, use_tdir=False) if src else None
                M.tcost[0, j0:j1, i0:i1] = -1
                if path:
                    _, i, j = path[-1]
                    r = self.build_route(net, path, K, Kn, 'fanout', False, src_pad=p)
                    if (net.code, i, j) not in users:
                        r.vias.append(G.nm(i, j))
                        self.finish_route(r)
                    users[(net.code, i, j)] = users.get((net.code, i, j), 0) + 1
                    self.commit(r, p.index, 'plane')
                    net.plane_done.add(p.index)
                    done = True
                    break
            if not done:
                left.append((net, p))
        if current is not None:
            M.close()
        # A pad with no room for a via beside it joins the nearest track of its net that has one.
        for net, p in left:
            K, Kn = M.kind(self.fan_width(net, p) / 2, net.clr + extra), M.kind(self.thin_w / 2, net.clr + extra)
            Kv = M.kind(net.via_d / 2, net.clr + extra, True, net.via_drill)
            targets = [t for r in net.routes if r.tag == 'fanout' and r.joins[0] != p.index for t in r.tcells]
            M.open(net, [K, Kn, Kv])
            try:
                path = self.connect(net, p, targets, K, Kn, None, {0}, neck_reach=None) or \
                    self.connect(net, p, targets, K, Kn, Kv, self.layers(), neck_reach=None)
                if path:
                    r = self.build_route(net, path, K, Kn, 'fanout', False, src_pad=p)
                    self.commit(r, p.index, 'plane')
                    net.plane_done.add(p.index)
            finally:
                M.close()
            if p.index not in net.plane_done:
                self.unrouted.setdefault(net.code, []).append((p.name, 'plane', 'no room for a via and no track to one'))

    def fan_width(self, net, pad):
        """Width of the short track from a pad to its plane via: the class width, or the pad's if that is narrower."""
        return max(self.thin_w, min(net.w, math.floor(pad.mindim * 20 + 1e-6) / 20))

    # -- trees with rip-up
    def tree_length(self, net):
        pts = [(p.x, p.y) for p in net.pads]
        if len(pts) < 2:
            return 0.0
        done, total = [pts[0]], 0.0
        rest = pts[1:]
        while rest:
            d, q = min(((min(math.hypot(a[0] - q[0], a[1] - q[1]) for a in done), q) for q in rest), key=lambda t: t[0])
            total += d
            done.append(q)
            rest.remove(q)
        return total

    def negotiate(self, nets, tag):
        """Route the nets in order; a net that fails pushes through routed ones, which are ripped up and queued again."""
        order = sorted(nets, key=lambda n: (self.tree_length(n), n.name))
        queue = list(order)
        front = self.layers()
        turns = 0
        while queue:
            net = queue.pop(0)
            turns += 1
            t1 = time.time()
            self.unrouted.pop(net.code, None)
            fails = self.route_tree(net, front, tag=net.stage)
            if fails and not self.time_up() and not self.args.no_ripup:
                fails = self.route_tree(net, front, soft=True, tag=net.stage, queue=queue)
            if self.args.verbose:
                self.log(f'  {net.name}: {len(net.pads)} pads, {time.time() - t1:.1f} s, {len(fails)} apart, queue {len(queue)}')
            if fails:
                self.unrouted[net.code] = [(a, b, 'no path on the front or the second layer') for a, b in fails]
        self.log(f'{tag}: {len(order)} nets in {turns} turns, {sum(n.rips for n in order)} rip-ups, '
                 f'{sum(1 for n in order if n.code in self.unrouted)} incomplete')

    def last_resort(self, nets):
        """What is still apart may use the back, in straight horizontal runs, and may neck down anywhere."""
        every = self.layers(back=True)
        for net in sorted((n for n in nets if n.code in self.unrouted), key=lambda n: self.tree_length(n)):
            fails = self.route_tree(net, self.layers(), tag=net.stage, anywhere=True)
            if fails and len(every) > len(self.layers()):
                fails = self.route_tree(net, every, tag=net.stage, anywhere=True)
            if fails and not self.time_up() and not self.args.no_ripup:
                queue = []
                fails = self.route_tree(net, every, soft=True, tag=net.stage, queue=queue, anywhere=True)
                for v in queue:
                    f2 = self.route_tree(v, every, tag=v.stage, anywhere=True)
                    if f2:
                        self.unrouted[v.code] = [(a, b, 'ripped up for another net and not routed again') for a, b in f2]
            if fails:
                self.unrouted[net.code] = [(a, b, 'no path on any layer') for a, b in fails]
            else:
                self.unrouted.pop(net.code, None)

    def classify(self):
        """Sort the nets into stages by their class and name."""
        pairs = []
        for n in self.B.nets.values():
            if len(n.pads) < 2:
                n.stage = 'none'
            elif n.plane:
                n.stage = 'fanout'
            elif re.search(r'rf', n.cls, re.I):
                n.stage = 'rf'
            elif re.search(r'pow|pwr|supply', n.cls, re.I) or n.w >= 0.3:
                n.stage = 'power'
            else:
                n.stage = 'signals'
            m = re.match(r'^(.*?)(_P|_N|\+|-)$', n.name)
            if m and n.stage in ('signals', 'power') and re.search(r'diff', n.cls, re.I):
                other = self.B.by_name.get(m.group(1) + {'_P': '_N', '_N': '_P', '+': '-', '-': '+'}[m.group(2)])
                if other is not None and other.cls == n.cls:
                    n.stage, n.partner = 'pairs', other
                    if m.group(2) in ('_P', '+'):
                        pairs.append((n, other))
        return pairs

    def run(self):
        stages = self.args.stages
        pairs = self.classify()
        nets = list(self.B.nets.values())
        if 'pairs' in stages:
            for p, n in sorted(pairs, key=lambda t: self.tree_length(t[0])):
                if not self.route_pair(p, n):
                    self.notes.append(f'pair {p.name}/{n.name}: not routed coupled; routed as two single tracks')
                    self.log(self.notes[-1])
                    for x in (p, n):
                        fails = self.route_tree(x, {0}, tag='pairs', rippable=False, vias=False)
                        if fails:
                            fails = self.route_tree(x, self.layers(), tag='pairs', rippable=False)
                        if fails:
                            self.unrouted[x.code] = [(a, b, 'pair net: no path') for a, b in fails]
        if 'rf' in stages:
            for n in sorted((n for n in nets if n.stage == 'rf'), key=self.tree_length):
                fails = self.route_tree(n, {0}, tag='rf', rippable=False, vias=False)
                if fails:
                    self.unrouted[n.code] = [(a, b, 'RF net: no path on the front without a via') for a, b in fails]
        if 'fanout' in stages:
            self.fanout([(n, p) for n in nets if n.stage == 'fanout' for p in n.pads])
            self.log(f"fanout: {sum(len(r.vias) for n in nets for r in n.routes if r.tag == 'fanout')} plane vias")
        todo = []
        if 'power' in stages:
            todo += [n for n in nets if n.stage == 'power']
            self.negotiate([n for n in nets if n.stage == 'power'], 'power')
        if 'signals' in stages:
            todo += [n for n in nets if n.stage == 'signals']
            self.negotiate([n for n in nets if n.stage == 'signals'], 'signals')
        if todo:
            self.last_resort(todo)

    def route_pair(self, p, n):
        return False

    def link(self, net, a, b):
        return False


# ---------------------------------------------------------------------------------------------- writing and checking

class Output:
    """Puts routes onto the pcbnew board, fills, saves, runs the design-rule check and writes the report."""

    def __init__(self, router, out_path):
        self.R, self.B, self.out = router, router.B, Path(out_path)
        self.b = self.B.b
        self.by_uuid = {}
        self.ni = {n.code: self.b.FindNet(n.name) for n in self.B.nets.values()}

    def write(self):
        b = self.b
        top, bottom = self.B.cu[0], self.B.cu[-1]
        for net in self.B.nets.values():
            for r in net.routes:
                if r.items:
                    continue
                for (layer, x1, y1, x2, y2, w) in r.segs:
                    if (x1, y1) == (x2, y2):
                        continue
                    t = pcbnew.PCB_TRACK(b)
                    t.SetStart(pcbnew.VECTOR2I(int(x1), int(y1)))
                    t.SetEnd(pcbnew.VECTOR2I(int(x2), int(y2)))
                    t.SetWidth(int(w))
                    t.SetLayer(layer)
                    t.SetNet(self.ni[net.code])
                    b.Add(t)
                    r.items.append(t)
                for (x, y) in r.vias:
                    v = pcbnew.PCB_VIA(b)
                    v.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
                    v.SetViaType(pcbnew.VIATYPE_THROUGH)
                    v.SetLayerPair(top, bottom)
                    try:
                        v.SetWidth(top, int(round(net.via_d * 1e6)))
                    except TypeError:
                        v.SetWidth(int(round(net.via_d * 1e6)))
                    v.SetDrill(int(round(net.via_drill * 1e6)))
                    v.SetNet(self.ni[net.code])
                    b.Add(v)
                    r.items.append(v)
                for it in r.items:
                    self.by_uuid[str(it.m_Uuid.AsString())] = r

    def unwrite(self, r):
        for it in r.items:
            self.by_uuid.pop(str(it.m_Uuid.AsString()), None)
            self.b.Remove(it)
        r.items = []

    def save(self):
        b = self.b
        b.BuildConnectivity()
        pcbnew.ZONE_FILLER(b).Fill(b.Zones())
        src = self.B.path
        if self.out.resolve() != src.resolve():               # the rules live in the project: keep them beside the copy
            for ext in ('.kicad_pro', '.kicad_dru'):
                if src.with_suffix(ext).exists():
                    shutil.copy(src.with_suffix(ext), self.out.with_suffix(ext))
        pcbnew.SaveBoard(str(self.out), b)

    def drc(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep = Path(tmp) / 'drc.json'
            try:
                subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--output', str(rep), str(self.out)],
                               capture_output=True, text=True, timeout=900)
                return json.loads(rep.read_text())
            except (OSError, ValueError, subprocess.TimeoutExpired) as e:
                self.R.log(f'DRC did not run: {e}')
                return None

    def mine(self, v):
        return [self.by_uuid[i.get('uuid')] for i in v.get('items', []) if i.get('uuid') in self.by_uuid]

    def summary(self, j):
        if j is None:
            return {'ran': False}
        errors, warnings, detail = {}, {}, []
        ox, oy = self.B.bbox[0], self.B.bbox[1]
        for v in j.get('violations', []):
            d = errors if v.get('severity') == 'error' else warnings
            d[v['type']] = d.get(v['type'], 0) + 1
            if v.get('severity') == 'error':
                detail.append({'type': v['type'], 'description': v.get('description', ''), 'router_copper': bool(self.mine(v)),
                               'items': [{'what': i.get('description', ''), 'x': round(i['pos']['x'] - ox, 3), 'y': round(i['pos']['y'] - oy, 3)}
                                         for i in v.get('items', [])]})
        un = [{'items': [{'what': i.get('description', ''), 'x': round(i['pos']['x'] - ox, 3), 'y': round(i['pos']['y'] - oy, 3)}
                         for i in u.get('items', [])]} for u in j.get('unconnected_items', [])]
        return {'ran': True, 'errors': errors, 'warnings': warnings, 'error_count': sum(errors.values()),
                'errors_on_router_copper': sum(1 for d in detail if d['router_copper']), 'unconnected_count': len(un),
                'error_detail': detail, 'unconnected': un, 'coordinates': 'board millimetres from the top-left corner of the outline'}


REPAIRABLE = {'clearance', 'shorting_items', 'tracks_crossing', 'hole_clearance', 'copper_edge_clearance', 'hole_to_hole',
              'items_not_allowed', 'track_dangling', 'via_dangling', 'solder_mask_bridge', 'track_width', 'annular_width'}


def repair(router, out, j):
    """Route again, with a larger margin, the nets whose router-made copper a violation names. True if anything changed."""
    R = router
    trees, fans = set(), []
    for v in j.get('violations', []):
        if v['type'] not in REPAIRABLE or (v.get('severity') != 'error' and 'dangling' not in v['type']):
            continue
        routes = out.mine(v)
        r = next((r for r in routes if r.tag in ('signals', 'power', 'repair')), None) or next((r for r in routes if r.tag == 'fanout'), None)
        if r is None:
            continue
        if r.tag == 'fanout':
            fans.append(r)
        else:
            trees.add(r.net)
    changed = False
    done = set()
    for r in fans:
        net = r.net
        if r not in net.routes:
            continue
        end = r.path[-1][1:]
        group = [q for q in net.routes if q.tag == 'fanout' and q.path[-1][1:] == end]
        pads = []
        for q in group:
            out.unwrite(q)
            for o in q.obs:
                R.M.remove(o)
            net.routes.remove(q)
            net.plane_done.discard(q.joins[0])
            pads.append((net, net.pads[q.joins[0]]))
        R.via_users.pop((net.code, end[0], end[1]), None)
        R.fanout(pads, extra=0.04)
        changed = True
    for net in trees:
        if net.extra >= 0.09:
            continue
        net.extra += 0.03
        for r in list(net.routes):
            if r.tag in ('signals', 'power', 'repair'):
                out.unwrite(r)
                r.rippable = True
        rips, frozen = net.rips, net.frozen
        R.rip(net)
        net.rips, net.frozen = rips, frozen
        fails = R.route_tree(net, R.layers(), tag=net.stage)
        if fails:
            R.unrouted[net.code] = [(a, b, 'no path after a design-rule repair') for a, b in fails]
            R.last_resort([net])
        else:
            R.unrouted.pop(net.code, None)
        changed = True
    # A pad or via the fill left unconnected: try a track between the two items the checker names.
    for u in j.get('unconnected_items', []):
        items = u.get('items', [])
        if len(items) != 2:
            continue
        m = re.search(r'\[([^\]]+)\]', items[0].get('description', ''))
        net = R.B.by_name.get(m.group(1)) if m else None
        if net is None or (net.code, 'link') in done or net.code in R.unrouted and not net.plane:
            continue
        if R.link(net, items[0], items[1]):
            changed = True
    return changed


def write_report(router, out, drc, path, started):
    R, B = router, router.B
    ox, oy = B.bbox[0], B.bbox[1]
    mm = lambda v, o: round(v / 1e6 - o, 4)
    back = B.cu[-1]
    nets, vias, back_tracks = {}, [], []
    for net in sorted(B.nets.values(), key=lambda n: n.name):
        if not net.routes:
            continue
        layers = sorted({B.lname[s[0]] for r in net.routes for s in r.segs})
        nets[net.name] = {'class': net.cls, 'length_mm': round(sum(r.length() for r in net.routes), 3), 'layers': layers,
                          'vias': sum(len(r.vias) for r in net.routes), 'stage': net.stage,
                          'complete': net.code not in R.unrouted}
        if net.extra:
            nets[net.name]['extra_clearance_mm'] = round(net.extra, 3)
        for r in net.routes:
            for (x, y) in r.vias:
                vias.append({'net': net.name, 'x': mm(x, ox), 'y': mm(y, oy), 'for': r.tag})
            for (layer, x1, y1, x2, y2, w) in r.segs:
                if layer == back and len(B.cu) > 1:
                    back_tracks.append({'net': net.name, 'x1': mm(x1, ox), 'y1': mm(y1, oy), 'x2': mm(x2, ox), 'y2': mm(y2, oy),
                                        'length_mm': round(math.hypot(x2 - x1, y2 - y1) / 1e6, 3)})
    unrouted = [{'net': B.nets[c].name, 'from': a, 'to': b, 'reason': why} for c, lst in sorted(R.unrouted.items()) for a, b, why in lst]
    routable = [n for n in B.nets.values() if n.stage != 'none']
    rep = {
        'board': str(B.path), 'output': str(out.out), 'generated_by': 'tools/route_p4.py',
        'run_time_s': round(time.time() - started, 1),
        'settings': {'grid_mm': B.grid.gm, 'search': 'C kernel' if R.M.kernel is not None else 'Python', 'stages': list(R.args.stages),
                     'routing_layers': [B.lname[l] for l in B.rlayers], 'last_resort_layers': [B.lname[l] for l in B.last_resort],
                     'states_expanded': R.M.expansions},
        'totals': {'nets': len(routable), 'nets_complete': sum(1 for n in routable if n.code not in R.unrouted and (n.routes or not R.apart(n) or n.plane)),
                   'unrouted_connections': len(unrouted), 'vias': len(vias), 'plane_vias': sum(1 for v in vias if v['for'] == 'fanout'),
                   'track_length_mm': round(sum(v['length_mm'] for v in nets.values()), 1),
                   'back_layer_tracks': len(back_tracks), 'back_layer_length_mm': round(sum(t['length_mm'] for t in back_tracks), 2),
                   'rip_ups': sum(n.rips for n in B.nets.values())},
        'pairs': R.pair_report, 'notes': R.notes, 'unrouted': unrouted, 'back_layer_tracks': back_tracks,
        'nets': nets, 'vias': vias, 'drc': drc,
        'coordinates': 'board millimetres, origin at the top-left corner of the outline, front view',
    }
    Path(path).write_text(json.dumps(rep, indent=1))
    return rep


def main():
    ap = argparse.ArgumentParser(description='Route the ESP32-P4 beta board.')
    ap.add_argument('--board', default=str(DEFAULT_BOARD))
    ap.add_argument('--out', default=None, help='where to write the routed board (default: in place)')
    ap.add_argument('--grid', type=float, default=0.05, help='grid pitch in mm')
    ap.add_argument('--stages', default='pairs,rf,fanout,power,signals', help='comma-separated stages to run')
    ap.add_argument('--time-limit', type=float, default=900.0, help='seconds after which no more rip-up is tried')
    ap.add_argument('--restart', action='store_true', help='start again from the saved unrouted copy')
    ap.add_argument('--no-drc', action='store_true', help='do not run the design-rule check')
    ap.add_argument('--no-ripup', action='store_true', help='route each net once, without ripping others up')
    ap.add_argument('--drc-rounds', type=int, default=3, help='repair rounds after the design-rule check')
    ap.add_argument('--python-search', action='store_true', help='use the Python search even if a C compiler is present')
    ap.add_argument('--report', default=None, help='where to write the JSON report')
    ap.add_argument('--verbose', action='store_true', help='log every net as it is routed')
    args = ap.parse_args()
    args.stages = [s.strip() for s in args.stages.split(',') if s.strip()]
    started = time.time()

    def log(msg):
        print(f'[{time.time() - started:6.1f}s] {msg}', flush=True)

    board_path = Path(args.board).resolve()
    out_path = Path(args.out).resolve() if args.out else board_path
    stem = board_path.name[:-len('.kicad_pcb')] if board_path.name.endswith('.kicad_pcb') else board_path.stem
    unrouted = board_path.with_name(stem + '.unrouted.kicad_pcb')
    if not board_path.exists():
        raise SystemExit(f'route_p4: no board at {board_path}')
    if args.restart and unrouted.exists():
        shutil.copy(unrouted, board_path)
        log(f'restarted from {unrouted.name}')
    board = Board(board_path, args.grid, log)
    if out_path == board_path and (not unrouted.exists() or len(board.b.GetTracks()) == 0):
        shutil.copy(board_path, unrouted)
        log(f'unrouted board saved as {unrouted.name}')
    log(f'{len(board.pads)} pads, {len(board.nets)} nets, {len(board.existing)} existing tracks and vias; '
        f"layers {', '.join(board.lname[l] for l in board.rlayers)}")
    maps = Maps(board, None if args.python_search else load_kernel())
    if maps.kernel is None:
        log('no C compiler: searching in Python, which is slow')
    router = Router(board, maps, args, log)
    router.run()
    out = Output(router, out_path)
    out.write()
    out.save()
    log(f'routed board written to {out_path}')
    drc = {'ran': False}
    if not args.no_drc:
        for rnd in range(args.drc_rounds + 1):
            j = out.drc()
            drc = out.summary(j)
            if j is None:
                break
            log(f"DRC: {drc['error_count']} errors ({drc['errors_on_router_copper']} on router copper), {drc['unconnected_count']} unconnected "
                f"{dict(drc['errors'])}")
            if rnd == args.drc_rounds or not repair(router, out, j):
                break
            out.write()
            out.save()
    rep_path = Path(args.report) if args.report else out_path.with_name(
        (out_path.name[:-len('.kicad_pcb')] if out_path.name.endswith('.kicad_pcb') else out_path.stem) + '.route-report.json')
    rep = write_report(router, out, drc, rep_path, started)
    t = rep['totals']
    log(f"{t['nets_complete']} of {t['nets']} nets complete, {t['unrouted_connections']} connections unrouted, {t['vias']} vias "
        f"({t['plane_vias']} to planes), {t['back_layer_tracks']} back-layer tracks, {t['track_length_mm']} mm of track")
    for u in rep['unrouted']:
        log(f"  unrouted: {u['net']} {u['from']} - {u['to']}: {u['reason']}")
    log(f'report written to {rep_path}')


if __name__ == '__main__':
    main()
