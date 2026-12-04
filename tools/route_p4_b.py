"""Route the ESP32-P4 beta board: the geometry-exact, quality-first router (attempt B).

What it does. Reads a placed, unrouted KiCad board and writes a routed copy. Everything comes from the board
file and its project: the outline and openings, pads with their true shapes, existing tracks and vias (kept),
zones, rule areas (the board's and the footprints' own), and the net classes with their widths, clearances,
via sizes and differential-pair width and gap. Nothing about the board is written into this script.

Why it is built this way. No autorouter can be installed here, so this is one. It favours clean copper over
speed:

- Obstacles are exact. Every pad, track, via, hole, edge and keep-out is a signed-distance shape. Each copper
  layer carries a distance field sampled on a fine lattice (0.05 mm): at every lattice point the distance to the
  nearest copper and to the nearest copper of a second net. A track of any width and any net is legal at a point
  if the field there exceeds its half width, so one field serves every width, neck-down included.
- Tracks run on that lattice in 0, 45 and 90 degree moves only, found by an A* search whose state includes
  the heading, so a bend is never sharper than 45 degrees and every bend costs something. Fine pads (the module's
  edge pads, the 0.35 mm connector) leave straight along their own axis before the search may turn, and that
  first stretch is reserved for them from the start so that a neighbour cannot wall them in.
- Pad centres rarely lie on a lattice, so the first and last segments are re-fitted to end exactly on the pad
  centre, and every finished connection is checked again against the exact shapes, off the lattice.
- Copper already on the board is kept and used: a pad that a locked track reaches counts as connected, a pair
  that is already routed is left alone, and the free end of a locked track or a locked via is a place to go on
  from (tools/route_p4_camera.py hands the camera connector over this way).
- Order: differential pairs first (routed as one fat centre line, then split into the two coupled tracks), the
  radio feed, the very short hops of every net, the other short nets, a via beside every ground and 3.3 V pad
  down to its plane, then the long nets. Each search may use the front and the inner signal layer and weighs a
  via against the detour that avoids it; the back is a last resort, in straight east-west runs only, each
  reported. A net that cannot get through may rip up the nets in its way (all or nothing), a small group of
  nets that block each other is tried in other orders, and if nets are still left the whole routing starts
  again with those first; the best attempt is kept.
- The 3.3 V pour shares its layer with tracks, which can cut it into pieces. The pieces that hold vias are
  found and joined by tracks on the other layers.
- After routing it saves and runs KiCad's own DRC the way tools/build_p4_board.py does (kicad-cli refills the
  zones and saves them), repairs what it can (rips up and re-routes the nets named in a violation, bridges
  copper islands), and reports what is left by type and place.
- From the custom rules file it takes what it can use: layers where tracks are disallowed (an error: never; a
  warning: last resort), a wider clearance round one class's tracks, hole clearances, a pair's allowed skew.
- Supply copper laid before it runs (tools/route_p4_power.py: existing tracks at least TAP_WIDTH wide) is kept,
  may be joined anywhere along its length, and is where a plane pad's stub ends if it is nearer than a new via.
- Round an area that is free of copper on every layer (the antenna) only ground comes within GROUND_EDGE, on
  every layer. The radio-frequency nets are let in on the front, round their own parts' pads, and the opening is
  closed behind them.
- A branch of a supply net that feeds milliamps (light_ref says which pads those are) is a LIGHT_WIDTH track.
  A connection that carries a supply load's current never ends on such a branch: it is made from full-width
  copper to full-width copper (Router.group_terms, heavy).
- The back is kept for the last attempt, and a net that ended there is routed again at the end without it.
- The board is read in an order that does not depend on the file's, and the nets are numbered by name, not by KiCad's
  codes (which follow the file's order), so that the same circuit routes the same way however KiCad saved it.

The search core is a small piece of C compiled at first use (gcc or cc, cached beside the system's temporary
files) and called through ctypes; without a compiler the same algorithm runs in Python on a coarser lattice.

Outputs: the routed board (never the input), a copy of the project file beside it so DRC sees the same rules,
and a JSON report: per net length, layers and vias; via positions; back-layer tracks; what is not routed; the
DRC summary; run time.

Run:  python3 tools/route_p4_b.py [--board hardware/beta/p4/gxb.kicad_pcb] [--out hardware/beta/p4/gxb.routed-b.kicad_pcb]
      [--grid 0.05] [--time-limit 1200] [--attempts 6] [--no-drc] [--quiet]
"""
import argparse
import ctypes
import hashlib
import heapq
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pcbnew
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BOARD = ROOT / 'hardware/beta/p4/gxb.kicad_pcb'
DEFAULT_OUT = ROOT / 'hardware/beta/p4/gxb.routed-b.kicad_pcb'

# Search costs, in millimetres of front-layer track. They are preferences, not rules.
VIA_COST = 8.0            # a via is worth this much detour on the front
STUB_VIA_COST = 1.0       # beside a plane pad: a new via rather than a shared one once sharing costs this much more track
TURN_COST = 0.12          # each 45 degree bend
INNER_COST = 1.15         # a millimetre on the inner signal layer
BACK_COST = 4.0           # a millimetre on the back, the visible face
SOFT_COST = 0.6           # per lattice step inside another routed net's clearance, when looking for what to rip up
UNDER_PART_PEN = 3        # extra cost (sixteenths per step) under a part with a ring of pads, such as the module
LONG_GAP, GREEDY = 12.0, 1.4    # connections longer than this (mm) search with the remaining distance weighted so
SHORT_HOP = 2.5           # connections no longer than this are made before anything else
                          # (3.8 was tried on December 2, and a first round at 1.6: both left more nets open on this board.)
SHORT_SPAN = 6.0          # nets no larger than this are routed before the plane vias are placed
STUB_BEYOND = 0.30        # a fine pad's straight escape runs this far beyond the pad's end
RESERVE = 0.90            # and this much beyond the pad's end is kept for it where nothing fixed is in the way
CORRIDOR = 1.6            # how far in front of a fine pad other copper is unwelcome
CORRIDOR_HALF = 0.5       # and how far to each side of the pad's axis
END_ROOM = 1.5            # round the free end of a fine existing track a plane pad's via is unwelcome within this
CORRIDOR_PEN = 48         # the cost at the pad's end, falling to nothing at the far end: per unit, a quarter millimetre
                          # for a via and a sixteenth more per millimetre for a track
AXIS_ASPECT = 1.4         # a pad this much longer than wide leaves along its long axis
PAD_VIA_GAP = 0.15        # a via stays this far from any pad's copper: the board is hand soldered
LATTICE_MARGIN = 0.010    # added to every lattice clearance test: the chord between lattice points, and the 5 um by
                          # which KiCad's DRC draws a rounded pad corner outside its true arc
EXACT_MARGIN = 0.004      # the exact check asks for this much more than the rule, for the same reason
LIGHT_WIDTH = 0.2         # a branch of a plane net that feeds milliamps only may be this narrow (see Router.light_pad)
LIGHT_CAP_PAD = 0.45      # mm2: a capacitor pad no larger than this is an 0402's
NECK = 0.75               # a supply connection that does not fit at its class width may be this fraction of it (Router.neck)
TAP_WIDTH = 0.35          # existing tracks at least this wide are supply copper laid by rule (tools/route_p4_power.py): a new
                          # track may join them anywhere along their length, and their pads stay places to start from.
                          # Narrower existing tracks are fan-out: only their free ends are gone on from.
GROUND_EDGE = 1.5         # round an area that is free of copper on every layer (the printed antenna's keep-out) only ground
                          # comes closer than this: no other net's track or via, on any layer
GROUND_EDGE_ROOM = 0.75   # except this far round the pads of the antenna's own feed and matching parts
EPS = 1e-6
DIRS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))      # x right, y down
INF = 1e30

C_SOURCE = r'''
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define MAXRL 4
typedef struct {
    int32_t nx, ny, nfl, nrl;
    float *d1, *d2; int32_t *n1;
    float *s1, *s2; int32_t *sn1;
    float *hole, *shole, *padd;
    uint8_t *pen;
    int32_t rl_field[MAXRL]; int32_t rl_dirmask[MAXRL]; double rl_cost[MAXRL];
    double step, r_track, r_via, hole_need, pad_need;
    double via_cost, turn_cost, soft_cost, pen_step, pen_via, hweight;
    int32_t own1, own2, allow_via, goal_via, soft;
    int32_t x0, y0, x1, y1, max_expand;
} P;
typedef struct { float f, g; int32_t s; } HE;
static float *G; static uint8_t *PAR, *SRCM, *TGTM, *FLV, *VIAC, *CLOSED;
static int32_t *TOUCH, *QUE, *VTOUCH; static int64_t ntouch, captouch, NNODE, nvt;
static HE *heap; static int64_t nheap, capheap;
static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1}, DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};

int rt_init(int nx, int ny, int nrl) {
    int64_t nn = (int64_t)nx * ny * nrl, ns = nn * 9 + 1, i;
    free(G); free(PAR); free(SRCM); free(TGTM); free(FLV); free(TOUCH); free(QUE); free(heap); free(VIAC); free(VTOUCH); free(CLOSED);
    G = malloc(ns * sizeof(float)); PAR = malloc(ns); SRCM = calloc(nn, 1); TGTM = calloc(nn, 1); FLV = calloc(nn, 1);
    QUE = malloc(nn * sizeof(int32_t)); VIAC = calloc((int64_t)nx * ny, 1); VTOUCH = malloc((int64_t)nx * ny * sizeof(int32_t)); CLOSED = calloc(ns, 1);
    captouch = 1 << 20; TOUCH = malloc(captouch * sizeof(int32_t));
    capheap = 1 << 20; heap = malloc(capheap * sizeof(HE));
    if (!G || !PAR || !SRCM || !TGTM || !FLV || !TOUCH || !QUE || !heap || !VIAC || !VTOUCH || !CLOSED) return -1;
    for (i = 0; i < ns; i++) G[i] = 1e30f;
    memset(PAR, 0xFF, ns); NNODE = nn;
    return 0;
}
static inline float eff(const P *p, int fl, int x, int y) {
    int64_t i = ((int64_t)fl * p->ny + y) * p->nx + x; int n = p->n1[i];
    return (n == p->own1 || n == p->own2) ? p->d2[i] : p->d1[i];
}
static inline float seff(const P *p, int fl, int x, int y) {
    int64_t i = ((int64_t)fl * p->ny + y) * p->nx + x; int n = p->sn1[i];
    return (n == p->own1 || n == p->own2) ? p->s2[i] : p->s1[i];
}
static inline int trk(const P *p, int fl, int x, int y) {          /* 0 blocked, 1 free, 2 free but for routed nets */
    if (eff(p, fl, x, y) > p->r_track) return 1;
    if (p->soft && seff(p, fl, x, y) > p->r_track) return 2;
    return 0;
}
static inline int via_ok(const P *p, int x, int y) {
    int64_t i = (int64_t)y * p->nx + x; int res = 1, fl;
    if (p->padd[i] <= p->pad_need) return 0;
    if (p->hole[i] <= p->hole_need) { if (p->soft && p->shole[i] > p->hole_need) res = 2; else return 0; }
    for (fl = 0; fl < p->nfl; fl++) {
        if (eff(p, fl, x, y) > p->r_via) continue;
        if (p->soft && seff(p, fl, x, y) > p->r_via) { res = 2; continue; }
        return 0;
    }
    return res;
}
static inline int via_cached(const P *p, int x, int y) {       /* via_ok, remembered for the length of one search */
    int64_t i = (int64_t)y * p->nx + x;
    if (!VIAC[i]) { VIAC[i] = (uint8_t)(via_ok(p, x, y) + 1); VTOUCH[nvt++] = (int32_t)i; }
    return VIAC[i] - 1;
}
static void push(float f, float g, int32_t s) {
    int64_t i;
    if (nheap == capheap) { capheap *= 2; heap = realloc(heap, capheap * sizeof(HE)); }
    i = nheap++;
    while (i > 0) { int64_t q = (i - 1) / 2; if (heap[q].f <= f) break; heap[i] = heap[q]; i = q; }
    heap[i].f = f; heap[i].g = g; heap[i].s = s;
}
static HE pop(void) {
    HE top = heap[0], last = heap[--nheap]; int64_t i = 0;
    for (;;) {
        int64_t c = 2 * i + 1;
        if (c >= nheap) break;
        if (c + 1 < nheap && heap[c + 1].f < heap[c].f) c++;
        if (heap[c].f >= last.f) break;
        heap[i] = heap[c]; i = c;
    }
    heap[i] = last;
    return top;
}
static void touch(int32_t s) {
    if (ntouch == captouch) { captouch *= 2; TOUCH = realloc(TOUCH, captouch * sizeof(int32_t)); }
    TOUCH[ntouch++] = s;
}
/* Is any source connected to any target through free lattice points at all?  A cheap flood from the targets. */
int rt_reach(const P *p, const int32_t *src, int nsrc, const int32_t *dst, int ndst) {
    int64_t head = 0, tail = 0, i; int found = 0, k, d;
    int nx = p->nx, ny = p->ny;
    for (k = 0; k < nsrc; k++) FLV[((int64_t)src[6 * k] * ny + src[6 * k + 2]) * nx + src[6 * k + 1]] = 2;
    for (k = 0; k < ndst; k++) {
        int64_t n = ((int64_t)dst[4 * k] * ny + dst[4 * k + 2]) * nx + dst[4 * k + 1];
        if (FLV[n] == 2) found = 1;
        if (FLV[n] == 0) { FLV[n] = 1; QUE[tail++] = (int32_t)n; }
    }
    while (head < tail && !found) {
        int64_t n = QUE[head++]; int x = n % nx, y = (n / nx) % ny, l = n / ((int64_t)nx * ny);
        int fl = p->rl_field[l];
        for (d = 0; d < 8 && !found; d++) {
            int xx = x + DX[d], yy = y + DY[d]; int64_t m;
            if (!(p->rl_dirmask[l] >> d & 1)) continue;
            if (xx < p->x0 || xx > p->x1 || yy < p->y0 || yy > p->y1) continue;
            m = ((int64_t)l * ny + yy) * nx + xx;
            if (FLV[m] == 1) continue;
            if (FLV[m] == 2) { found = 1; break; }
            if (!trk(p, fl, xx, yy)) continue;
            FLV[m] = 1; QUE[tail++] = (int32_t)m;
        }
        if (p->allow_via && !found && via_ok(p, x, y)) {
            int l2;
            for (l2 = 0; l2 < p->nrl; l2++) {
                int64_t m = ((int64_t)l2 * ny + y) * nx + x;
                if (l2 == l || FLV[m] == 1 || !p->rl_dirmask[l2]) continue;
                if (FLV[m] == 2) { found = 1; break; }
                FLV[m] = 1; QUE[tail++] = (int32_t)m;
            }
        }
    }
    for (i = 0; i < tail; i++) FLV[QUE[i]] = 0;
    for (k = 0; k < nsrc; k++) FLV[((int64_t)src[6 * k] * ny + src[6 * k + 2]) * nx + src[6 * k + 1]] = 0;
    return found;
}
/* src: l, x, y, heading (8 = none), first-move mask, start cost in micrometres.  dst: l, x, y, arrival mask.
   out: l, x, y per lattice point from source to target; with goal_via the last entry has l = -1 (the via).
   Returns the number of points, -1 if there is no path, -2 if the expansion limit was reached. */
int rt_route(const P *p, const int32_t *src, int nsrc, const int32_t *dst, int ndst, int32_t *out, int maxout, double *cost) {
    int nx = p->nx, ny = p->ny, k, d, result = -1;
    int64_t GOAL = NNODE * 9, goalpar = -1, i; int32_t fin = -1; int viagoal = 0;
    int tx0 = 1 << 30, tx1 = -1, ty0 = 1 << 30, ty1 = -1; long expanded = 0;
    double mincost = 1e9, diag = p->step * 1.41421356237;
    for (k = 0; k < p->nrl; k++) if (p->rl_cost[k] < mincost) mincost = p->rl_cost[k];
    nheap = 0; ntouch = 0; nvt = 0;
    for (k = 0; k < ndst; k++) {
        const int32_t *t = dst + 4 * k;
        TGTM[((int64_t)t[0] * ny + t[2]) * nx + t[1]] |= (uint8_t)t[3];
        if (t[1] < tx0) tx0 = t[1];
        if (t[1] > tx1) tx1 = t[1];
        if (t[2] < ty0) ty0 = t[2];
        if (t[2] > ty1) ty1 = t[2];
    }
    for (k = 0; k < nsrc; k++) {
        const int32_t *t = src + 6 * k; int64_t n = ((int64_t)t[0] * ny + t[2]) * nx + t[1];
        int32_t s = (int32_t)(n * 9 + t[3]); float g = t[5] * 1e-3f;
        if (t[3] == 8) SRCM[n] = (uint8_t)t[4];
        if (g < G[s]) { if (G[s] > 1e29f) touch(s); G[s] = g; PAR[s] = 0xFF; push(g, g, s); }
    }
    while (nheap) {
        HE e = pop(); int32_t s = e.s; int64_t n; int x, y, l, dir, fl, mask; float g;
        if (s == GOAL) { fin = (int32_t)goalpar; viagoal = 1; result = 0; *cost = e.g; break; }
        if (e.g > G[s] || CLOSED[s]) continue;
        CLOSED[s] = 1;                      /* expanded once only: with a weighted heuristic this bounds the work */
        g = e.g; dir = s % 9; n = s / 9; x = n % nx; y = (n / nx) % ny; l = n / ((int64_t)nx * ny); fl = p->rl_field[l];
        if (TGTM[n] && ((dir < 8 && (TGTM[n] >> dir & 1)) || (dir == 8 && TGTM[n] == 0xFF && PAR[s] != 0xFF))) {
            fin = s; result = 0; *cost = g; break;
        }
        if (++expanded > p->max_expand) { result = -2; break; }
        if (p->goal_via && PAR[s] != 0xFF && (d = via_cached(p, x, y)) != 0) {
            float gg = g + (float)(p->via_cost + (d == 2 ? 12 * p->soft_cost : 0) + (p->pen ? p->pen[((int64_t)fl * ny + y) * nx + x] * p->pen_via : 0));
            if (gg < G[GOAL]) { if (G[GOAL] > 1e29f) touch((int32_t)GOAL); G[GOAL] = gg; goalpar = s; push(gg, gg, (int32_t)GOAL); }
        }
        if (dir < 8) mask = (1 << dir) | (1 << ((dir + 1) & 7)) | (1 << ((dir + 7) & 7));
        else mask = (PAR[s] == 0xFF) ? SRCM[n] : 0xFF;
        mask &= p->rl_dirmask[l];
        for (d = 0; d < 8; d++) {
            int xx, yy, t; int32_t ns; float gg, f; double c;
            if (!(mask >> d & 1)) continue;
            xx = x + DX[d]; yy = y + DY[d];
            if (xx < p->x0 || xx > p->x1 || yy < p->y0 || yy > p->y1) continue;
            t = trk(p, fl, xx, yy);
            if (!t) continue;
            c = ((d & 1) ? diag : p->step) * p->rl_cost[l];
            if (t == 2) c += p->soft_cost;
            if (p->pen) c += p->pen[((int64_t)fl * ny + yy) * nx + xx] * p->pen_step;
            if (dir < 8 && d != dir) c += p->turn_cost;
            gg = g + (float)c;
            ns = (int32_t)((((int64_t)l * ny + yy) * nx + xx) * 9 + d);
            if (gg < G[ns] && !CLOSED[ns]) {
                int ax = xx < tx0 ? tx0 - xx : (xx > tx1 ? xx - tx1 : 0), ay = yy < ty0 ? ty0 - yy : (yy > ty1 ? yy - ty1 : 0);
                int mn = ax < ay ? ax : ay, mx = ax < ay ? ay : ax;
                if (G[ns] > 1e29f) touch(ns);
                G[ns] = gg; PAR[ns] = (uint8_t)dir;
                f = p->goal_via ? gg : gg + (float)(((mx - mn) * p->step + mn * diag) * mincost * p->hweight);
                push(f, gg, ns);
            }
        }
        if (p->allow_via && !(dir == 8 && PAR[s] != 0xFF)) {
            int v = via_cached(p, x, y), l2;
            if (v) for (l2 = 0; l2 < p->nrl; l2++) {
                int32_t ns; float gg;
                if (l2 == l || !p->rl_dirmask[l2]) continue;
                ns = (int32_t)((((int64_t)l2 * ny + y) * nx + x) * 9 + 8);
                gg = g + (float)(p->via_cost + (v == 2 ? 12 * p->soft_cost : 0) + (p->pen ? p->pen[((int64_t)fl * ny + y) * nx + x] * p->pen_via : 0));
                if (gg < G[ns] && !CLOSED[ns]) {
                    int ax = x < tx0 ? tx0 - x : (x > tx1 ? x - tx1 : 0), ay = y < ty0 ? ty0 - y : (y > ty1 ? y - ty1 : 0);
                    int mn = ax < ay ? ax : ay, mx = ax < ay ? ay : ax;
                    if (G[ns] > 1e29f) touch(ns);
                    G[ns] = gg; PAR[ns] = (uint8_t)(0x80 | (l << 4) | dir);
                    push(gg + (float)(((mx - mn) * p->step + mn * diag) * mincost * p->hweight), gg, ns);
                }
            }
        }
    }
    if (result == 0) {
        int cnt = 0; int32_t s = fin;
        if (viagoal) {
            int64_t n = s / 9;
            if (cnt + 3 <= maxout) { out[cnt] = -1; out[cnt + 1] = n % nx; out[cnt + 2] = (n / nx) % ny; } cnt += 3;
        }
        for (;;) {
            int64_t n = s / 9; int dir = s % 9, x = n % nx, y = (n / nx) % ny, l = n / ((int64_t)nx * ny); uint8_t pr = PAR[s];
            if (cnt + 3 <= maxout) { out[cnt] = l; out[cnt + 1] = x; out[cnt + 2] = y; } cnt += 3;
            if (pr == 0xFF) break;
            if (pr & 0x80) s = (int32_t)((((int64_t)((pr >> 4) & 7) * ny + y) * nx + x) * 9 + (pr & 0xF));
            else s = (int32_t)((((int64_t)l * ny + (y - DY[dir])) * nx + (x - DX[dir])) * 9 + pr);
        }
        if (cnt > maxout) result = -3;
        else {
            int np = cnt / 3, a;
            for (a = 0; a < np / 2; a++) for (k = 0; k < 3; k++) {
                int32_t tmp = out[3 * a + k]; out[3 * a + k] = out[3 * (np - 1 - a) + k]; out[3 * (np - 1 - a) + k] = tmp;
            }
            result = np;
        }
    }
    for (i = 0; i < ntouch; i++) { G[TOUCH[i]] = 1e30f; PAR[TOUCH[i]] = 0xFF; CLOSED[TOUCH[i]] = 0; }
    for (i = 0; i < nvt; i++) VIAC[VTOUCH[i]] = 0;
    for (k = 0; k < ndst; k++) TGTM[((int64_t)dst[4 * k] * ny + dst[4 * k + 2]) * nx + dst[4 * k + 1]] = 0;
    for (k = 0; k < nsrc; k++) SRCM[((int64_t)src[6 * k] * ny + src[6 * k + 2]) * nx + src[6 * k + 1]] = 0;
    return result;
}
'''


class Params(ctypes.Structure):
    _fields_ = ([('nx', ctypes.c_int32), ('ny', ctypes.c_int32), ('nfl', ctypes.c_int32), ('nrl', ctypes.c_int32)]
                + [(n, ctypes.c_void_p) for n in ('d1', 'd2', 'n1', 's1', 's2', 'sn1', 'hole', 'shole', 'padd', 'pen')]
                + [('rl_field', ctypes.c_int32 * 4), ('rl_dirmask', ctypes.c_int32 * 4), ('rl_cost', ctypes.c_double * 4)]
                + [(n, ctypes.c_double) for n in ('step', 'r_track', 'r_via', 'hole_need', 'pad_need',
                                                  'via_cost', 'turn_cost', 'soft_cost', 'pen_step', 'pen_via', 'hweight')]
                + [(n, ctypes.c_int32) for n in ('own1', 'own2', 'allow_via', 'goal_via', 'soft',
                                                 'x0', 'y0', 'x1', 'y1', 'max_expand')])


def compile_core():
    """The C search core as a ctypes library, or None when no compiler is at hand."""
    cc = shutil.which('gcc') or shutil.which('cc') or shutil.which('clang')
    if not cc:
        return None
    tag = hashlib.sha1(C_SOURCE.encode()).hexdigest()[:16]
    cache = Path(tempfile.gettempdir()) / f'route_p4_b_{os.getuid()}'
    so = cache / f'core_{tag}.so'
    try:
        if not so.exists():
            cache.mkdir(parents=True, exist_ok=True)
            src = cache / f'core_{tag}.c'
            src.write_text(C_SOURCE)
            tmp = cache / f'core_{tag}.{os.getpid()}.so'
            subprocess.run([cc, '-O2', '-shared', '-fPIC', '-o', str(tmp), str(src), '-lm'], check=True, capture_output=True)
            os.replace(tmp, so)
        lib = ctypes.CDLL(str(so))
        lib.rt_route.restype = ctypes.c_int
        lib.rt_reach.restype = ctypes.c_int
        lib.rt_init.restype = ctypes.c_int
        return lib
    except (OSError, subprocess.CalledProcessError):
        return None


def py_route(p, F, src, dst, limit):
    """The same search as rt_route in plain Python, for a machine with no C compiler. Slow; use a coarser lattice."""
    nx, ny = p.nx, p.ny
    own = (p.own1, p.own2)

    def eff(fl, x, y, static=False):
        n = (F.sn1 if static else F.n1)[fl, y, x]
        return ((F.s2 if static else F.d2) if n in own else (F.s1 if static else F.d1))[fl, y, x]

    def trk(fl, x, y):
        if eff(fl, x, y) > p.r_track:
            return 1
        return 2 if p.soft and eff(fl, x, y, True) > p.r_track else 0

    def via_ok(x, y):
        res = 1
        if F.padd[y, x] <= p.pad_need:
            return 0
        if F.hole[y, x] <= p.hole_need:
            if p.soft and F.shole[y, x] > p.hole_need:
                res = 2
            else:
                return 0
        for fl in range(p.nfl):
            if eff(fl, x, y) > p.r_via:
                continue
            if p.soft and eff(fl, x, y, True) > p.r_via:
                res = 2
                continue
            return 0
        return res

    tgt = {}
    for l, x, y, m in dst:
        tgt[(l, x, y)] = tgt.get((l, x, y), 0) | m
    tx0, tx1 = (min(t[1] for t in dst), max(t[1] for t in dst)) if dst else (0, 0)
    ty0, ty1 = (min(t[2] for t in dst), max(t[2] for t in dst)) if dst else (0, 0)
    pen_arr = getattr(p, 'pen_arr', None)
    mincost = min(p.rl_cost[k] for k in range(p.nrl))
    diag = p.step * math.sqrt(2)

    def h(x, y):
        if p.goal_via:
            return 0.0
        ax = tx0 - x if x < tx0 else (x - tx1 if x > tx1 else 0)
        ay = ty0 - y if y < ty0 else (y - ty1 if y > ty1 else 0)
        mn, mx = min(ax, ay), max(ax, ay)
        return ((mx - mn) * p.step + mn * diag) * mincost * p.hweight

    g, par, srcm, heap = {}, {}, {}, []
    for l, x, y, d, m, g0 in src:
        s = (l, x, y, d)
        if d == 8:
            srcm[(l, x, y)] = m
        if g0 * 1e-3 < g.get(s, INF):
            g[s] = g0 * 1e-3
            par[s] = None
            heapq.heappush(heap, (g[s] + h(x, y), g[s], s))
    fin, expanded, GOAL = None, 0, (-1, -1, -1, -1)
    while heap:
        f, gs, s = heapq.heappop(heap)
        if s == GOAL:
            fin = s
            break
        if gs > g[s]:
            continue
        l, x, y, d = s
        fl = p.rl_field[l]
        tm = tgt.get((l, x, y), 0)
        if tm and ((d < 8 and tm >> d & 1) or (d == 8 and tm == 0xFF and par[s] is not None)):
            fin = s
            break
        expanded += 1
        if expanded > limit:
            return -2, None, 0.0
        pen = (lambda xx, yy: int(pen_arr[fl, yy, xx])) if pen_arr is not None else (lambda xx, yy: 0)
        v = via_ok(x, y) if (p.goal_via and par[s] is not None) else 0
        if v:
            gg = gs + p.via_cost + (12 * p.soft_cost if v == 2 else 0) + pen(x, y) * p.pen_via
            if gg < g.get(GOAL, INF):
                g[GOAL] = gg
                par[GOAL] = s
                heapq.heappush(heap, (gg, gg, GOAL))
        if d < 8:
            mask = (1 << d) | (1 << ((d + 1) & 7)) | (1 << ((d + 7) & 7))
        else:
            mask = srcm.get((l, x, y), 0xFF) if par[s] is None else 0xFF
        mask &= p.rl_dirmask[l]
        for nd in range(8):
            if not mask >> nd & 1:
                continue
            xx, yy = x + DIRS[nd][0], y + DIRS[nd][1]
            if xx < p.x0 or xx > p.x1 or yy < p.y0 or yy > p.y1:
                continue
            t = trk(fl, xx, yy)
            if not t:
                continue
            c = (diag if nd & 1 else p.step) * p.rl_cost[l] + (p.soft_cost if t == 2 else 0) + pen(xx, yy) * p.pen_step
            if d < 8 and nd != d:
                c += p.turn_cost
            ns = (l, xx, yy, nd)
            if gs + c < g.get(ns, INF):
                g[ns] = gs + c
                par[ns] = s
                heapq.heappush(heap, (g[ns] + h(xx, yy), g[ns], ns))
        if p.allow_via and not (d == 8 and par[s] is not None):
            v = via_ok(x, y)
            if v:
                for l2 in range(p.nrl):
                    if l2 == l or not p.rl_dirmask[l2]:
                        continue
                    ns = (l2, x, y, 8)
                    gg = gs + p.via_cost + (12 * p.soft_cost if v == 2 else 0) + pen(x, y) * p.pen_via
                    if gg < g.get(ns, INF):
                        g[ns] = gg
                        par[ns] = s
                        heapq.heappush(heap, (gg + h(x, y), gg, ns))
    if fin is None:
        return -1, None, 0.0
    out, s = [], fin
    if s == GOAL:
        s = par[GOAL]
        out.append((-1, s[1], s[2]))
    while s is not None:
        out.append(s[:3])
        s = par[s]
    out.reverse()
    return len(out), out, g[fin]


QUIET = False
T0 = time.time()


def log(*a):
    if not QUIET:
        print(f'[{time.time() - T0:6.1f}s]', *a, flush=True)


# ---- exact shapes ---------------------------------------------------------------------------------------
# A shape is a tuple: ('cap', x1, y1, x2, y2, radius) a stadium (a track, a round pad or hole when the ends meet);
# ('rr', cx, cy, hx, hy, rc, cos, sin) a rounded box (inner half sizes, corner radius, rotation);
# ('poly', geometry) an area; ('line', geometry) lines. prim_dist gives the distance from points to its copper.

def prim_dist(prim, X, Y):
    k = prim[0]
    if k == 'cap':
        _, x1, y1, x2, y2, r = prim
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 < 1e-18:
            return np.hypot(X - x1, Y - y1) - r
        t = np.clip(((X - x1) * dx + (Y - y1) * dy) / L2, 0.0, 1.0)
        return np.hypot(X - (x1 + t * dx), Y - (y1 + t * dy)) - r
    if k == 'rr':
        _, cx, cy, hx, hy, rc, c, s = prim
        dx, dy = X - cx, Y - cy
        qx = np.abs(dx * c - dy * s) - hx
        qy = np.abs(dx * s + dy * c) - hy
        return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rc
    Xb, Yb = np.broadcast_arrays(X, Y)
    return shapely.distance(prim[1], shapely.points(Xb.ravel(), Yb.ravel())).reshape(Xb.shape)


def prim_bbox(prim):
    k = prim[0]
    if k == 'cap':
        _, x1, y1, x2, y2, r = prim
        return min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r
    if k == 'rr':
        _, cx, cy, hx, hy, rc, c, s = prim
        ex = abs(hx * c) + abs(hy * s) + rc
        ey = abs(hx * s) + abs(hy * c) + rc
        return cx - ex, cy - ey, cx + ex, cy + ey
    return prim[1].bounds


def polyset_to_shapely(ps):
    polys = []
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        ext = [(o.CPoint(k).x / 1e6, o.CPoint(k).y / 1e6) for k in range(o.PointCount())]
        holes = []
        for j in range(ps.HoleCount(i)):
            hh = ps.Hole(i, j)
            holes.append([(hh.CPoint(k).x / 1e6, hh.CPoint(k).y / 1e6) for k in range(hh.PointCount())])
        if len(ext) >= 3:
            polys.append(Polygon(ext, [q for q in holes if len(q) >= 3]))
    if not polys:
        return None
    g = unary_union([q if q.is_valid else q.buffer(0) for q in polys])
    return None if g.is_empty else g


def octant(dx, dy, tol=1e-4):
    """Index into DIRS of a direction, or None if it is not one of the eight."""
    n = math.hypot(dx, dy)
    if n < 1e-12:
        return None
    a = math.degrees(math.atan2(dy, dx)) / 45.0
    k = round(a)
    return int(k) % 8 if abs(a - k) < tol * 60 else None


def read_dru(path):
    """The few things this router can use from a KiCad custom-rules file: layers where tracks are disallowed (an error:
    never; a warning: last resort), a wider clearance between one class's tracks and other tracks, and a pair's
    largest allowed skew. Anything else in the file is left to DRC."""
    out = dict(forbid=set(), avoid=set(), track_clr={}, skew={}, uncoupled={}, hole_clr=0.0, hole2hole=0.0)
    try:
        text = '\n'.join(l for l in Path(path).read_text().splitlines() if not l.lstrip().startswith('#'))
    except OSError:
        return out
    import re
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', text)
    pos = 0

    def parse():
        nonlocal pos
        items = []
        while pos < len(tokens):
            t = tokens[pos]
            pos += 1
            if t == '(':
                items.append(parse())
            elif t == ')':
                return items
            else:
                items.append(t.strip('"'))
        return items
    num = lambda v: float(re.sub(r'[a-zA-Z]+$', '', v)) * (0.0254 if v.endswith('mil') else 1.0)
    for rule in parse():
        if not isinstance(rule, list) or not rule or rule[0] != 'rule':
            continue
        layer = next((r[1] for r in rule if isinstance(r, list) and r[0] == 'layer'), None)
        sev = next((r[1] for r in rule if isinstance(r, list) and r[0] == 'severity'), 'error')
        cond = next((r[1] for r in rule if isinstance(r, list) and r[0] == 'condition'), '')
        m = re.search(r"A\.NetClass\s*==\s*'([^']+)'", cond)
        for c in (r for r in rule if isinstance(r, list) and r[0] == 'constraint'):
            vals = {v[0]: num(v[1]) for v in c[2:] if isinstance(v, list) and len(v) == 2}
            if c[1] == 'disallow' and 'track' in c[2:] and layer and not cond:
                out['avoid' if sev == 'warning' else 'forbid'].add(layer)
            elif c[1] == 'clearance' and m and 'min' in vals and "B.Type == 'Track'" in cond:
                out['track_clr'][m.group(1)] = vals['min']
            elif c[1] == 'hole_clearance' and 'min' in vals:
                out['hole_clr'] = max(out['hole_clr'], vals['min'])           # whatever holes it names: taken for all
            elif c[1] == 'hole_to_hole' and 'min' in vals:
                out['hole2hole'] = max(out['hole2hole'], vals['min'])
            elif c[1] == 'skew' and m and 'max' in vals:
                out['skew'][m.group(1)] = vals['max']
            elif c[1] == 'diff_pair_uncoupled' and m and 'max' in vals:
                out['uncoupled'][m.group(1)] = vals['max']
    return out


class Net:
    __slots__ = ('code', 'name', 'cls', 'width', 'clr', 'via_d', 'via_drill', 'dp_width', 'dp_gap', 'pads',
                 'plane', 'kind', 'partner', 'track_clr', 'skew_max')


class Pad:
    __slots__ = ('ref', 'num', 'net', 'x', 'y', 'fls', 'prims', 'short', 'long', 'axis', 'out', 'smd', 'hole',
                 'obj', 'fine', 'fpn')

    @property
    def name(self):
        return f'{self.ref}.{self.num}'


class Design:
    """Everything the router needs, read from the board file and its project."""

    def __init__(self, path):
        self.path = Path(path)
        self.board = b = pcbnew.LoadBoard(str(path))
        self.cu = list(b.GetEnabledLayers().CuStack())
        self.lname = [b.GetLayerName(l) for l in self.cu]
        self.nfl = len(self.cu)
        bds = b.GetDesignSettings()
        self.min_track = max(bds.m_TrackMinWidth / 1e6, 0.05)
        self.min_clr = bds.m_MinClearance / 1e6
        self.edge_clr = bds.m_CopperEdgeClearance / 1e6
        self.hole_clr = bds.m_HoleClearance / 1e6
        self.hole2hole = bds.m_HoleToHoleMin / 1e6
        self.max_err = 0.005
        self.dru = read_dru(self.path.with_suffix('.kicad_dru'))
        self.hole_clr = max(self.hole_clr, self.dru['hole_clr'])
        self.hole2hole = max(self.hole2hole, self.dru['hole2hole'])
        self._nets(bds)
        self.statics = []          # (field layer, shape, net code, clearance)
        self.holes = []            # shapes of every drilled hole
        self.viakeep = []          # (shape, gap): where no via centre may come closer than gap + via radius
        self.rules = []            # rule areas: dict(name, geom, layers, tracks, vias, pour)
        self.zones = []            # copper zones: dict(net, layers, geom, area)
        self.kept = []             # existing tracks and vias: dict(kind, net, fl, pts / pos)
        self.pads = []
        self.notes = []
        self.under = []            # boxes inside a ring of pads (under the module)
        self._outline()
        self._footprints()
        self._tracks()
        self._zones()
        self._graphics()
        self._classify()
        self._ground_edge()

    # -- net classes --------------------------------------------------------------------------------------
    def _nets(self, bds):
        # A KiCad 10 board file names a net and does not number it: the loader numbers the nets in the order their
        # names first appear in the file, and that order follows the footprints' random identifiers. The same
        # circuit, built again, came with other net codes, and the codes reached the routing through ties broken by
        # code, sets of codes, the order of self.nets, and cluster_fix's shuffles (seeded with a code): two builds
        # from the same files routed differently (December 3). Here every net has its own code, by name ('' the
        # unconnected net, 0, first); self.netcode and self.kicad translate to and from KiCad's.
        ns = bds.m_NetSettings
        self.nets = {}
        self.default_cls = str(ns.GetDefaultNetclass().GetName())
        by_name = sorted(((str(ni.GetNetname()), int(k)) for k, ni in self.board.GetNetsByNetcode().items()))
        self.netcode = {k: i for i, (_, k) in enumerate(by_name)}            # KiCad's code -> this router's
        self.kicad = {i: k for k, i in self.netcode.items()}                 # this router's code -> KiCad's
        for code, (name, _) in enumerate(by_name):
            n = Net()
            n.code, n.name = code, name
            try:
                nc = ns.GetEffectiveNetClass(n.name) if n.code else ns.GetDefaultNetclass()
            except Exception:                                         # an older binding: fall back to the default class
                nc = ns.GetDefaultNetclass()
            n.cls = str(nc.GetName())
            n.width = max(nc.GetTrackWidth() / 1e6, self.min_track)
            n.clr = max(nc.GetClearance() / 1e6, self.min_clr)
            n.via_d, n.via_drill = nc.GetViaDiameter() / 1e6, nc.GetViaDrill() / 1e6
            n.dp_width = max(nc.GetDiffPairWidth() / 1e6, self.min_track) if nc.HasDiffPairWidth() else n.width
            n.dp_gap = max(nc.GetDiffPairGap() / 1e6, n.clr) if nc.HasDiffPairGap() else n.clr
            n.pads, n.plane, n.kind, n.partner = [], None, 'signal', None
            n.track_clr = max(n.clr, self.dru['track_clr'].get(n.cls, 0.0))       # what other tracks must keep from its tracks
            n.skew_max = self.dru['skew'].get(n.cls, 0.5)
            self.nets[n.code] = n
        self.cmin = min(n.clr for n in self.nets.values())
        self.cmax = max(n.track_clr for n in self.nets.values())

    def clr(self, code):
        return self.nets[code].clr if code in self.nets else self.cmax

    @staticmethod
    def _where(item):
        """A sort key that does not depend on the item's identifier: its kind, layer and bounding box."""
        b = item.GetBoundingBox()
        return (item.GetClass(), item.GetLayer(), b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())

    # -- outline -------------------------------------------------------------------------------------------
    def _outline(self):
        ps = pcbnew.SHAPE_POLY_SET()
        self.board.GetBoardPolygonOutlines(ps, True)
        self.outline = polyset_to_shapely(ps)
        if self.outline is None:
            raise SystemExit('the board has no closed outline on Edge.Cuts')
        self.bbox = self.outline.bounds

    # -- pads ------------------------------------------------------------------------------------------------
    def _pad_prim(self, pad, lid):
        shape = pad.GetShape(lid)
        pos = pad.ShapePos(lid)
        cx, cy = pos.x / 1e6, pos.y / 1e6
        sz = pad.GetSize(lid)
        hx, hy = sz.x / 2e6, sz.y / 2e6
        a = pad.GetOrientation().AsRadians()
        c, s = math.cos(a), math.sin(a)
        if shape == pcbnew.PAD_SHAPE_CIRCLE:
            return ('cap', cx, cy, cx, cy, hx), (2 * hx, 2 * hx, c, s)
        if shape == pcbnew.PAD_SHAPE_RECT:
            return ('rr', cx, cy, hx, hy, 0.0, c, s), (2 * hx, 2 * hy, c, s)
        if shape == pcbnew.PAD_SHAPE_OVAL:
            r = min(hx, hy)
            return ('rr', cx, cy, hx - r, hy - r, r, c, s), (2 * hx, 2 * hy, c, s)
        if shape == pcbnew.PAD_SHAPE_ROUNDRECT:
            r = min(pad.GetRoundRectCornerRadius(lid) / 1e6, hx, hy)
            return ('rr', cx, cy, hx - r, hy - r, r, c, s), (2 * hx, 2 * hy, c, s)
        ps = pcbnew.SHAPE_POLY_SET()
        pad.TransformShapeToPolygon(ps, lid, 0, int(self.max_err * 1e6), pcbnew.ERROR_OUTSIDE)
        g = polyset_to_shapely(ps)
        if g is None:
            return None, None
        return ('poly', g), (2 * hx, 2 * hy, c, s)

    def _footprints(self):
        # KiCad writes a board's items in the order of their identifiers, and those are drawn at random each time
        # the board is built. Read in file order, the same board came in a different order on every build and the
        # router made different choices among equals (found December 2: one build complete, the next not). Every
        # list is therefore sorted by what the item is and where it lies.
        for fp in sorted(self.board.GetFootprints(), key=lambda f: (str(f.GetReference()), f.GetPosition().x, f.GetPosition().y)):
            ref = str(fp.GetReference())
            fpads = []
            for pad in sorted(fp.Pads(), key=lambda q: (str(q.GetNumber()), q.GetPosition().x, q.GetPosition().y, q.GetSize(self.cu[0]).x)):
                attr = pad.GetAttribute()
                net = self.netcode.get(int(pad.GetNetCode()), 0)
                fls = [i for i, lid in enumerate(self.cu) if pad.IsOnLayer(lid)]
                p = Pad()
                p.ref, p.num, p.net, p.obj, p.fpn = ref, str(pad.GetNumber()), net, pad, len(fpads)
                p.x, p.y = pad.GetPosition().x / 1e6, pad.GetPosition().y / 1e6
                p.smd = attr in (pcbnew.PAD_ATTRIB_SMD, pcbnew.PAD_ATTRIB_CONN)
                p.prims, p.axis, p.out, p.fine, p.hole = {}, None, None, False, None
                p.short = p.long = 0.0
                if pad.HasHole():
                    d = pad.GetDrillSize()
                    r = min(d.x, d.y) / 2e6
                    ext = (max(d.x, d.y) - min(d.x, d.y)) / 2e6
                    a = pad.GetOrientation().AsRadians()
                    ux, uy = (math.cos(a), -math.sin(a)) if d.x >= d.y else (math.sin(a), math.cos(a))
                    p.hole = ('cap', p.x - ux * ext, p.y - uy * ext, p.x + ux * ext, p.y + uy * ext, r)
                    self.holes.append(p.hole)
                    for fl in range(self.nfl):
                        self.statics.append((fl, p.hole, net if attr != pcbnew.PAD_ATTRIB_NPTH else 0, self.hole_clr))
                copper = attr != pcbnew.PAD_ATTRIB_NPTH or (pad.GetSize(self.cu[0]).x > pad.GetDrillSize().x + 1000)
                dims = None
                for fl in (fls if copper else []):
                    prim, dm = self._pad_prim(pad, self.cu[fl])
                    if prim is None:
                        continue
                    p.prims[fl] = prim
                    dims = dims or dm
                    self.statics.append((fl, prim, net, self.clr(net)))
                    if fl in (0, self.nfl - 1):
                        self.viakeep.append((prim, PAD_VIA_GAP))
                p.fls = sorted(p.prims)
                if not p.fls:
                    continue
                if dims:
                    w, hgt, c, s = dims
                    p.short, p.long = min(w, hgt), max(w, hgt)
                    if p.smd and p.long >= AXIS_ASPECT * p.short and p.x == p.obj.ShapePos(self.cu[p.fls[0]]).x / 1e6:
                        ax = (c, -s) if w > hgt else (s, c)
                        k = octant(*ax)
                        if k is not None:
                            p.axis = k
                self.pads.append(p)
                fpads.append(p)
                if net:
                    self.nets[net].pads.append(p)
            if fpads:
                cx = (min(q.x for q in fpads) + max(q.x for q in fpads)) / 2
                cy = (min(q.y for q in fpads) + max(q.y for q in fpads)) / 2
                for q in fpads:
                    if q.axis is not None:
                        dx, dy = DIRS[q.axis]
                        proj = ((q.x - cx) * dx + (q.y - cy) * dy) / math.hypot(dx, dy)
                        if abs(proj) < 0.05:
                            q.axis = None                              # a centre pad: no outward side
                        else:
                            q.out = q.axis if proj > 0 else (q.axis + 4) % 8
                            q.fine = True
                self._ring_interior(fpads)
            for z in sorted(fp.Zones(), key=self._where):
                self._zone(z)
            for g in sorted(fp.GraphicalItems(), key=self._where):
                self._graphic(g, fpads)

    def _ring_interior(self, fpads):
        """The area inside a ring of pads (a castellated module): tracks may cross it but it costs a little."""
        ring = [q for q in fpads if q.axis is not None]
        if len(ring) < 16:
            return
        x0, x1 = min(q.x for q in ring), max(q.x for q in ring)
        y0, y1 = min(q.y for q in ring), max(q.y for q in ring)
        m = max(q.long for q in ring) / 2
        if x1 - x0 > 4 * m and y1 - y0 > 4 * m:
            self.under.append((x0 + m, y0 + m, x1 - m, y1 - m))

    # -- existing copper ----------------------------------------------------------------------------------------
    def _tracks(self):
        for t in sorted(self.board.GetTracks(), key=lambda q: (q.Type(), q.GetLayer(), self.netcode.get(int(q.GetNetCode()), 0),
                                                               q.GetStart().x, q.GetStart().y, q.GetEnd().x, q.GetEnd().y,
                                                               q.GetWidth() if q.Type() != pcbnew.PCB_VIA_T else 0)):
            net = self.netcode.get(int(t.GetNetCode()), 0)
            if t.Type() == pcbnew.PCB_VIA_T:
                x, y = t.GetPosition().x / 1e6, t.GetPosition().y / 1e6
                span = [fl for fl, lid in enumerate(self.cu) if t.IsOnLayer(lid)]
                for fl in span:
                    self.statics.append((fl, ('cap', x, y, x, y, t.GetWidth(self.cu[fl]) / 2e6), net, self.clr(net)))
                vd = t.GetWidth(self.cu[span[0]]) / 1e6 if span else 0.0
                hole = ('cap', x, y, x, y, t.GetDrillValue() / 2e6)
                self.holes.append(hole)
                for fl in range(self.nfl):
                    self.statics.append((fl, hole, net, self.hole_clr))
                self.kept.append(dict(kind='via', net=net, x=x, y=y, fls=span, d=vd))
                continue
            if t.GetLayer() not in self.cu:
                continue
            fl = self.cu.index(t.GetLayer())
            if t.Type() == pcbnew.PCB_ARC_T:
                mid, a, e = t.GetMid(), t.GetStart(), t.GetEnd()
                pts = [(a.x / 1e6, a.y / 1e6), (mid.x / 1e6, mid.y / 1e6), (e.x / 1e6, e.y / 1e6)]
            else:
                pts = [(t.GetStart().x / 1e6, t.GetStart().y / 1e6), (t.GetEnd().x / 1e6, t.GetEnd().y / 1e6)]
            tclr = self.nets[net].track_clr if net in self.nets else self.cmax
            for p, q in zip(pts, pts[1:]):
                self.statics.append((fl, ('cap', p[0], p[1], q[0], q[1], t.GetWidth() / 2e6), net, tclr))
            self.kept.append(dict(kind='track', net=net, fl=fl, pts=pts, width=t.GetWidth() / 1e6))

    # -- zones and rule areas -------------------------------------------------------------------------------------
    def _zone(self, z):
        g = polyset_to_shapely(z.Outline())
        if g is None:
            return
        fls = [fl for fl, lid in enumerate(self.cu) if z.IsOnLayer(lid)]
        if z.GetIsRuleArea():
            r = dict(name=str(z.GetZoneName()), geom=g, fls=fls, tracks=bool(z.GetDoNotAllowTracks()),
                     vias=bool(z.GetDoNotAllowVias()), pour=bool(z.GetDoNotAllowZoneFills()))
            self.rules.append(r)
            if r['tracks']:
                for fl in fls:
                    self.statics.append((fl, ('poly', g), 0, 0.0))
            if r['vias'] and fls:
                self.viakeep.append((('poly', g), 0.0))
        else:
            net = self.netcode.get(int(z.GetNetCode()), 0)
            c = z.GetLocalClearance()
            c = c.value() if hasattr(c, 'value') else c                      # an optional in some bindings
            self.zones.append(dict(net=net, fls=fls, geom=g, area=g.intersection(self.outline).area, obj=z,
                                   clr=(c or 0) / 1e6, minw=z.GetMinThickness() / 1e6))

    def _zones(self):
        for z in sorted(self.board.Zones(), key=self._where):
            self._zone(z)
        board_area = self.outline.area
        ground = None
        counts = defaultdict(int)
        for z in self.zones:
            if z['area'] > 0.5 * board_area:
                counts[z['net']] += len(z['fls'])
        if counts:
            ground = max(counts, key=lambda k: counts[k])
        self.ground = ground
        self.plane_fl = {}                    # net code -> inner field layer of its plane
        self.zone_fls = defaultdict(set)      # net code -> every layer it has a large pour on
        for z in self.zones:
            if z['area'] <= 0.5 * board_area or z['net'] not in self.nets:
                continue
            for fl in z['fls']:
                self.zone_fls[z['net']].add(fl)
                if 0 < fl < self.nfl - 1:
                    self.plane_fl.setdefault(z['net'], fl)
        for code, fl in self.plane_fl.items():
            self.nets[code].plane = fl

    def _graphic(self, g, fpads=()):
        if g.GetLayer() not in self.cu:
            return
        fl = self.cu.index(g.GetLayer())
        ps = pcbnew.SHAPE_POLY_SET()
        try:
            g.TransformShapeToPolygon(ps, g.GetLayer(), 0, int(self.max_err * 1e6), pcbnew.ERROR_OUTSIDE)
            geom = polyset_to_shapely(ps)
        except Exception:
            bb = g.GetBoundingBox()
            geom = Polygon([(bb.GetLeft() / 1e6, bb.GetTop() / 1e6), (bb.GetRight() / 1e6, bb.GetTop() / 1e6),
                            (bb.GetRight() / 1e6, bb.GetBottom() / 1e6), (bb.GetLeft() / 1e6, bb.GetBottom() / 1e6)])
        if geom is None:
            return
        net = 0
        try:
            net = self.netcode.get(int(g.GetNetCode()), 0)
        except Exception:
            pass
        # Copper drawn in a footprint that touches its pads (an antenna, a net tie) belongs to those pads. Near
        # them it is left out, so their nets can reach the pads; the pads' own shapes still guard that copper.
        touching = [q for q in fpads if fl in q.prims and geom.distance(shapely.points(q.x, q.y)) < q.long / 2 + 0.05]
        if touching and not net:
            cut = unary_union([shapely.points(q.x, q.y).buffer(q.long / 2 + 1.0) for q in touching])
            geom = geom.difference(cut)
            self.notes.append(f'copper drawing on {self.lname[fl]} in {touching[0].ref} touches its pads; treated as theirs near them')
        if not geom.is_empty:
            self.statics.append((fl, ('poly', geom), net, self.clr(net)))

    def _graphics(self):
        for g in sorted(self.board.GetDrawings(), key=self._where):
            self._graphic(g)

    # -- what kind of net each one is -------------------------------------------------------------------------------
    def _classify(self):
        byname = {n.name: n for n in self.nets.values()}
        self.alias = {}
        for n in list(self.nets.values()):
            if not n.code or not n.pads:
                continue
            low = n.cls.lower()
            if n.plane is not None:
                n.kind = 'plane'
            elif low.startswith('rf'):
                n.kind = 'rf'
            elif 'pow' in low or 'supply' in low:
                n.kind = 'power'
            if n.name.endswith('_P') and (n.name[:-2] + '_N') in byname:
                m = byname[n.name[:-2] + '_N']
                # a pair: the two share a class that is not the default one, or a class made for pairs
                if m.pads and m.cls == n.cls and (n.cls != self.default_cls or 'diff' in low) and n.plane is None:
                    n.kind = m.kind = 'diff'
                    n.partner, m.partner = m.code, n.code
                    # In the distance fields the fixed copper of both nets carries one made-up code, so that the pair's
                    # centre line can pass between its own pads. Their tracks keep their own codes.
                    self.alias[n.code] = self.alias[m.code] = max(self.nets) + 1 + len(self.alias)
        # routing layers: the front, inner layers that are not the ground plane, and the back last
        forbid = {self.lname.index(l) for l in self.dru['forbid'] if l in self.lname}
        self.avoid_fls = {self.lname.index(l) for l in self.dru['avoid'] if l in self.lname}
        if self.nfl > 1:
            self.avoid_fls.add(self.nfl - 1)                 # the back is the visible face: last resort always
        self.route_fls = [0]
        for fl in range(1, self.nfl):
            if (self.plane_fl.get(self.ground) != fl or fl == self.nfl - 1) and fl not in forbid:
                self.route_fls.append(fl)


    def _ground_edge(self):
        """The printed antenna wants a quiet ground edge. Round every area where tracks, vias and pour are all
        forbidden on every copper layer, a band GROUND_EDGE wide is entered in the fields as ground copper with no
        clearance of its own: ground tracks and vias may stand in it (the stitching row does), every other net keeps
        its copper out of it. The nets of the radio-frequency class have to reach the antenna: round the pads of the
        small parts they connect (the feed pad, the matching network) the band is left open, but only on the layers
        those pads are on (the front), and only until the radio-frequency nets are routed (Router.close_doors). On
        the other layers the band is whole: a signal on In2 under the matching parts is as near the antenna as one
        beside them. (Until December 2 the opening was on every layer and EN ran through it on In2, 1.23 mm from
        the keep-out.)"""
        self.ground_edge = None            # the whole band: what tools/check_p4_routing.py holds the board to
        self.ground_doors = []             # (field layer, shape): the openings, to be closed once the rf nets are in
        bare = [r['geom'] for r in self.rules if r['tracks'] and r['vias'] and r['pour'] and len(r['fls']) >= self.nfl]
        if not bare or self.ground is None:
            return
        area = unary_union(bare)
        band = area.buffer(GROUND_EDGE, quad_segs=8).intersection(self.outline)
        if band.is_empty:
            return
        rf = [p for n in self.nets.values() if n.kind == 'rf' for p in n.pads]
        count = defaultdict(int)
        for p in self.pads:
            count[p.ref] += 1
        refs = {p.ref for p in rf if count[p.ref] <= 4}
        door_fls = {fl for p in rf if p.ref in refs for fl in p.fls}       # the layers those nets' own pads are on
        doors = defaultdict(list)          # field layer -> boxes
        for p in self.pads:
            if p.ref in refs:
                for fl in p.fls:
                    if fl not in door_fls:
                        continue           # the antenna's ground pad has a plated hole: no opening round it on the inner layers
                    b = prim_bbox(p.prims[fl])
                    doors[fl].append(Polygon([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]).buffer(GROUND_EDGE_ROOM))
        self.ground_edge = band
        pieces = lambda g: [q for q in (g.geoms if hasattr(g, 'geoms') else [g]) if q.geom_type == 'Polygon' and q.area > 1e-4]
        for fl in range(self.nfl):
            door = unary_union(doors[fl]).intersection(band) if doors.get(fl) else None
            for g in pieces(band.difference(door) if door is not None else band):
                self.statics.append((fl, ('poly', g), self.ground, 0.0))
            if door is not None:
                self.ground_doors += [(fl, ('poly', g)) for g in pieces(door)]
        self.notes.append(f'ground edge: only ground within {GROUND_EDGE} mm of the copper-free area (antenna), on every layer; '
                          f'open on {", ".join(self.lname[fl] for fl in sorted(doors)) or "no layer"} round the pads of '
                          f'{", ".join(sorted(refs)) or "no part"} until the radio-frequency nets are routed')


class Fields:
    """Per copper layer, at every lattice point: the distance (beyond the owner's clearance) to the nearest copper,
    whose net it is, and the same for the nearest copper of any other net. Plus the distance to the nearest
    drilled hole and to the nearest place a via must keep away from."""

    def __init__(self, design, h, min_cap=0.0):
        d = self.design = design
        self.h = h
        self.cap = min_cap            # min_cap: half the widest track anyone will ask for (tools/route_p4_power.py lays trunks)
        for n in d.nets.values():
            self.cap = max(self.cap, n.width / 2, n.via_d / 2, n.dp_width + n.dp_gap / 2)
        self.cap += (d.cmax - d.cmin) + 0.12
        # The lattice is laid through as many pad centres as possible.
        xs = np.array([round(p.x * 1e6) for p in d.pads], dtype=np.int64)
        ys = np.array([round(p.y * 1e6) for p in d.pads], dtype=np.int64)
        hn = int(round(h * 1e6))
        offx = int(np.bincount(xs % hn).argmax()) if len(xs) else 0
        offy = int(np.bincount(ys % hn).argmax()) if len(ys) else 0
        x0, y0, x1, y1 = d.bbox
        self.ox = (math.floor(x0 * 1e6 / hn) * hn + offx - hn) / 1e6
        self.oy = (math.floor(y0 * 1e6 / hn) * hn + offy - hn) / 1e6
        self.nx = int(math.ceil((x1 - self.ox) / h)) + 2
        self.ny = int(math.ceil((y1 - self.oy) / h)) + 2
        self.xs = self.ox + h * np.arange(self.nx)
        self.ys = self.oy + h * np.arange(self.ny)
        shp = (d.nfl, self.ny, self.nx)
        self.d1 = np.full(shp, self.cap, np.float32)
        self.d2 = np.full(shp, self.cap, np.float32)
        self.n1 = np.zeros(shp, np.int32)
        self.n2 = np.zeros(shp, np.int32)
        self.hole = np.full(shp[1:], 9.0, np.float32)
        self.padd = np.full(shp[1:], 9.0, np.float32)
        self.pen = np.zeros(shp, np.uint8)             # cost under a ring of pads, for ordinary routing
        self.pen_stub = np.zeros(shp, np.uint8)        # cost in front of other pads' escapes, for placing plane vias
        self.dyn = {}              # id -> (fl or None for a hole, shape, net, clearance)
        self.virtual = set()       # ids of reserved room
        self.next_id = 1
        self.s1 = None
        self._obs_cache = None

    # -- lattice ------------------------------------------------------------------------------------------------
    def ix(self, x):
        return int(round((x - self.ox) / self.h))

    def iy(self, y):
        return int(round((y - self.oy) / self.h))

    def on(self, x, y):
        """Lattice indices of a point if it lies on the lattice, else None."""
        fx, fy = (x - self.ox) / self.h, (y - self.oy) / self.h
        if abs(fx - round(fx)) < 2e-4 and abs(fy - round(fy)) < 2e-4:
            return int(round(fx)), int(round(fy))
        return None

    def xy(self, ix, iy):
        return round(self.ox + ix * self.h, 6), round(self.oy + iy * self.h, 6)

    def window(self, bbox, reach, clip=None):
        x0 = max(0, int(math.floor((bbox[0] - reach - self.ox) / self.h)))
        y0 = max(0, int(math.floor((bbox[1] - reach - self.oy) / self.h)))
        x1 = min(self.nx - 1, int(math.ceil((bbox[2] + reach - self.ox) / self.h)))
        y1 = min(self.ny - 1, int(math.ceil((bbox[3] + reach - self.oy) / self.h)))
        if clip:
            x0, y0, x1, y1 = max(x0, clip[0]), max(y0, clip[1]), min(x1, clip[2]), min(y1, clip[3])
        return (x0, y0, x1, y1) if x0 <= x1 and y0 <= y1 else None

    # -- stamping -------------------------------------------------------------------------------------------------
    def _merge(self, fl, w, e, net):
        sl = (fl, slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
        d1, n1, d2, n2 = self.d1[sl], self.n1[sl], self.d2[sl], self.n2[sl]
        m = e < d2
        if not m.any():
            return
        closer = e < d1
        same = n1 == net
        b = m & ~same & closer
        c = m & ~same & ~closer
        a = m & same & closer
        d2[b] = d1[b]
        n2[b] = n1[b]
        d1[b] = e[b]
        n1[b] = net
        d1[a] = e[a]
        d2[c] = e[c]
        n2[c] = net

    def stamp(self, fl, prim, net, clr, clip=None):
        w = self.window(prim_bbox(prim), self.cap + clr, clip)
        if w is None:
            return
        X = self.xs[w[0]:w[2] + 1][None, :]
        Y = self.ys[w[1]:w[3] + 1][:, None]
        e = (prim_dist(prim, X, Y) - clr).astype(np.float32)
        self._merge(fl, w, e, net)

    def stamp_hole(self, prim, clip=None):
        w = self.window(prim_bbox(prim), 1.5, clip)
        if w is None:
            return
        sl = (slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
        e = prim_dist(prim, self.xs[w[0]:w[2] + 1][None, :], self.ys[w[1]:w[3] + 1][:, None]).astype(np.float32)
        np.minimum(self.hole[sl], e, out=self.hole[sl])

    def build_static(self):
        d = self.design
        h = self.h
        X, Y = np.meshgrid(self.xs, self.ys)
        inside = shapely.contains_xy(d.outline, X, Y)
        from scipy import ndimage
        din = ndimage.distance_transform_edt(inside) * h
        reach = self.cap + d.edge_clr
        band = inside & (din < reach + 3 * h)
        e = np.full(X.shape, self.cap + 1.0, np.float32)
        e[band] = shapely.distance(d.outline.boundary, shapely.points(X[band], Y[band])) - d.edge_clr
        e[~inside] = -1.0
        full = (0, 0, self.nx - 1, self.ny - 1)
        for fl in range(d.nfl):
            self._merge(fl, full, e, 0)
        self.inside = inside
        for fl, prim, net, clr in d.statics:
            net = d.alias.get(net, net)
            if prim[0] == 'cap' and math.hypot(prim[3] - prim[1], prim[4] - prim[2]) > 3.0:
                for q in split_cap(prim, 2.0):
                    self.stamp(fl, q, net, clr)
            else:
                self.stamp(fl, prim, net, clr)
        for prim in d.holes:
            self.stamp_hole(prim)
        for prim, gap in d.viakeep:
            w = self.window(prim_bbox(prim), 1.0)
            if w is None:
                continue
            sl = (slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
            e = (prim_dist(prim, self.xs[w[0]:w[2] + 1][None, :], self.ys[w[1]:w[3] + 1][:, None]) - gap).astype(np.float32)
            np.minimum(self.padd[sl], e, out=self.padd[sl])
        for x0, y0, x1, y1 in getattr(d, 'under', []):
            w = self.window((x0, y0, x1, y1), 0.0)
            if w:
                self.pen[0, w[1]:w[3] + 1, w[0]:w[2] + 1] = UNDER_PART_PEN

    def freeze(self):
        """Everything stamped so far is fixed copper; later stamps are routed copper and can be taken back."""
        self.s1, self.s2, self.sn1, self.sn2 = self.d1.copy(), self.d2.copy(), self.n1.copy(), self.n2.copy()
        self.shole = self.hole.copy()

    def add(self, fl, prim, net, clr, virtual=False):
        """Stamp routed copper (fl None: a hole); returns ids for remove(). virtual: room kept for a net, not copper:
        the lattice search respects it, the exact check does not see it."""
        ids = []
        parts = split_cap(prim, 2.0) if prim[0] == 'cap' else [prim]
        for q in parts:
            i = self.next_id
            self.next_id += 1
            self.dyn[i] = (fl, q, net, clr)
            if virtual:
                self.virtual.add(i)
            if fl is None:
                self.stamp_hole(q)
            else:
                self.stamp(fl, q, net, clr)
            ids.append(i)
        self._obs_cache = None
        return ids

    def remove(self, ids):
        gone = [self.dyn.pop(i) for i in ids if i in self.dyn]
        self.virtual.difference_update(ids)
        self._obs_cache = None
        for fl, prim, net, clr in gone:
            bb = prim_bbox(prim)
            if fl is None:
                w = self.window(bb, 1.5)
                if w is None:
                    continue
                sl = (slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
                self.hole[sl] = self.shole[sl]
            else:
                w = self.window(bb, self.cap + clr)
                if w is None:
                    continue
                sl = (fl, slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
                self.d1[sl], self.d2[sl], self.n1[sl], self.n2[sl] = self.s1[sl], self.s2[sl], self.sn1[sl], self.sn2[sl]
            wb = (self.xs[w[0]], self.ys[w[1]], self.xs[w[2]], self.ys[w[3]])
            for fl2, prim2, net2, clr2 in self.dyn.values():
                if fl2 != fl:
                    continue
                b2 = prim_bbox(prim2)
                rr = 1.5 if fl is None else self.cap + clr2
                if b2[0] - rr > wb[2] or b2[2] + rr < wb[0] or b2[1] - rr > wb[3] or b2[3] + rr < wb[1]:
                    continue
                if fl is None:
                    self.stamp_hole(prim2, clip=w)
                else:
                    self.stamp(fl, prim2, net2, clr2, clip=w)

    # -- queries --------------------------------------------------------------------------------------------------
    def eff(self, fl, ix, iy, own, static=False):
        n = (self.sn1 if static else self.n1)[fl, iy, ix]
        d1 = (self.s1 if static else self.d1)[fl, iy, ix]
        d2 = (self.s2 if static else self.d2)[fl, iy, ix]
        return np.where((n == own[0]) | (n == own[1]), d2, d1)

    def blockers(self, fl, ix, iy, own, need):
        """Nets of routed copper that stop a track of `own` at these lattice points."""
        out = set()
        n1, n2 = self.n1[fl, iy, ix], self.n2[fl, iy, ix]
        d1, d2 = self.d1[fl, iy, ix], self.d2[fl, iy, ix]
        mine = (n1 == own[0]) | (n1 == own[1])
        out.update(np.unique(n1[~mine & (d1 <= need)]).tolist())
        out.update(np.unique(n2[d2 <= need]).tolist())
        return {int(k) for k in out if k not in own}

    def obstacles(self):
        """Arrays for the exact check: every fixed and routed shape with its layer, net, clearance and box."""
        if self._obs_cache is None:
            items = [(fl, prim, net, clr) for fl, prim, net, clr in self.design.statics]
            items += [(fl, prim, net, clr) for i, (fl, prim, net, clr) in self.dyn.items() if fl is not None and i not in self.virtual]
            bb = np.array([prim_bbox(it[1]) for it in items]) if items else np.zeros((0, 4))
            self._obs_cache = (items, bb, np.array([it[0] for it in items]), np.array([it[2] for it in items]))
        return self._obs_cache

    def exact_ok(self, fl, pts, half, own, clr, tol=-EXACT_MARGIN, static_only=False):
        """True if a track of half width `half` through these exact points keeps `clr` from every other net's copper
        and stays on the board. pts is an (n, 2) array already sampled densely along the centre line."""
        if len(pts) == 0:
            return True
        items, bb, fls, nets = self.obstacles()
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        reach = half + max(clr, self.design.cmax, self.design.edge_clr, self.design.hole_clr) + 0.05
        m = (fls == fl) & (nets != own[0]) & (nets != own[1]) & (bb[:, 0] - reach < x1) & (bb[:, 2] + reach > x0) \
            & (bb[:, 1] - reach < y1) & (bb[:, 3] + reach > y0)
        if static_only:
            m[len(self.design.statics):] = False
        X, Y = pts[:, 0], pts[:, 1]
        for i in np.nonzero(m)[0]:
            _, prim, net, c = items[i]
            if (prim_dist(prim, X, Y) < half + max(c, clr if c > 0 else 0.0) - tol).any():
                return False
        d = self.design
        if not shapely.contains_xy(d.outline, X, Y).all():
            return False
        return bool((shapely.distance(d.outline.boundary, shapely.points(X, Y)) >= half + d.edge_clr - tol).all())


def light_ref(ref, short, long):
    """Does a pad of this part draw milliamps at most? The board file does not say what a part is, so the tools go
    by what the reference designators of this project mean (hardware/beta/p4/README.md): resistors and dials (R,
    RV: pull-ups, dividers, a 10 k track's end), diodes and LEDs (D), fuses (F: the 0.35 A resettable fuse to the
    charging contact, 0.2 A at most), test pads (TP), and capacitors with 0402 pads (100 nF decoupling; a bulk
    capacitor has larger pads). Anything else (an IC pin, a connector, the module, a larger capacitor, fitted or
    not) is a supply load. short, long: the pad's sides in millimetres. tools/check_p4_routing.py uses the same
    rule, so the router and the check cannot disagree on what is light."""
    if ref.startswith(('RV', 'TP')) or (ref[:1] in 'RDF' and ref[1:2].isdigit()):
        return True
    return ref.startswith('C') and ref[1:2].isdigit() and short * long <= LIGHT_CAP_PAD


def split_cap(prim, step):
    _, x1, y1, x2, y2, r = prim
    n = max(1, int(math.ceil(math.hypot(x2 - x1, y2 - y1) / step)))
    return [('cap', x1 + (x2 - x1) * i / n, y1 + (y2 - y1) * i / n, x1 + (x2 - x1) * (i + 1) / n, y1 + (y2 - y1) * (i + 1) / n, r)
            for i in range(n)]


def sample(pts, step=0.01):
    """Points every `step` along a polyline (list of (x, y)), ends included."""
    out = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        n = max(1, int(math.ceil(math.hypot(bx - ax, by - ay) / step)))
        t = np.linspace(0.0, 1.0, n + 1)
        out.append(np.stack([ax + (bx - ax) * t, ay + (by - ay) * t], axis=1))
    return np.concatenate(out) if out else np.zeros((0, 2))


# ---- small geometry on octilinear polylines -----------------------------------------------------------------
def _unit(ax, ay, bx, by):
    n = math.hypot(bx - ax, by - ay)
    return ((bx - ax) / n, (by - ay) / n) if n > 1e-12 else (0.0, 0.0)


def _intersect(p, d, q, e):
    """Intersection of the line through p along d with the line through q along e, or None if parallel."""
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-9:
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + t * d[0], p[1] + t * d[1])


def tidy(pts):
    """Drop repeated points and merge collinear segments."""
    out = []
    for p in pts:
        if out and math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) < 1e-7:
            continue
        if len(out) >= 2:
            u, v = _unit(*out[-2], *out[-1]), _unit(*out[-1], *p)
            if abs(u[0] * v[1] - u[1] * v[0]) < 1e-7 and u[0] * v[0] + u[1] * v[1] > 0:
                out[-1] = p
                continue
        out.append(p)
    return out


def octi_link(a, b, first=None, diag_first=True):
    """a to b in at most two octilinear segments. `first` (a DIRS index) asks for that direction first."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    m = min(abs(dx), abs(dy))
    if m < 1e-7 or abs(abs(dx) - abs(dy)) < 1e-7:
        return [a, b]
    dv = (math.copysign(m, dx), math.copysign(m, dy))
    ov = (dx - dv[0], dy - dv[1])
    if first is not None:
        diag_first = bool(first & 1)
    mid = (a[0] + dv[0], a[1] + dv[1]) if diag_first else (a[0] + ov[0], a[1] + ov[1])
    return [a, mid, b]


def turns_ok(pts, limit=90.0):
    """Octilinear, and no bend sharper than `limit` degrees of turn."""
    for p, q in zip(pts, pts[1:]):
        if octant(q[0] - p[0], q[1] - p[1], 2e-4) is None:
            return False
    for p, q, r in zip(pts, pts[1:], pts[2:]):
        u, v = _unit(*p, *q), _unit(*q, *r)
        if u[0] * v[0] + u[1] * v[1] < math.cos(math.radians(limit)) - 1e-6:
            return False
    return True


def refit_start(L, S, d):
    """Candidates for a polyline that starts exactly at S and joins the lattice path L (whose first point is the lattice
    point nearest S). With a stub direction d the path leaves S along d. Best first."""
    if math.hypot(L[0][0] - S[0], L[0][1] - S[1]) < 1e-7:
        return [[S] + L[1:]]
    out = []
    if len(L) == 1:
        return [octi_link(S, L[0], d), octi_link(S, L[0], None, False), octi_link(S, L[0], None, True)]
    if d is not None:
        dd = _unit(0, 0, *DIRS[d])
        k = 0
        while k < len(L) - 1:
            u = _unit(*L[k], *L[k + 1])
            if abs(u[0] * dd[1] - u[1] * dd[0]) > 1e-7:
                break
            k += 1
        if k == len(L) - 1:
            out.append(octi_link(S, L[-1], d))
        else:
            a2 = _unit(*L[k], *L[k + 1])
            X = _intersect(S, dd, L[k + 1], a2)
            if X and (X[0] - S[0]) * dd[0] + (X[1] - S[1]) * dd[1] >= -1e-9 \
                    and (L[k + 1][0] - X[0]) * a2[0] + (L[k + 1][1] - X[1]) * a2[1] > 1e-6:
                out.append([S, X] + L[k + 1:])
        out.append(octi_link(S, L[0], d)[:-1] + L)
        return out
    a = _unit(*L[0], *L[1])
    if len(L) >= 3:
        b = _unit(*L[1], *L[2])
        X = _intersect(S, a, L[2], b)
        if X and (X[0] - S[0]) * a[0] + (X[1] - S[1]) * a[1] > 1e-6 and (L[2][0] - X[0]) * b[0] + (L[2][1] - X[1]) * b[1] > 1e-6:
            out.append([S, X] + L[2:])
    out.append(octi_link(S, L[1], None, True) + L[2:])
    out.append(octi_link(S, L[1], None, False) + L[2:])
    out.append(octi_link(S, L[0], None, True)[:-1] + L)
    return out


def poly_len(pts):
    return sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:]))


def offset_poly(pts, s):
    """The polyline moved sideways by s (positive: to the left of travel in a y-down frame), mitred at the bends."""
    out = []
    ns = []
    for p, q in zip(pts, pts[1:]):
        u = _unit(*p, *q)
        ns.append((u[1], -u[0]))
    for i, p in enumerate(pts):
        if i == 0:
            n = ns[0]
            out.append((p[0] + s * n[0], p[1] + s * n[1]))
        elif i == len(pts) - 1:
            n = ns[-1]
            out.append((p[0] + s * n[0], p[1] + s * n[1]))
        else:
            n1, n2 = ns[i - 1], ns[i]
            k = 1.0 + n1[0] * n2[0] + n1[1] * n2[1]
            out.append((p[0] + s * (n1[0] + n2[0]) / k, p[1] + s * (n1[1] + n2[1]) / k))
    return out


class Term:
    """A place a connection may start or end: a lattice point, the directions a track may leave it in, and the exact
    copper (the stub) that joins it to its pad."""
    __slots__ = ('rl', 'ix', 'iy', 'head', 'mask', 'g0', 'exact', 'd', 'pre', 'pw', 'pad', 'owner')

    def __init__(self, rl, ix, iy, head=8, mask=0xFF, g0=0.0, exact=None, d=None, pre=None, pw=0.0, pad=None, owner=None):
        self.rl, self.ix, self.iy, self.head, self.mask, self.g0 = rl, ix, iy, head, mask, g0
        self.exact, self.d, self.pre, self.pw, self.pad, self.owner = exact, d, pre, pw, pad, owner

    def arrive_mask(self):
        if self.head != 8:
            d = (self.head + 4) % 8
            return (1 << d) | (1 << ((d + 1) % 8)) | (1 << ((d + 7) % 8))
        m = 0
        for k in range(8):
            if self.mask >> k & 1:
                m |= 1 << ((k + 4) % 8)
        return m


class Route:
    """One routed connection: polylines per layer, vias, and the field ids that take it back."""
    __slots__ = ('net', 'segs', 'vias', 'ids', 'kind', 'terms', 'pads', 'locked', 'parent', 'parent2', 'kept', 'thin')

    def __init__(self, net, kind):
        self.net, self.kind = net, kind
        self.segs, self.vias, self.ids, self.terms, self.pads, self.locked, self.parent = [], [], [], [], [], False, None
        self.parent2 = None                # parent, parent2: the routes its two ends hang on, if they do
        self.kept = None                   # the group of existing copper it ends on, if it does
        self.thin = False                  # laid as a light branch (LIGHT_WIDTH): a supply load must not hang on it

    def length(self):
        return sum(poly_len(pts) for _, pts, _ in self.segs)


class Group:
    """Pads of one net already joined, with the routes that join them."""
    __slots__ = ('pads', 'routes', 'ends')

    def __init__(self, pads):
        self.pads, self.routes = list(pads), []
        self.ends = []            # places on kept copper where a new track may start: (layers, x, y, direction mask)

    def points(self):
        return [(p.x, p.y) for p in self.pads] + [(e[1], e[2]) for e in self.ends]


class Router:
    def __init__(self, design, h, lib, time_limit, min_cap=0.0):
        self.d = design
        self.h = h
        self.lib = lib
        self.deadline = T0 + time_limit
        self.F = Fields(design, h, min_cap)
        self.rls = design.route_fls                       # routing layer -> field layer
        self.rl_of = {fl: i for i, fl in enumerate(self.rls)}
        self.routes = defaultdict(list)                  # net code -> routes
        self.groups = {}                                 # net code -> groups
        self.unrouted = []                               # dicts
        self.pairs = []                                  # report entries
        self.log = []
        self.extra = defaultdict(float)                  # extra clearance asked of a net after a DRC complaint
        self.rips = defaultdict(int)
        self.outbuf = np.zeros(3 * 400000, np.int32)
        self.short_span = SHORT_SPAN
        self.island_fail = []
        self.why = {}
        self.attempts = 6
        self.searches = 0
        self.stat = defaultdict(lambda: [0, 0.0])        # search outcome -> [count, seconds]
        self.thin = False                                # the connection being made is a light branch: no widening
        self.doors_closed = False                        # see close_doors

    # -- preparation ----------------------------------------------------------------------------------------------
    def prepare(self):
        d, F = self.d, self.F
        log(f'lattice {F.nx} x {F.ny} at {self.h} mm, {d.nfl} copper layers, {len(d.statics)} fixed shapes')
        F.build_static()
        self.kept_pads = set()
        self.kept_touch = set()             # pads that existing copper reaches (laid by rule at the width it needs)
        self.kept_free = {}                 # free ends of fine existing tracks: (net, layer, x, y) -> direction
        self._init_groups()
        # Reserve each fine pad's straight escape so that no other net can wall it in. The room is given up as soon as
        # the pad has a track (a pad that existing copper already reaches gets none): further connections join that.
        reserve = []
        lone = {n.code for n in d.nets.values() if len(n.pads) < 2}       # a pad alone on its net (an unused pin) needs no way out
        for p in d.pads:
            if p.fine and p.net and p.net not in lone and 0 in p.fls and id(p) not in self.kept_pads:
                dx, dy = DIRS[p.out]
                n = math.hypot(dx, dy)
                ux, uy = dx / n, dy / n
                L = p.long / 2 + STUB_BEYOND
                # as far as RESERVE beyond the pad's end, while that stays clear of everything fixed
                while L < p.long / 2 + RESERVE:
                    ix, iy = F.ix(p.x + ux * (L + self.h)), F.iy(p.y + uy * (L + self.h))
                    if not (0 <= ix < F.nx and 0 <= iy < F.ny) or float(F.eff(p.fls[0], ix, iy, self.own(d.nets[p.net]))) <= d.min_track / 2 + 0.12:
                        break
                    L += self.h
                reserve.append((p, ('cap', p.x, p.y, p.x + ux * L, p.y + uy * L, d.min_track / 2)))
        F.freeze()
        self.resv = {id(p): [p, prim, []] for p, prim in reserve}
        for p, _ in reserve:
            self.reserve(p, True)
        # The strip in front of a fine pad is where it has to leave. Copper of other nets is unwelcome there, the more
        # so the nearer the pad: a track running along a row of pads, or a via in front of one, walls the row in.
        for p in d.pads:
            if p.fine and p.net and p.net not in lone and 0 in p.fls:
                dx, dy = DIRS[p.out]
                n = math.hypot(dx, dy)
                ux, uy = dx / n, dy / n
                L = p.long / 2 + CORRIDOR
                prim = ('rr', p.x + ux * L / 2, p.y + uy * L / 2, L / 2, CORRIDOR_HALF, 0.0, ux, -uy)
                w = F.window(prim_bbox(prim), 0.0)
                if not w:
                    continue
                X, Y = F.xs[w[0]:w[2] + 1][None, :], F.ys[w[1]:w[3] + 1][:, None]
                along = (X - p.x) * ux + (Y - p.y) * uy
                inside = prim_dist(prim, X, Y) <= 0
                val = np.where(inside, np.ceil(CORRIDOR_PEN * np.clip(1.0 - (along - p.long / 2) / CORRIDOR, 0.0, 1.0)), 0).astype(np.uint8)
                for arr in (F.pen, F.pen_stub):
                    sl = arr[0, w[1]:w[3] + 1, w[0]:w[2] + 1]
                    np.maximum(sl, val, out=sl)
        # The free end of a fine existing track is where a fan-out hands its net over (the camera connector's
        # escapes). It gets what a fine pad gets: the room straight ahead is kept for it, and a plane pad's via is
        # unwelcome round it (a ground via dropped beside such an end on December 2 left CAM_SDA with no way out).
        for (code, fl, x, y), (ux, uy) in self.kept_free.items():
            if len(d.nets[code].pads) < 2:
                continue
            own = (code, d.alias.get(code, -1))
            L = 0.0
            while L < RESERVE:
                ix, iy = F.ix(x + ux * (L + self.h)), F.iy(y + uy * (L + self.h))
                if not (0 <= ix < F.nx and 0 <= iy < F.ny) or float(F.eff(fl, ix, iy, own)) <= d.min_track / 2 + 0.12:
                    break
                L += self.h
            if L > self.h:
                F.add(fl, ('cap', x, y, x + ux * L, y + uy * L, d.min_track / 2), d.alias.get(code, code), d.clr(code), virtual=True)
            w = F.window((x - END_ROOM, y - END_ROOM, x + END_ROOM, y + END_ROOM), 0.0)
            if w:
                X, Y = F.xs[w[0]:w[2] + 1][None, :], F.ys[w[1]:w[3] + 1][:, None]
                val = np.ceil(CORRIDOR_PEN * np.clip(1.0 - np.hypot(X - x, Y - y) / END_ROOM, 0.0, 1.0)).astype(np.uint8)
                sl = F.pen_stub[fl, w[1]:w[3] + 1, w[0]:w[2] + 1]
                np.maximum(sl, val, out=sl)
        if self.lib is not None:
            if self.lib.rt_init(F.nx, F.ny, len(self.rls)) != 0:
                self.lib = None
        for arr in ('d1', 'd2', 'n1', 's1', 's2', 'sn1', 'hole', 'shole', 'padd', 'pen', 'pen_stub'):
            assert getattr(F, arr).flags['C_CONTIGUOUS']
        if all(len(self.groups.get(n.code, [])) <= 1 for n in d.nets.values() if n.kind == 'rf'):
            self.close_doors()                           # the rf nets are on the board already (or there are none)
        log('fields built')

    def close_doors(self):
        """The openings in the antenna's ground edge (Design._ground_edge) are for the radio-frequency nets. Once
        those are routed the openings become ground edge like the rest of the band, so that no other net can use
        them. Called when the rf nets are in: by run() after it has routed them, by prepare() on a board that
        already has them (the stitching pass, the checks)."""
        if self.doors_closed:
            return
        self.doors_closed = True
        for fl, prim in self.d.ground_doors:
            self.F.add(fl, prim, self.d.ground, 0.0)

    def reserve(self, pad, on):
        """Keep, or give up, the room in front of a fine pad."""
        rec = self.resv.get(id(pad))
        if rec is None:
            return
        if on and not rec[2]:
            rec[2] = self.F.add(pad.fls[0], rec[1], self.d.alias.get(pad.net, pad.net), self.d.clr(pad.net), virtual=True)
        elif not on and rec[2]:
            self.F.remove(rec[2])
            rec[2] = []

    def _init_groups(self):
        for n in self.d.nets.values():
            if n.code and n.pads:
                self.groups[n.code] = self._groups_for(n)

    def _groups_for(self, n):
        """The net's pads, grouped by what existing (kept) copper already joins."""
        parent = list(range(len(n.pads)))

        def find(a, par=parent):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        # Existing copper joins as KiCad counts it: a track's end or a via's centre inside other copper of the net,
        # or a pad's centre under a track.
        kept = [k for k in self.d.kept if k['net'] == n.code]

        def prims(k):
            if k['kind'] == 'via':
                return [('cap', k['x'], k['y'], k['x'], k['y'], k['d'] / 2)]
            return [('cap', p[0], p[1], q[0], q[1], k['width'] / 2) for p, q in zip(k['pts'], k['pts'][1:])]

        def anchors(k):
            return [(k['x'], k['y'])] if k['kind'] == 'via' else [k['pts'][0], k['pts'][-1]]

        def layers(k):
            return set(k['fls']) if k['kind'] == 'via' else {k['fl']}
        kparent = list(range(len(kept)))
        inside = lambda pts, prs: any(float(prim_dist(pr, q[0], q[1])) <= 1e-4 for pr in prs for q in pts)
        kp = [prims(k) for k in kept]
        for i in range(len(kept)):
            for j in range(i):
                if layers(kept[i]) & layers(kept[j]) and (inside(anchors(kept[i]), kp[j]) or inside(anchors(kept[j]), kp[i])):
                    kparent[find(i, kparent)] = find(j, kparent)
        touch = defaultdict(list)
        fine_touch = set()                             # pads a fan-out track (narrower than TAP_WIDTH) reaches
        for i, k in enumerate(kept):
            for pi, p in enumerate(n.pads):
                common = [fl for fl in layers(k) if fl in p.prims]
                if common and (inside(anchors(k), [p.prims[fl] for fl in common]) or inside([(p.x, p.y)], kp[i])):
                    touch[find(i, kparent)].append(pi)
                    if k['kind'] == 'track' and k['width'] < TAP_WIDTH:
                        fine_touch.add((id(n), pi))
        for pis in touch.values():
            self.kept_pads.update(id(n.pads[pi]) for pi in pis if (id(n), pi) in fine_touch)
            self.kept_touch.update(id(n.pads[pi]) for pi in pis)
            for pi in pis[1:]:
                parent[find(pi)] = find(pis[0])
        # Free ends of kept tracks and kept vias are places to go on from.
        ends = defaultdict(list)                       # kept cluster -> ends
        for i, k in enumerate(kept):
            if k['kind'] == 'via':
                ends[find(i, kparent)].append((sorted(k['fls']), k['x'], k['y'], 0xFF))
                continue
            if k['width'] >= TAP_WIDTH and len(k['pts']) == 2 and k['fl'] in self.rl_of:
                # supply copper: the lattice points along its centre line are all places to join it
                (ax, ay), (bx, by) = k['pts']
                L = math.hypot(bx - ax, by - ay)
                o = octant(bx - ax, by - ay)
                mask = 0xFF if o is None else sum(1 << ((o + q) % 8) for q in (1, 2, 3, 5, 6, 7))
                seen = set()
                for t in np.arange(0.0, L + 1e-9, self.h) if L > 1e-6 else [0.0]:
                    ix, iy = self.F.ix(ax + (bx - ax) * t / max(L, 1e-9)), self.F.iy(ay + (by - ay) * t / max(L, 1e-9))
                    x, y = self.F.xy(ix, iy)
                    if (ix, iy) in seen or float(prim_dist(kp[i][0], x, y)) > -min(0.1, k['width'] / 4):
                        continue
                    seen.add((ix, iy))
                    ends[find(i, kparent)].append(([k['fl']], x, y, mask))
                continue
            for e, back in ((k['pts'][0], k['pts'][1]), (k['pts'][-1], k['pts'][-2])):
                if any(k['fl'] in p.prims and float(prim_dist(p.prims[k['fl']], e[0], e[1])) <= 0 for p in n.pads):
                    continue
                if any(j != i and layers(kept[j]) & {k['fl']} and inside([e], kp[j]) for j in range(len(kept))):
                    continue
                ux, uy = e[0] - back[0], e[1] - back[1]
                mask = sum(1 << q for q in range(8) if DIRS[q][0] * ux + DIRS[q][1] * uy >= -1e-9)
                ends[find(i, kparent)].append(([k['fl']], e[0], e[1], mask))
                nrm = math.hypot(ux, uy)
                if nrm > 1e-9:
                    self.kept_free[(n.code, k['fl'], round(e[0], 4), round(e[1], 4))] = (ux / nrm, uy / nrm)
        for i, p in enumerate(n.pads):
            for j in range(i):
                q = n.pads[j]
                if abs(p.x - q.x) + abs(p.y - q.y) < p.long + q.long and any(
                        fl in q.prims and (float(prim_dist(prim, q.x, q.y)) <= 0 or float(prim_dist(q.prims[fl], p.x, p.y)) <= 0)
                        for fl, prim in p.prims.items()):
                    parent[find(i)] = find(j)
        gm = defaultdict(list)
        for pi, p in enumerate(n.pads):
            gm[find(pi)].append(p)
        groups = {k: Group(v) for k, v in gm.items()}
        for root, es in ends.items():
            if touch.get(root):
                groups[find(touch[root][0])].ends += es
            elif n.code and not getattr(self, '_noted_%d' % n.code, False):
                setattr(self, '_noted_%d' % n.code, True)
                self.log.append(f'{n.name}: existing copper that touches none of its pads was left as it is')
        return list(groups.values())

    # -- needs ----------------------------------------------------------------------------------------------------
    def need(self, net, w):
        return w / 2 + (net.clr - self.d.cmin) + LATTICE_MARGIN + self.extra[net.code]

    def via_need(self, net):
        return net.via_d / 2 + (net.clr - self.d.cmin) + LATTICE_MARGIN + self.extra[net.code]

    def own(self, net):
        return (net.code, self.d.alias.get(net.code, -1))

    # -- terminals ------------------------------------------------------------------------------------------------
    def pad_terms(self, pad, net, w, own=None, soft=False):
        """Where a track of width w may leave this pad. soft: judged against the fixed copper only."""
        F = self.F
        own = own or self.own(net)
        need = self.need(net, w)
        out = []
        P = (pad.x, pad.y)
        for fl in pad.fls:
            if fl not in self.rl_of:
                continue
            rl = self.rl_of[fl]
            if pad.axis is not None and pad.fine:
                got = False
                for d_idx, g0 in ((pad.out, 0.0), ((pad.out + 4) % 8, 0.8)):
                    t = self._stub(pad, fl, rl, d_idx, net, w, need, own, soft)
                    if t:
                        t.g0 = g0
                        out.append(t)
                        got = True
                if got:
                    continue
            ix, iy = F.ix(pad.x), F.iy(pad.y)
            if not (0 <= ix < F.nx and 0 <= iy < F.ny):
                continue
            if float(F.eff(fl, ix, iy, own, soft)) > need:
                out.append(Term(rl, ix, iy, exact=P, pad=pad))
        return out

    def _stub(self, pad, fl, rl, d_idx, net, w, need, own, soft=False):
        F, d = self.F, self.d
        dx, dy = DIRS[d_idx]
        if d_idx & 1:
            if F.on(pad.x, pad.y) is None:
                return None
            n = math.sqrt(2)
            ux, uy = dx / n, dy / n
        else:
            ux, uy = float(dx), float(dy)
        L0 = pad.long / 2 + STUB_BEYOND
        # A pad narrower than the track forces a neck: the stub is a little narrower than the pad.
        ws = w if pad.short >= w - 1e-9 else self.pad_neck(net, pad, w)
        for k in range(0, int(1.0 / self.h) + 1):
            ex, ey = pad.x + ux * L0, pad.y + uy * L0
            # move the end onto the lattice along the stub direction
            if d_idx & 1:
                ix, iy = F.ix(ex) + dx * k, F.iy(ey) + dy * k
                if (F.xy(ix, iy)[0] - pad.x) * dx < L0 / n - 1e-6:
                    ix, iy = ix + dx, iy + dy
                E = F.xy(ix, iy)
            elif dx:
                ix = int(math.ceil((ex - F.ox) / self.h - 1e-6)) if dx > 0 else int(math.floor((ex - F.ox) / self.h + 1e-6))
                ix += dx * k
                iy = F.iy(pad.y)
                E = (F.xy(ix, iy)[0], pad.y)
            else:
                iy = int(math.ceil((ey - F.oy) / self.h - 1e-6)) if dy > 0 else int(math.floor((ey - F.oy) / self.h + 1e-6))
                iy += dy * k
                ix = F.ix(pad.x)
                E = (pad.x, F.xy(ix, iy)[1])
            if not (0 <= ix < F.nx and 0 <= iy < F.ny):
                return None
            if float(F.eff(fl, ix, iy, own, soft)) <= need:
                continue
            if F.exact_ok(fl, sample([(pad.x, pad.y), E]), ws / 2, own, net.clr, static_only=soft):
                return Term(rl, ix, iy, head=d_idx, exact=E, d=d_idx, pre=[(pad.x, pad.y), E], pw=ws, pad=pad)
            return None
        return None

    def neck(self, net):
        return max(self.d.min_track, NECK * net.width)

    def pad_neck(self, net, pad, w):
        return max(self.d.min_track, min(w, self.neck(net), pad.short - 0.03))

    def heavy_group(self, group):
        """Does the group hold a supply load (a pad that is not light)?"""
        return any(not self.light_pad(p) for p in group.pads)

    def group_terms(self, net, group, w, soft=False, heavy=False):
        """Where a connection of width w may start from or end on this group. heavy: the connection carries a supply
        load's current, so it may not hang on copper laid as a light branch: no place on a thin route, and no light
        pad unless a full-width route or existing copper already reaches it."""
        F = self.F
        out, ends = [], []
        own, need = self.own(net), self.need(net, w)
        for fls, x, y, mask in group.ends:
            ix, iy = F.ix(x), F.iy(y)
            if not (0 <= ix < F.nx and 0 <= iy < F.ny):
                continue
            for fl in fls:
                if fl in self.rl_of and float(F.eff(fl, ix, iy, own, soft)) > need:
                    ends.append(Term(self.rl_of[fl], ix, iy, mask=mask, exact=(x, y)))
        # Where existing copper leads away from a pad to a free end, that end is the place to go on from, not the
        # pad: whoever laid it meant it so, and the end would otherwise be left dangling.
        handed_over = bool(group.ends)
        for p in group.pads:
            if heavy and self.light_pad(p) and id(p) not in self.kept_touch and not any(
                    not r.thin and any(p is q for q in r.pads) for r in group.routes):
                continue
            if not (handed_over and id(p) in self.kept_pads):
                out += self.pad_terms(p, net, w, soft=soft)
        out += ends
        for r in group.routes:
            if not (heavy and r.thin):
                out += r.terms
        return out

    # -- one search -----------------------------------------------------------------------------------------------
    def params(self, net, w, layers, own=None, soft=False, window=None, goal_via=False, via_cost=VIA_COST,
               turn_cost=TURN_COST, max_expand=12000000, allow_via=None, pen='route', need=None):
        F, d = self.F, self.d
        p = Params()
        p.nx, p.ny, p.nfl, p.nrl = F.nx, F.ny, d.nfl, len(self.rls)
        for name in ('d1', 'd2', 'n1', 's1', 's2', 'sn1', 'hole', 'shole', 'padd'):
            setattr(p, name, getattr(F, name).ctypes.data)
        p.pen_arr = {'route': F.pen, 'stub': F.pen_stub}[pen] if pen else None       # kept for the Python core
        p.pen = p.pen_arr.ctypes.data if pen else None
        for rl, fl in enumerate(self.rls):
            p.rl_field[rl] = fl
            on = fl in layers
            last = fl in d.avoid_fls and fl != 0
            p.rl_dirmask[rl] = (0x11 if last else 0xFF) if on else 0             # last resort: east-west runs only
            p.rl_cost[rl] = 1.0 if fl == 0 else (BACK_COST if last else INNER_COST)
        own = own or self.own(net)
        p.own1, p.own2 = own
        p.step = self.h
        p.r_track = need if need is not None else self.need(net, w)
        p.r_via = self.via_need(net)
        p.hole_need = net.via_drill / 2 + d.hole2hole + LATTICE_MARGIN
        p.pad_need = net.via_d / 2
        p.via_cost, p.turn_cost, p.soft_cost = via_cost, turn_cost, SOFT_COST
        p.pen_step, p.pen_via = self.h * 1.0 / 16, 0.25
        p.hweight = 1.0005
        p.allow_via = int(len(layers) > 1) if allow_via is None else int(allow_via)
        p.goal_via, p.soft = int(goal_via), int(soft)
        x0, y0, x1, y1 = window or (0, 0, F.nx - 1, F.ny - 1)
        p.x0, p.y0, p.x1, p.y1 = max(0, x0), max(0, y0), min(F.nx - 1, x1), min(F.ny - 1, y1)
        p.max_expand = max_expand
        return p

    def search(self, p, src, dst):
        """src: Terms to start from; dst: Terms to reach. Returns (lattice path, cost) or (None, reason)."""
        self.searches += 1
        s = np.array([(t.rl, t.ix, t.iy, t.head, t.mask, int(t.g0 * 1000)) for t in src], np.int32).reshape(-1, 6)
        t = np.array([(t.rl, t.ix, t.iy, t.arrive_mask()) for t in dst], np.int32).reshape(-1, 4)
        if len(s) == 0 or (len(t) == 0 and not p.goal_via):
            return None, 'no terminal'
        if self.lib is None:
            n, path, cost = py_route(p, self.F, s.tolist(), t.tolist(), min(p.max_expand, 400000))
            return (path, cost) if n > 0 else (None, 'limit' if n == -2 else 'blocked')
        ip = ctypes.c_void_p
        t0 = time.time()
        if len(t) and not p.goal_via and not self.lib.rt_reach(ctypes.byref(p), ip(s.ctypes.data), len(s), ip(t.ctypes.data), len(t)):
            self.stat['walled in'][0] += 1
            self.stat['walled in'][1] += time.time() - t0
            return None, 'blocked'
        cost = ctypes.c_double(0)
        n = self.lib.rt_route(ctypes.byref(p), ip(s.ctypes.data), len(s), ip(t.ctypes.data), len(t),
                              ip(self.outbuf.ctypes.data), len(self.outbuf), ctypes.byref(cost))
        key = 'found' if n > 0 else ('gave up' if n == -2 else 'no path')
        self.stat[key][0] += 1
        self.stat[key][1] += time.time() - t0
        if n <= 0:
            return None, 'limit' if n == -2 else 'blocked'
        return [tuple(v) for v in self.outbuf[:3 * n].reshape(-1, 3).tolist()], cost.value

    # -- from lattice path to copper -------------------------------------------------------------------------------
    def split_path(self, path):
        """Lattice path -> [(rl, [(ix, iy) corners])], [via (ix, iy)]."""
        runs, vias = [], []
        cur = None
        for l, x, y in path:
            if l < 0:
                vias.append((x, y))
                continue
            if cur is None or cur[0] != l:
                if cur is not None:
                    vias.append((x, y))
                cur = (l, [(x, y)])
                runs.append(cur)
            else:
                cur[1].append((x, y))
        out = []
        for l, pts in runs:
            c = [pts[0]]
            for i in range(1, len(pts) - 1):
                if (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]) != (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]):
                    c.append(pts[i])
            if len(pts) > 1:
                c.append(pts[-1])
            out.append((l, c))
        return out, vias

    def smooth(self, fl, c, need, own, reach=8):
        """Where two 45 degree bends in the same sense sit close together (a clipped corner), move them apart, up to
        `reach` lattice steps between them, as far as the field allows."""
        F = self.F
        c = list(c)
        sign = lambda v: (v > 0) - (v < 0)
        i = 1
        while i < len(c) - 2:
            a, p, q, b = c[i - 1], c[i], c[i + 1], c[i + 2]
            dv = (q[0] - p[0], q[1] - p[1])
            m = max(abs(dv[0]), abs(dv[1]))
            sd = (sign(dv[0]), sign(dv[1]))
            u, v = (p[0] - a[0], p[1] - a[1]), (b[0] - q[0], b[1] - q[1])
            lu, lv = max(abs(u[0]), abs(u[1])), max(abs(v[0]), abs(v[1]))
            su, sv = (sign(u[0]), sign(u[1])), (sign(v[0]), sign(v[1]))
            k = 1 if (sd[0] and sd[1]) else 2
            if m < reach and (su[0] + sv[0], su[1] + sv[1]) == (k * sd[0], k * sd[1]):
                t = min((reach - m + k - 1) // k, lu - 1, lv - 1)
                while t > 0:
                    p2 = (p[0] - su[0] * t, p[1] - su[1] * t)
                    j = np.arange(m + k * t + 1)
                    if (F.eff(fl, p2[0] + j * sd[0], p2[1] + j * sd[1], own) > need).all():
                        c[i], c[i + 1] = p2, (q[0] + sv[0] * t, q[1] + sv[1] * t)
                        break
                    t -= 1
            i += 1
        return c

    def build(self, net, w, path, src, dst, kind, own=None, clr=None):
        """Turn a lattice path into a Route with exact ends, or None if the exact check fails."""
        F = self.F
        goal = None if self.thin else net.width
        own = own or self.own(net)
        clr = net.clr if clr is None else clr
        runs, vias = self.split_path(path)
        if not runs:
            return None
        first, last = runs[0], runs[-1]
        st = self._which(src, first[0], first[1][0], first[1][1] if len(first[1]) > 1 else None, True)
        en = None
        if dst and path[-1][0] >= 0:
            en = self._which(dst, last[0], last[1][-1], last[1][-2] if len(last[1]) > 1 else None, False)
        r = Route(net.code, kind)
        r.thin = self.thin
        need = self.need(net, w)
        for i, (rl, c) in enumerate(runs):
            fl = self.rls[rl]
            c = self.smooth(fl, c, need, own)
            L = [F.xy(*q) for q in c]
            cands = [L]
            if i == 0 and st is not None and st.exact is not None:
                cands = [tidy(q) for q in refit_start(L, st.exact, st.d)]
            if i == len(runs) - 1 and en is not None and en.exact is not None:
                nxt = []
                for q in cands:
                    nxt += [tidy(z[::-1]) for z in refit_start(q[::-1], en.exact, en.d)]
                cands = nxt
            good = None
            for q in cands:
                if len(q) >= 2 and turns_ok(q) and F.exact_ok(fl, sample(q), w / 2, own, clr):
                    good = q
                    break
                if len(q) == 1:
                    good = q
                    break
            if good is None:
                return None
            pre = st.pre if (i == 0 and st is not None and st.pre) else None
            post = en.pre[::-1] if (i == len(runs) - 1 and en is not None and en.pre) else None
            pieces = []
            if pre:
                pieces.append((list(pre), st.pw))
            if len(good) >= 2:
                if goal is not None and w < goal - 1e-9:
                    pieces += self.widen(fl, good, w, goal, own, clr)
                else:
                    pieces.append((good, w))
            if post:
                pieces.append((list(post), en.pw))
            merged = []
            for pts, ww in pieces:
                if merged and abs(merged[-1][1] - ww) < 1e-9:
                    merged[-1] = (merged[-1][0] + pts[1:], ww)
                else:
                    merged.append((pts, ww))
            for pts, ww in merged:
                pts = tidy(pts)
                if len(pts) >= 2:
                    r.segs.append((fl, pts, ww))
        r.vias = [F.xy(*v) for v in vias]
        for t in (st, en):
            if t is not None and t.pad is not None:
                r.pads.append(t.pad)
        if en is not None and en.owner is not None:
            r.parent = en.owner
        if st is not None and st.owner is not None:
            r.parent2 = st.owner
        return r

    def _which(self, terms, rl, node, nxt, start):
        best = None
        for t in terms:
            if (t.rl, t.ix, t.iy) != (rl, node[0], node[1]):
                continue
            if t.head != 8 and nxt is not None:
                dv = (nxt[0] - node[0], nxt[1] - node[1])
                k = octant(*dv)
                want = t.head if start else t.head
                if k is not None and min((k - want) % 8, (want - k) % 8) <= 1:
                    return t
                best = best or t
            else:
                best = best or t
        return best

    def commit(self, r):
        """Stamp a route into the fields and work out where later connections of its net may join it."""
        F, d = self.F, self.d
        net = d.nets[r.net]
        for fl, pts, w in r.segs:
            for p, q in zip(pts, pts[1:]):
                r.ids += F.add(fl, ('cap', p[0], p[1], q[0], q[1], w / 2), r.net, net.track_clr)
        for x, y in r.vias:
            for fl in range(d.nfl):
                r.ids += F.add(fl, ('cap', x, y, x, y, net.via_d / 2), r.net, net.clr)
                if net.via_drill / 2 + d.hole_clr > net.via_d / 2 + net.clr:
                    r.ids += F.add(fl, ('cap', x, y, x, y, net.via_drill / 2), r.net, d.hole_clr)
            r.ids += F.add(None, ('cap', x, y, x, y, net.via_drill / 2), r.net, 0.0)
        r.terms = []
        if r.kind in ('diff', 'rf'):
            pass
        else:
            for fl, pts, w in r.segs:
                if fl not in self.rl_of:
                    continue
                rl = self.rl_of[fl]
                for p, q in zip(pts, pts[1:]):
                    k = octant(q[0] - p[0], q[1] - p[1])
                    a, b = F.on(*p), F.on(*q)
                    if k is None or a is None or b is None:
                        continue
                    n = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
                    mask = (1 << ((k + 2) % 8)) | (1 << ((k + 6) % 8))
                    for i in range(1, n):
                        r.terms.append(Term(rl, a[0] + DIRS[k][0] * i, a[1] + DIRS[k][1] * i, mask=mask, owner=r))
            for x, y in r.vias:
                ij = F.on(x, y)
                if ij:
                    for rl in range(len(self.rls)):
                        r.terms.append(Term(rl, ij[0], ij[1], owner=r))
        self.routes[r.net].append(r)
        for p in r.pads:
            self.reserve(p, False)
        return r

    def uncommit(self, r):
        self.F.remove(r.ids)
        r.ids = []
        if r in self.routes[r.net]:
            self.routes[r.net].remove(r)
        for p in r.pads:
            if not any(any(p is q for q in o.pads) for o in self.routes[r.net]):
                self.reserve(p, True)

    def recommit(self, r):
        self.commit(r)

    # -- connecting the groups of a net ------------------------------------------------------------------------------
    def layers_for(self, level, pad_fl=0):
        fls = [0] if 0 in self.rls else [self.rls[0]]
        if level >= 1:
            fls += [fl for fl in self.rls if fl not in fls and fl not in self.d.avoid_fls]
        if level >= 2:
            fls += [fl for fl in self.rls if fl not in fls]
        return fls

    def widths_for(self, net, pads=None):
        """Widths to try, widest first: the class width, a neck, and the neck its narrowest pad forces. A connection
        routed narrow is widened afterwards, segment by segment, wherever the class width fits."""
        out = [net.width, self.neck(net)]
        for p in (pads if pads is not None else net.pads):
            if p.short < net.width - 1e-9:
                out.append(self.pad_neck(net, p, net.width))
            if id(p) in self.kept_pads:
                out.append(self.d.min_track)        # going on from the end of an existing fine track, between its neighbours
        res = []
        for w in sorted(out, reverse=True):
            if not any(abs(w - q) < 1e-6 for q in res):
                res.append(w)
        return res

    def widen(self, fl, pts, w, goal, own, clr):
        out = []
        for p, q in zip(pts, pts[1:]):
            ww = goal if self.F.exact_ok(fl, sample([p, q]), goal / 2, own, clr) else w
            if out and abs(out[-1][1] - ww) < 1e-9:
                out[-1][0].append(q)
            else:
                out.append(([p, q], ww))
        return out

    def connect(self, net, ga, gb, level, soft=False, kind='signal', widths=None, heavy=False):
        """Join two groups of a net. Returns a Route (not yet committed), or None; with soft, (path, layers, need).
        heavy: see group_terms."""
        F = self.F
        layers = self.layers_for(level)
        for w in (widths or self.widths_for(net)):
            # (a group with no load in it, joined as a link in a chain of loads, offers all it has)
            src = self.group_terms(net, ga, w, soft, heavy and self.heavy_group(ga))
            dst = self.group_terms(net, gb, w, soft, heavy and self.heavy_group(gb))
            if not src or not dst:
                continue
            xs = [t.ix for t in src + dst]
            ys = [t.iy for t in src + dst]
            tried = False
            # a long connection is searched a little greedily: it need not be the very shortest, it must be found
            gap = min(abs(a.ix - b.ix) + abs(a.iy - b.iy) for a in src[:: max(1, len(src) // 40)] for b in dst[:: max(1, len(dst) // 40)]) * self.h
            far = 1.0005 if gap < LONG_GAP else GREEDY
            for margin in ((3.0, 12.0, None) if not soft else (12.0,)):
                if margin is None:
                    win = None
                else:
                    m = int(margin / self.h)
                    win = (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
                    if tried and win[0] <= 0 and win[1] <= 0 and win[2] >= F.nx - 1 and win[3] >= F.ny - 1:
                        continue
                p = self.params(net, w, layers, soft=soft, window=win)
                p.hweight = far
                path, cost = self.search(p, src, dst)
                tried = True
                if path is None:
                    if cost == 'blocked' and margin is None:
                        break
                    continue
                if soft:
                    return path, cost, w
                r = self.build(net, w, path, src, dst, kind)
                if r is not None:
                    return r
                # the exact check failed: ask for a little more room and try once more
                p = self.params(net, w, layers, window=win, need=self.need(net, w) + 0.04)
                path, cost = self.search(p, src, dst)
                if path is not None:
                    r = self.build(net, w, path, src, dst, kind)
                    if r is not None:
                        return r
                break
        return None

    def load_tree(self, groups, failed):
        """The connections that carry a supply load's current: the shortest tree over the net's groups (by the
        distance between their nearest points, connections that have failed left out), with every branch that
        ends in a group without a load cut back. A light part that lies between two loads stays in (the 100 nF
        that a connector pin's escape runs into, with the bulk capacitor beside it). Returns pairs of group ids."""
        gap = lambda a, b: min(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p in a.points() for q in b.points())
        inn, edges = [groups[0]], []
        rest = list(groups[1:])
        while rest:
            best = None
            for a in inn:
                for b in rest:
                    if (id(a), id(b)) in failed:
                        continue
                    dd = gap(a, b)
                    if best is None or dd < best[0]:
                        best = (dd, a, b)
            if best is None:
                break
            edges.append((best[1], best[2]))
            inn.append(best[2])
            rest.remove(best[2])
        while True:
            deg = defaultdict(int)
            for a, b in edges:
                deg[id(a)] += 1
                deg[id(b)] += 1
            cut = [e for e in edges if any(deg[id(g)] == 1 and not self.heavy_group(g) for g in e)]
            if not cut:
                break
            edges = [e for e in edges if not any(e is c for c in cut)]
        return {frozenset((id(a), id(b))) for a, b in edges}

    def route_net(self, net, level, kind='signal', widths=None, max_gap=None, loads_only=False):
        """Join the net's groups one at a time, nearest first. True if it ends in one group. With max_gap only the
        connections no longer than that are made; with loads_only only those that carry a supply load's current
        (load_tree), all at class width (tools/route_p4_power.py lays these before anything else is routed)."""
        groups = self.groups[net.code]
        failed = set()
        supply = net.kind == 'power' and widths is None
        while len(groups) > 1 and time.time() < self.deadline:
            # A supply net's loads are joined to each other first, its light branches after: a load's connection has
            # to start and end on full-width copper, and a 0.2 mm branch laid first (R101's beside the latch FET's
            # source) stands in its way. While two groups with a load are still apart, nothing else of the net is made.
            loads = [g for g in groups if self.heavy_group(g)] if supply else []
            if loads_only and len(loads) < 2:
                break
            tree = self.load_tree(groups, failed) if loads_only else None
            best = None
            for i, ga in enumerate(groups):
                for j, gb in enumerate(groups):
                    if j <= i or (id(ga), id(gb)) in failed:
                        continue
                    if tree is not None:
                        if frozenset((id(ga), id(gb))) not in tree:
                            continue
                    elif len(loads) > 1 and not (any(ga is g for g in loads) and any(gb is g for g in loads)):
                        continue
                    dist = min(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p in ga.points() for q in gb.points())
                    if best is None or dist < best[0]:
                        best = (dist, ga, gb)
            if best is None or (max_gap is not None and best[0] > max_gap):
                break
            _, ga, gb = best
            if len(gb.pads) + len(gb.routes) > len(ga.pads) + len(ga.routes):
                ga, gb = gb, ga
            ws = widths
            self.thin = heavy = False
            if net.kind == 'power' and widths is None:
                if loads_only:
                    heavy = True                             # a link of the load tree: class width, whatever its two ends are
                elif not (self.heavy_group(ga) and self.heavy_group(gb)):
                    # A branch of a supply net to parts that draw milliamps (see light_pad) is a signal track in all
                    # but name: LIGHT_WIDTH from the start, and not widened afterwards. At class width these
                    # branches (the cell-sense divider 25 mm from the trunk) were the widest and the last things
                    # routed, and the ones left open. The branch may end anywhere on the other group.
                    ws = [max(self.d.min_track, min(net.width, LIGHT_WIDTH))]
                    self.thin = True
                else:
                    # Both groups hold a supply load: the connection carries its current, so it starts and ends on
                    # full-width copper (group_terms), never on a light branch laid earlier. (December 2: the
                    # charge pad J103 hung on R101's 0.2 mm branch, the alternate regulator U103 on R109's.)
                    heavy = True
            r = self.connect(net, ga, gb, level, kind=kind, widths=ws, heavy=heavy)
            self.thin = False
            if r is None:
                failed.add((id(ga), id(gb)))
                failed.add((id(gb), id(ga)))
                continue
            self.commit(r)
            ga.pads += gb.pads
            ga.ends += gb.ends
            ga.routes += gb.routes + [r]
            groups.remove(gb)
            failed = {f for f in failed if id(gb) not in f}
        return len(groups) == 1

    def reset_net(self, net):
        """Take back everything routed for a net (not kept copper); returns what is needed to restore it."""
        saved = [r for r in self.routes[net.code] if not r.locked]
        for r in saved:
            self.uncommit(r)
        old = self.groups[net.code]
        self.groups[net.code] = self._groups_for(net)
        return saved, old

    def restore_net(self, net, saved):
        routes, old = saved
        for r in list(self.routes[net.code]):
            if not r.locked:
                self.uncommit(r)
        for r in routes:
            self.recommit(r)
        self.groups[net.code] = old

    def missing(self, net):
        """Pairs of pads (one per unjoined group pair, nearest) still to connect."""
        groups = self.groups[net.code]
        out = []
        if len(groups) > 1:
            base = max(groups, key=lambda g: len(g.pads))
            for g in groups:
                if g is base:
                    continue
                pa, pb = min(((p, q) for p in base.pads for q in g.pads), key=lambda t: math.hypot(t[0].x - t[1].x, t[0].y - t[1].y))
                out.append((pa, pb, base, g))
        return out

    # -- rip-up -------------------------------------------------------------------------------------------------------
    def path_blockers(self, net, path, need):
        """What routed copper a soft path runs through: {net code: None (the whole net) or [plane stubs]}."""
        F, d = self.F, self.d
        own = self.own(net)
        hit = defaultdict(list)                       # net code -> [(x, y) where it blocks]
        by, prev = defaultdict(list), None
        for l, x, y in path:
            if l < 0:
                for fl in range(d.nfl):
                    for c in F.blockers(fl, np.array([x]), np.array([y]), own, self.via_need(net)):
                        hit[c].append(F.xy(x, y))
                continue
            by[self.rls[l]].append((x, y))
            if prev is not None and prev[0] != l and prev[1:] == (x, y):
                for fl in range(d.nfl):
                    for c in F.blockers(fl, np.array([x]), np.array([y]), own, self.via_need(net)):
                        hit[c].append(F.xy(x, y))
            prev = (l, x, y)
        for fl, pts in by.items():
            a = np.array(pts)
            eff = F.eff(fl, a[:, 0], a[:, 1], own)
            bad = a[eff <= need]
            for x, y in bad.tolist():
                for c in F.blockers(fl, np.array([x]), np.array([y]), own, need):
                    hit[c].append(F.xy(x, y))
        out = {}
        for c, pts in hit.items():
            n = d.nets.get(c)
            if n is None:
                return None
            if n.kind != 'plane':
                out[c] = None
                continue
            P = np.array(pts)
            near = []
            for r in self.routes[c]:
                prims = [('cap', p[0], p[1], q[0], q[1], w / 2) for _, pp, w in r.segs for p, q in zip(pp, pp[1:])]
                prims += [('cap', x, y, x, y, n.via_d / 2) for x, y in r.vias]
                if any((prim_dist(q, P[:, 0], P[:, 1]) < F.cap + n.track_clr + 0.05).any() for q in prims):
                    near.append(r)
            # a stub takes with it every stub that hangs on it
            grew = True
            while grew:
                grew = False
                for r in self.routes[c]:
                    if r not in near and (r.parent in near or r.parent2 in near):
                        near.append(r)
                        grew = True
            if not near:
                return None
            out[c] = near
        return out

    def find_blockers(self, net, level):
        found = {}
        for pa, pb, ga, gb in self.missing(net):
            res = self.connect(net, ga, gb, level, soft=True)
            if res is None:
                return None
            path, cost, w = res
            got = self.path_blockers(net, path, self.need(net, w))
            if got is None:
                return None
            for c, v in got.items():
                if v is None or found.get(c, []) is None:
                    found[c] = None
                else:
                    found[c] = list({id(r): r for r in found.get(c, []) + v}.values())
        return found

    def rippable(self, code):
        n = self.d.nets.get(code)
        if n is None or n.kind in ('diff', 'rf', 'plane') or self.rips[code] >= 4:
            return False
        return any(not r.locked for r in self.routes[code])

    def exchange(self, found, action):
        """Take out what `found` names, run action() (True on success), then put the removed things back by routing
        them afresh. If anything fails, everything is restored exactly as it was. Returns True on success."""
        d = self.d
        if not found or len(found) > 5:
            return False
        whole = [c for c, v in found.items() if v is None]
        stubs = [(c, r) for c, v in found.items() if v is not None for r in v]
        if not all(self.rippable(c) for c in whole) or any(r.locked or r.kind != 'stub' for _, r in stubs) or len(stubs) > 8:
            return False
        saved = {c: self.reset_net(d.nets[c]) for c in whole}
        for _, r in stubs:
            self.uncommit(r)
        before = {c: list(self.routes[c]) for c in {c for c, _ in stubs}}
        undo = []
        ok = action(undo)
        if ok:
            for c, r in stubs:
                for p in r.pads:
                    if self.stub_pad(d.nets[c], p) is None:
                        ok = False
                        break
                if not ok:
                    break
        if ok:
            for c in sorted(whole, key=lambda c: -sum(r.length() for r in saved[c][0])):
                nb = d.nets[c]
                if not self.route_net(nb, self.level_of(nb), self.kind_of(nb)):
                    ok = False
                    break
        if ok:
            for c in whole:
                self.rips[c] += 1
            return True
        for c in before:
            for r in list(self.routes[c]):
                if r not in before[c]:
                    self.uncommit(r)
        for c in whole:
            self.restore_net(d.nets[c], saved[c])
        for fn in undo:
            fn()
        for _, r in stubs:
            self.recommit(r)
        return False

    def rip_and_route(self, net, level, kind='signal'):
        """Rip up what blocks this net, route it, then put the ripped things back. All or nothing."""
        found = self.find_blockers(net, level)
        if not found:
            return False

        def action(undo):
            mine = self.reset_net(net)
            undo.append(lambda: self.restore_net(net, mine))
            return self.route_net(net, level, kind)
        return self.exchange(found, action)

    def rip_for_stub(self, net, pad, reach=6.0):
        """The same exchange for a plane pad that found no place for its via."""
        F = self.F
        fl = pad.fls[0]
        m = int(reach / self.h)
        ix, iy = F.ix(pad.x), F.iy(pad.y)
        win = (ix - m, iy - m, ix + m, iy + m)
        for w in self.widths_for(net, [pad])[-1:]:
            src = self.pad_terms(pad, net, w, soft=True)
            if not src:
                return False
            p = self.params(net, w, [fl], goal_via=True, via_cost=STUB_VIA_COST, window=win, max_expand=600000, allow_via=False,
                            pen='stub', soft=True)
            path, cost = self.search(p, src, [])
            if path is None:
                return False
            found = self.path_blockers(net, path, self.need(net, w))
            if not found:
                return False

            def action(undo):
                r = self.stub_pad(net, pad, reach)
                if r is not None:
                    undo.append(lambda: self.uncommit(r))
                return r is not None
            return self.exchange(found, action)
        return False

    def cluster_fix(self, net, tries=10, level=2):
        """For a net that stays walled in: take it out together with the nets in its way and route that small group
        again in one order after another until all of them fit (a bus fanning into a row of pins needs the right
        order, and that is all it needs). Everything is put back as it was if no order works."""
        import random
        d = self.d
        level = 0 if net.code in self.front_only else level
        found = self.find_blockers(net, level)
        if not found:
            return False
        whole = [c for c, v in found.items() if v is None]
        stubs = [(c, r) for c, v in found.items() if v is not None for r in v]
        if not all(self.rippable(c) or self.rips[c] >= 4 for c in whole) or any(r.locked or r.kind != 'stub' for _, r in stubs):
            return False
        if any(d.nets[c].kind not in ('signal', 'power') or c in self.front_only for c in whole) or len(whole) > 7 or len(stubs) > 6:
            return False
        nets = [net] + [d.nets[c] for c in whole]
        saved = {n.code: self.reset_net(n) for n in nets}
        for _, r in stubs:
            self.uncommit(r)
        before = {c: list(self.routes[c]) for c in {c for c, _ in stubs}}
        rng = random.Random(len(nets) * 7919 + net.code)
        failed = set()
        for grown in range(3):
            # If no order of the group fits, the net that failed is held by something outside the group: that joins the
            # group (up to seven nets) and the orders are tried again. A knot of three nets round one part needs this.
            orders = [list(nets), [net] + sorted(nets[1:], key=self.span), sorted(nets, key=self.span), nets[::-1]]
            while len(orders) < tries:
                o = list(nets)
                rng.shuffle(o)
                orders.append(o)
            outside = {}
            for order in orders:
                if time.time() > self.deadline + 120:
                    break
                ok = True
                for n in order:
                    if not (self.route_net(n, self.level_of(n), self.kind_of(n)) or (level >= 2 and self.route_net(n, 2, self.kind_of(n)))):
                        ok = False
                        failed.add(n.code)
                        if len(outside) < 4:
                            for c, v in (self.find_blockers(n, self.level_of(n)) or {}).items():
                                if v is None and all(c != q.code for q in nets):
                                    outside[c] = True
                        break
                if ok:
                    for c, r in stubs:
                        if any(self.stub_pad(d.nets[c], p) is None for p in r.pads):
                            ok = False
                            break
                if ok:
                    return True
                for n in nets:
                    self.reset_net(n)
                for c in before:
                    for r in list(self.routes[c]):
                        if not any(r is q for q in before[c]):
                            self.uncommit(r)
            add = [c for c in outside if c in d.nets and d.nets[c].kind in ('signal', 'power') and c not in self.front_only
                   and any(not r.locked for r in self.routes[c])]
            if not add or len(nets) + len(add) > 7 or time.time() > self.deadline + 120:
                break
            for c in add:
                saved[c] = self.reset_net(d.nets[c])
                nets.append(d.nets[c])
        for n in nets:
            self.restore_net(n, saved[n.code])
        for _, r in stubs:
            self.recommit(r)
        return False

    def level_of(self, net):
        return 0 if net.code in self.front_only else 1

    def kind_of(self, net):
        return 'power' if net.kind == 'power' else 'signal'


    # -- differential pairs -------------------------------------------------------------------------------------------
    def pair_end(self, pp, pn, np_, nn, w, gap, need_c, o=0.0):
        """Ways to bring one end of a pair together: straight out of both pads, a 45 degree step to the pair's pitch,
        then the point G from which the two run as one. o moves the pair sideways off the middle of the two pads (to
        the left of the way out): then one track steps further than the other, which is how skew is taken out."""
        F = self.F
        out = []
        if pp.axis is None or pn.axis is None or pp.axis % 4 != pn.axis % 4 or 0 not in pp.fls or 0 not in pn.fls:
            return out
        half = (w + gap) / 2
        clr = max(np_.clr, nn.clr)
        own = (self.d.alias[np_.code], -1)
        for d_idx, g0 in ((pp.out, 0.0), ((pp.out + 4) % 8, 0.8)):
            if d_idx & 1:
                continue
            dx, dy = DIRS[d_idx]
            lx, ly = dy, -dx
            M = ((pp.x + pn.x) / 2, (pp.y + pn.y) / 2)
            if abs((pn.x - pp.x) * dx + (pn.y - pp.y) * dy) > 0.02:
                continue
            sp = (pp.x - M[0]) * lx + (pp.y - M[1]) * ly
            if abs(sp) < 1e-6:
                continue
            sg = 1 if sp > 0 else -1
            delta = abs(abs(sp) - half)
            oo = max(-delta, min(delta, o)) if abs(sp) > half else 0.0
            jog = {1: abs(sg * abs(sp) - (oo + sg * half)), -1: abs(-sg * abs(sp) - (oo - sg * half))}     # P, N
            conv = max(jog.values())
            a = max(pp.long, pn.long) / 2 + 0.10
            base = a + conv + 0.15
            C = (M[0] + lx * oo, M[1] + ly * oo)
            found = None
            for k in range(int(3.0 / self.h)):
                gx, gy = C[0] + dx * base, C[1] + dy * base
                if dx:
                    ix = (int(math.ceil((gx - F.ox) / self.h - 1e-6)) if dx > 0 else int(math.floor((gx - F.ox) / self.h + 1e-6))) + dx * k
                    iy = F.iy(C[1])
                    G = (F.xy(ix, iy)[0], C[1])
                else:
                    iy = (int(math.ceil((gy - F.oy) / self.h - 1e-6)) if dy > 0 else int(math.floor((gy - F.oy) / self.h + 1e-6))) + dy * k
                    ix = F.ix(C[0])
                    G = (C[0], F.xy(ix, iy)[1])
                if not (0 <= ix < F.nx and 0 <= iy < F.ny):
                    break
                if float(F.eff(0, ix, iy, own)) > need_c:
                    found = (ix, iy, G)
                    break
            if not found:
                continue
            ix, iy, G = found
            stubs = {}
            for pad, s, net, key in ((pp, sg, np_, 1), (pn, -sg, nn, -1)):
                c = (pad.x, pad.y)
                lat = oo + s * half
                pts = tidy([c, (c[0] + dx * a, c[1] + dy * a),
                            (M[0] + lx * lat + dx * (a + jog[key]), M[1] + ly * lat + dy * (a + jog[key])),
                            (M[0] + lx * lat + dx * (a + conv), M[1] + ly * lat + dy * (a + conv))])
                if turns_ok(pts) and F.exact_ok(0, sample(pts), w / 2, (net.code, -1), clr):
                    stubs[net.code] = pts
            if len(stubs) == 2:
                out.append(dict(G=G, Gs=(C[0] + dx * (a + conv), C[1] + dy * (a + conv)), ix=ix, iy=iy, d=d_idx, s=sg,
                                stubs=stubs, g0=g0, delta=delta if abs(sp) > half else 0.0))
        return out

    def pair_try(self, np_, nn, ends, oa=0.0, ob=0.0):
        """One attempt at a coupled pair. Returns (lines per net or None, why, the two end records)."""
        F, d = self.F, self.d
        w, gap = np_.dp_width, np_.dp_gap
        half = (w + gap) / 2
        clr = max(np_.clr, nn.clr)
        need_c = half + w / 2 + (clr - d.cmin) + LATTICE_MARGIN
        A = self.pair_end(*ends[0], np_, nn, w, gap, need_c, oa)
        B = self.pair_end(*ends[1], np_, nn, w, gap, need_c, ob)
        if not A or not B:
            return None, 'the pads of one end cannot be brought together (not side by side, or boxed in)', None
        own = (d.alias[np_.code], -1)
        best = None
        for ea in A:
            dst = [Term(0, eb['ix'], eb['iy'], head=eb['d']) for eb in B if eb['s'] == -ea['s']]
            if not dst:
                continue
            src = [Term(0, ea['ix'], ea['iy'], head=ea['d'], g0=ea['g0'])]
            p = self.params(np_, w, [0], own=own, need=need_c, turn_cost=0.8, allow_via=False)
            path, cost = self.search(p, src, dst)
            if path is not None and (best is None or cost < best[0]):
                best = (cost, path, ea)
        if best is None:
            twisted = not any(eb['s'] == -ea['s'] for ea in A for eb in B)
            return None, ('the pair would have to cross itself to reach its pads from the sides that are open' if twisted
                          else 'no room for the coupled pair on the front'), None
        _, path, ea = best
        runs, _ = self.split_path(path)
        c = list(runs[0][1])
        eb = [e for e in B if (e['ix'], e['iy']) == tuple(c[-1]) and e['s'] == -ea['s']][0]

        def lead(e):                       # lattice steps of the straight lead that the first bend may use up
            return max(0, int((math.hypot(e['G'][0] - e['Gs'][0], e['G'][1] - e['Gs'][1]) - 0.1) / self.h))
        ka, kb = lead(ea), lead(eb)
        da, db = DIRS[ea['d']], DIRS[eb['d']]
        if ka:
            c = [(c[0][0] - da[0] * ka, c[0][1] - da[1] * ka)] + c
        if kb:
            c = c + [(c[-1][0] - db[0] * kb, c[-1][1] - db[1] * kb)]
        c = self.smooth(0, c, need_c, own, reach=6)
        c = c[(1 if ka else 0):(len(c) - 1 if kb else len(c))]
        L = [F.xy(*q) for q in c]
        centre = None
        for q in refit_start(L, ea['Gs'], ea['d']):
            for z in refit_start(tidy(q)[::-1], eb['Gs'], eb['d']):
                z = tidy(z[::-1])
                if len(z) >= 2 and turns_ok(z, 45.0):
                    centre = z
                    break
            if centre:
                break
        if centre is None:
            return None, 'the centre line could not be fitted to the pad ends', None
        lines = {}
        for net, s in ((np_, ea['s']), (nn, -ea['s'])):
            off = offset_poly(centre, s * half)
            for (p0, p1), (q0, q1) in zip(zip(centre, centre[1:]), zip(off, off[1:])):
                u, v = _unit(*p0, *p1), (q1[0] - q0[0], q1[1] - q0[1])
                if u[0] * v[0] + u[1] * v[1] < 0.03:
                    return None, 'a bend of the pair is too tight to split into two tracks', None
            sa, sb = ea['stubs'][net.code], eb['stubs'][net.code]
            if math.hypot(sa[-1][0] - off[0][0], sa[-1][1] - off[0][1]) > 1e-5 or math.hypot(sb[-1][0] - off[-1][0], sb[-1][1] - off[-1][1]) > 1e-5:
                return None, 'internal: the pair ends do not meet their pads', None
            pts = tidy(sa + off[1:-1] + sb[::-1])
            if not turns_ok(pts) or not F.exact_ok(0, sample(pts), w / 2, (net.code, -1), clr):
                return None, 'the split tracks fail the exact clearance check', None
            lines[net.code] = pts
        return lines, '', (ea, eb)

    def route_pair(self, np_, nn):
        """Both nets of a pair as coupled tracks on the front. Returns a report entry; coupled False if it could not."""
        w, gap = np_.dp_width, np_.dp_gap
        entry = dict(pair=np_.name[:-2], coupled=False, why='')
        if len(np_.pads) != 2 or len(nn.pads) != 2:
            entry['why'] = 'each net of a coupled pair needs exactly two pads'
            return entry
        ends = []
        for pp in np_.pads:
            same = [q for q in nn.pads if q.ref == pp.ref]
            if len(same) != 1:
                entry['why'] = f'no partner pad for {pp.name}'
                return entry
            ends.append((pp, same[0]))
        lines, why, ee = self.pair_try(np_, nn, ends)
        if lines is None:
            entry['why'] = why
            return entry
        skew = poly_len(lines[np_.code]) - poly_len(lines[nn.code])
        # Skew: where the pads stand further apart than the pair, let one track step more than the other.
        if abs(skew) > 0.4 * np_.skew_max:
            rest, o = skew, [0.0, 0.0]
            for i, e in enumerate(ee):
                if e['delta'] > 0.02:
                    o[i] = max(-e['delta'], min(e['delta'], e['s'] * rest / (2 * (math.sqrt(2) - 1))))
                    rest -= 2 * e['s'] * o[i] * (math.sqrt(2) - 1)
            l2, _, e2 = self.pair_try(np_, nn, ends, o[0], o[1])
            if l2 is not None and (e2[0]['d'], e2[1]['d']) == (ee[0]['d'], ee[1]['d']):
                s2 = poly_len(l2[np_.code]) - poly_len(l2[nn.code])
                if abs(s2) < abs(skew):
                    lines, skew = l2, s2
        # What is left: small bumps in the shorter track, away from its partner, on its straight stretches.
        bumps = 0
        side = {np_.code: ee[0]['s'], nn.code: -ee[0]['s']}
        while abs(skew) > 0.6 * np_.skew_max and bumps < 8:
            short = nn if skew > 0 else np_
            got = self.bump(lines[short.code], side[short.code], w, (short.code, -1), max(np_.clr, nn.clr))
            if got is None:
                break
            lines[short.code] = got
            bumps += 1
            skew = poly_len(lines[np_.code]) - poly_len(lines[nn.code])
        entry['skew_bumps'] = bumps
        for net in (np_, nn):
            r = Route(net.code, 'diff')
            r.segs = [(0, lines[net.code], w)]
            r.pads = list(net.pads)
            r.locked = True
            self.commit(r)
            g = Group(net.pads)
            g.routes = [r]
            self.groups[net.code] = [g]
        lp, ln = poly_len(lines[np_.code]), poly_len(lines[nn.code])
        entry.update(coupled=True, why='', length_p=round(lp, 3), length_n=round(ln, 3), skew=round(abs(lp - ln), 3),
                     width=w, gap=gap, skew_allowed=np_.skew_max, matched=abs(lp - ln) <= np_.skew_max)
        return entry

    def bump(self, pts, side, w, own, clr, c=0.15, flat=0.2):
        """The polyline with one trapezoid step of height c to the given side (1 left of travel, -1 right) in the middle
        of its longest straight stretch that has room for it, or None. Each adds 2c(sqrt 2 - 1) of length."""
        F = self.F
        order = sorted(range(2, len(pts) - 3), key=lambda i: -math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]))
        for i in order:
            p, q = pts[i], pts[i + 1]
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            if L < 2 * c + flat + 0.5:
                break
            u = ((q[0] - p[0]) / L, (q[1] - p[1]) / L)
            if octant(*u) is None or octant(*u) & 1:
                continue                                  # on axis-parallel stretches only: the step then runs at 45 degrees
            n = (u[1] * side, -u[0] * side)
            for t0 in np.arange(0.25, L - (2 * c + flat) - 0.25 + 1e-9, 0.2):
                a = (p[0] + u[0] * t0, p[1] + u[1] * t0)
                b = (a[0] + (u[0] + n[0]) * c, a[1] + (u[1] + n[1]) * c)
                e = (b[0] + u[0] * flat, b[1] + u[1] * flat)
                g = (e[0] + (u[0] - n[0]) * c, e[1] + (u[1] - n[1]) * c)
                new = pts[:i + 1] + [a, b, e, g] + pts[i + 1:]
                if turns_ok(new) and F.exact_ok(0, sample([a, b, e, g]), w / 2, own, clr):
                    return new
        return None

    def unpair(self, np_, nn):
        for net in (np_, nn):
            for r in list(self.routes[net.code]):
                self.uncommit(r)
            self.groups[net.code] = self._groups_for(net)

    def route_pairs(self, pairs):
        """Every order of the pairs is tried (they compete for the same gap); the one that couples most is kept."""
        import itertools
        best = None
        orders = list(itertools.permutations(pairs))[:24]
        for order in orders:
            res = [self.route_pair(p, n) for p, n in order]
            score = (sum(e['coupled'] for e in res), -sum(e.get('length_p', 0) for e in res))
            for p, n in order:
                self.unpair(p, n)
            if best is None or score > best[0]:
                best = (score, order)
            if score[0] == len(pairs):
                break
        return [self.route_pair(p, n) for p, n in best[1]] if best else []

    # -- a via beside every plane pad -----------------------------------------------------------------------------------
    def stub_pad(self, net, pad, reach=3.5):
        F, d = self.F, self.d
        fl = pad.fls[0]
        if fl not in self.rl_of:
            return None
        rl = self.rl_of[fl]
        m = int(reach / self.h)
        ix, iy = F.ix(pad.x), F.iy(pad.y)
        win = (ix - m, iy - m, ix + m, iy + m)
        widths = self.widths_for(net, [pad])
        light = net.code != self.d.ground and self.light_pad(pad)
        if light and LIGHT_WIDTH < min(widths) - 1e-9:
            widths.append(max(self.d.min_track, LIGHT_WIDTH))    # a light branch of a supply: a narrow track to its via, if nothing wider fits
        floor = min(self.widths_for(net, [pad]))                 # narrower than this is a light branch
        for w in widths:
            src = self.pad_terms(pad, net, w)
            if not src:
                continue
            for t in src:
                t.g0 = 0.0                                       # inward is as good as outward for a via
            # a supply load's stub does not end on a light pad's narrow one: it would hang on that track
            dst = [t for r in self.routes[net.code] if r.kind == 'stub' and (light or not r.thin) for t in r.terms
                   if t.rl == rl and win[0] <= t.ix <= win[2] and win[1] <= t.iy <= win[3]]
            # supply copper already on the board that leads to a via (laid by rule before this router ran) is as good
            # a place to end as another pad's stub: the pad then hangs on copper that is known to reach the pour
            kept_at = {}
            for g in self.groups.get(net.code, []):
                if not any(len(e[0]) > 1 for e in g.ends):
                    continue
                for fls, x, y, mask in g.ends:
                    if fl in fls:
                        ex, ey = F.ix(x), F.iy(y)
                        if win[0] <= ex <= win[2] and win[1] <= ey <= win[3] and float(F.eff(fl, ex, ey, self.own(net))) > self.need(net, w):
                            dst.append(Term(rl, ex, ey, mask=mask, exact=(x, y)))
                            kept_at[(ex, ey)] = g
            p = self.params(net, w, [fl], goal_via=True, via_cost=STUB_VIA_COST, window=win, max_expand=600000, allow_via=False,
                            pen='stub')
            path, cost = self.search(p, src, dst)
            if path is None:
                continue
            r = self.build(net, w, path, src, dst, 'stub')
            if r is None:
                continue
            r.pads = [pad]
            r.thin = light and (w < floor - 1e-9 or (r.parent is not None and r.parent.thin) or (r.parent2 is not None and r.parent2.thin))
            if path[-1][0] >= 0 and not r.vias:
                r.kept = kept_at.get((path[-1][1], path[-1][2]))
            return self.commit(r)
        return None

    def plane_stubs(self):
        d = self.d
        todo = []
        for n in d.nets.values():
            if n.kind != 'plane':
                continue
            pth = [q for q in n.pads if q.hole is not None and not q.smd]
            for p in n.pads:
                if not p.smd or not p.fls or p.fls[0] == n.plane:
                    continue
                if any(float(prim_dist(p.prims[p.fls[0]], q.x, q.y)) <= 0 for q in pth):
                    continue                                   # it sits on a plated hole of its own net already
                g = next((g for g in self.groups.get(n.code, []) if p in g.pads), None)
                if g is not None and (any(len(e[0]) > 1 for e in g.ends) or any(q.hole is not None and not q.smd for q in g.pads)):
                    continue                                   # existing copper takes it to a via or a plated hole
                todo.append((n, p))
        todo.sort(key=lambda t: (not t[1].fine, t[1].short, t[1].x, t[1].y))
        self.plane_todo = todo
        self.plane_fail = []
        done = 0
        for n, p in todo:
            if self.stub_pad(n, p):
                done += 1
            else:
                self.plane_fail.append((n, p))
        log(f'plane pads: {done} of {len(todo)} have a via ({sum(len(r.vias) for rs in self.routes.values() for r in rs if r.kind == "stub")} vias)')

    def retry_plane(self):
        for n, p in list(self.plane_fail):
            if time.time() > self.deadline:
                break
            if self.stub_pad(n, p, reach=6.0) or self.rip_for_stub(n, p):
                self.plane_fail.remove((n, p))

    # -- the whole board ----------------------------------------------------------------------------------------------
    def span(self, net):
        xs, ys = [p.x for p in net.pads], [p.y for p in net.pads]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))

    def run(self):
        d = self.d
        self.prepare()
        nets = sorted((n for n in d.nets.values() if n.code and len(n.pads) > 0), key=lambda n: n.name)
        self.uncoupled = []
        todo_pairs, self.pairs = [], []
        for n in nets:
            if n.kind == 'diff' and n.name.endswith('_P'):
                m = d.nets[n.partner]
                if len(self.groups[n.code]) == 1 and len(self.groups[m.code]) == 1:
                    self.pairs.append(dict(pair=n.name[:-2], coupled=None, why='already routed on the board; left as it is'))
                    log(f'pair {n.name[:-2]}: already routed on the board')
                else:
                    todo_pairs.append((n, m))
        routed_pairs = self.route_pairs(todo_pairs)
        self.pairs += routed_pairs
        for e in routed_pairs:
            if e['coupled']:
                log(f"pair {e['pair']}: coupled, {e['length_p']} / {e['length_n']} mm, skew {e['skew']} mm"
                    + ('' if e['matched'] else f" (over the {e['skew_allowed']} mm allowed)"))
            else:
                log(f"pair {e['pair']}: NOT coupled ({e['why']})")
                self.uncoupled += [n for n in nets if n.kind == 'diff' and n.name[:-2] == e['pair']]
        for n in sorted((n for n in nets if n.kind == 'rf'), key=self.span):
            ok = self.route_net(n, 0, 'rf')
            for r in self.routes[n.code]:
                r.locked = True
            log(f'rf {n.name}: {"routed" if ok else "NOT routed"} on the front')
        self.close_doors()
        self.front_only = {n.code for n in self.uncoupled}
        order = sorted((n for n in nets if n.kind in ('power', 'signal') or n in self.uncoupled), key=self.span)
        self.order = [n for n in order if len(self.groups[n.code]) > 1]
        self.plane_done = False
        self.use_back = self.attempts < 1
        pending = self.one_pass([])
        best = (len(pending) + len(self.plane_fail), self.snapshot(), list(pending))
        # What could not be routed goes first in a fresh attempt: a long net routed last finds itself walled in, and
        # routed first it is the others that go round it. Kept only if it leaves less undone.
        hard = []
        for attempt in range(self.attempts):
            if not pending or time.time() > self.deadline - 90:
                break
            hard = sorted({n.code: n for n in hard + pending}.values(), key=self.span)
            log(f'starting again with these first: {" ".join(n.name for n in hard)}')
            self.log.append(f'fresh attempt {attempt + 1} of {self.attempts} allowed, with these nets first: {" ".join(n.name for n in hard)}')
            for n in self.order:
                self.reset_net(n)
            self.use_back = attempt == self.attempts - 1      # by count, not by the clock: two runs then do the same
            pending = self.one_pass(hard)
            score = len(pending) + len(self.plane_fail)
            if score < best[0]:
                best = (score, self.snapshot(), list(pending))
        if len(pending) + len(self.plane_fail) > best[0]:
            self.restore(best[1])
            pending = best[2]
        # A last try for what is left, on any layer, with the rip-up counters cleared.
        self.rips.clear()
        for n in list(pending):
            lv = 0 if n.code in self.front_only else 2
            if time.time() < self.deadline and (self.route_net(n, lv, self.kind_of(n)) or self.rip_and_route(n, lv, self.kind_of(n))
                                                or self.cluster_fix(n, tries=24)):
                pending.remove(n)
        self.pending = pending
        self.off_the_back()
        self.why = {}
        for n in pending:                                  # say what is in the way
            found = self.find_blockers(n, 0 if n.code in self.front_only else 2)
            if found:
                self.why[n.code] = 'in the way: ' + ', '.join(sorted(d.nets[c].name for c in found if c in d.nets))
        for n in nets:
            if n.kind == 'plane':
                failed = []
                for rnd in range(4):                    # a bridge that had to move other nets can cut the pour again
                    made, failed = self.join_islands(n)
                    if not made:
                        break
                self.island_fail += [(n, g) for g in failed]
        log(f'routing done: {len(pending)} nets incomplete, {len(self.plane_fail)} plane pads without a via, '
            f'{len(self.island_fail)} pour islands not joined')

    def light_pad(self, pad):
        """Does this pad draw milliamps at most? See light_ref."""
        return light_ref(pad.ref, pad.short, pad.long)

    def off_the_back(self):
        """The back is the visible face, and a track there was some net's last resort while the board was still
        filling up. With the board complete, each such net is taken out and routed again on the front and the
        inner layer only, moving other nets if that is what it takes (all or nothing); if that fails the net goes
        back as it was and its back track stays, reported."""
        d = self.d
        back = {fl for fl in d.avoid_fls if fl != 0}
        on_back = lambda n: any(fl in back for r in self.routes[n.code] for fl, _, _ in r.segs)
        todo = [n for n in d.nets.values() if n.code and n.kind in ('signal', 'power') and on_back(n) and n.code not in self.front_only]
        if not todo:
            return
        self.rips.clear()
        for n in sorted(todo, key=self.span):
            if time.time() > self.deadline + 180:
                break
            saved = self.reset_net(n)
            kind = self.kind_of(n)
            ok = self.route_net(n, 1, kind) or self.rip_and_route(n, 1, kind) or self.cluster_fix(n, tries=24, level=1)
            if ok and not on_back(n) and len(self.groups[n.code]) == 1:
                log(f'{n.name}: taken off the back')
            else:
                self.restore_net(n, saved)
                log(f'{n.name}: no way without the back; its back track stays')
        left = [n.name for n in d.nets.values() if n.code and n.kind in ('signal', 'power') and on_back(n)]
        if left:
            self.log.append('tracks on the back that could not be taken off it: ' + ', '.join(sorted(left)))

    def join_islands(self, net):
        """A pour on a layer that also carries tracks can be cut into pieces. Find the pieces of this net's plane that
        hold its vias, and join them with tracks on the other layers."""
        from scipy import ndimage
        F, d = self.F, self.d
        fl = net.plane
        z = next((z for z in d.zones if z['net'] == net.code and fl in z['fls']), None)
        zc, minw = (max(z['clr'], net.clr), z['minw']) if z else (0.2, 0.2)
        own = self.own(net)
        e = np.where((F.n1[fl] == own[0]) | (F.n1[fl] == own[1]), F.d2[fl], F.d1[fl])
        # judged a little on the safe side: a piece counted as cut off when it is not only costs one more bridge
        lab, _ = ndimage.label((e > (zc - d.cmin) + minw / 2 + 0.03) & F.inside, structure=np.ones((3, 3)))

        def labels_at(x, y, radius):
            """The pieces of pour that touch a round land of this net: all of them, the land joins them."""
            reach = radius + minw / 2 - 0.05
            k = int(reach / self.h) + 1
            ix, iy = F.ix(x), F.iy(y)
            x0, y0 = max(0, ix - k), max(0, iy - k)
            v = lab[y0:iy + k + 1, x0:ix + k + 1]
            yy, xx = np.mgrid[y0:y0 + v.shape[0], x0:x0 + v.shape[1]]
            near = (xx - ix) ** 2 + (yy - iy) ** 2 <= (reach / self.h) ** 2
            return set(np.unique(v[near & (v > 0)]).tolist())
        routes = [r for r in self.routes[net.code]]
        units = [dict(pads=list(r.pads), routes=[r], labels=set().union(*[labels_at(x, y, net.via_d / 2) for x, y in r.vias]))
                 for r in routes]
        for p in net.pads:
            if p.hole is not None and not p.smd and fl in p.fls:
                units.append(dict(pads=[p], routes=[], labels=labels_at(p.x, p.y, p.short / 2)))
        for g in self.groups.get(net.code, []):
            for efl, x, y, _ in g.ends:
                if len(efl) > 1:
                    units.append(dict(pads=list(g.pads), routes=[], labels=labels_at(x, y, net.via_d / 2), ends=g.ends))
        parent = list(range(len(units)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for i, u in enumerate(units):
            for j in range(i):
                v = units[j]
                same_copper = any(p is q for p in u['pads'] for q in v['pads']) or any(
                    a.parent is b or b.parent is a or a.parent2 is b or b.parent2 is a for a in u['routes'] for b in v['routes'])
                same_copper = same_copper or any(a.kept is not None and any(p is q for p in a.kept.pads for q in w['pads'])
                                                 for x, w in ((u, v), (v, u)) for a in x['routes'])
                if same_copper or u['labels'] & v['labels']:
                    parent[find(i)] = find(j)
        groups = {}
        for i, u in enumerate(units):
            g = groups.setdefault(find(i), Group([]))
            g.pads += [p for p in u['pads'] if not any(p is q for q in g.pads)]
            g.routes += u['routes']
            if u.get('ends') and not any(e is u['ends'][0] for e in g.ends):
                g.ends += u['ends']                        # existing supply copper: a bridge may end anywhere along it
        groups = [g for g in groups.values() if g.pads]
        if len(groups) < 2:
            return 0, []
        main = max(groups, key=lambda g: len(g.pads))
        rest = [g for g in groups if g is not main]
        log(f'{net.name}: its pour on {d.lname[fl]} is in {len(groups)} pieces; joining them')
        # A bridge is as wide as what it feeds needs. A piece that feeds milliamps only (see light_pad) may be joined
        # by a LIGHT_WIDTH track, which fits where a class-width one does not; any other piece gets the class width
        # or its neck. The back is the visible face: a bridge goes there only when moving other nets out of the way
        # on the front and the inner layer has failed too.
        heavy = self.widths_for(net, [])
        thin = [max(d.min_track, min(net.width, LIGHT_WIDTH))]
        made, failed, moved = 0, [], False

        def bridge(g, levels=(0, 1), narrow=False):
            light = all(self.light_pad(p) for p in g.pads)
            widths = heavy + thin if (narrow or light) else heavy
            for lv in levels:
                # a piece that holds a supply load is joined to full-width copper, not to a light pad's narrow stub
                rt = self.connect(net, main, g, lv, kind='bridge', widths=widths, heavy=not light)
                if rt is not None:
                    rt.thin = light and any(w < heavy[-1] - 1e-9 for _, _, w in rt.segs)
                    rt.pads = [g.pads[0], main.pads[0]]
                    return self.commit(rt)
            return None
        for sweep in range(2):                          # a piece that could not be reached may be once main has grown
            todo, failed = (rest if sweep == 0 else failed), []
            while todo and time.time() < self.deadline + 120:
                g = min(todo, key=lambda g: min(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p in g.points() for q in main.points()))
                todo.remove(g)
                rt = bridge(g)
                if rt is None and sweep == 1:           # move what is in the way, all or nothing; then narrow; then the back
                    for level, narrow in ((1, False), (1, True), (2, True)):
                        res = self.connect(net, main, g, level, soft=True, widths=(heavy + thin if narrow else heavy)[-1:],
                                           heavy=not all(self.light_pad(p) for p in g.pads))
                        found = self.path_blockers(net, res[0], self.need(net, res[2])) if res else None
                        got = []

                        def action(undo, level=level, narrow=narrow):
                            r2 = bridge(g, tuple(range(level + 1)), narrow)
                            if r2 is not None:
                                got.append(r2)
                                undo.append(lambda: self.uncommit(r2))
                            return r2 is not None
                        if found and self.exchange(found, action):
                            rt, moved = got[0], True
                        else:
                            rt = bridge(g, tuple(range(level + 1)), narrow)
                        if rt is not None:
                            if narrow and not all(self.light_pad(p) for p in g.pads):
                                self.log.append(f'{net.name}: the piece of pour at {g.pads[0].name} is joined by a {thin[0]} mm track though it is not a light branch')
                            break
                if rt is None:
                    failed.append(g)
                    continue
                made += 1
                main.pads += g.pads
                main.routes += g.routes + [rt]
            if not failed:
                break
        return (made if (moved or failed) else 0), failed


    def one_pass(self, first):
        """Route every net once, then let the ones left over rip up what blocks them. `first` are routed before all
        others. Returns the nets still incomplete."""
        d = self.d
        widths = lambda n: [n.dp_width] if n.code in self.front_only else None
        go = lambda n: self.route_net(n, self.level_of(n), self.kind_of(n), widths=widths(n))
        # First of all the very short hops of every net (two pads of one part facing each other, a capacitor beside its
        # pin): each is nearly a straight line, and nothing must be laid across it before it is made.
        for n in self.order:
            self.route_net(n, self.level_of(n), self.kind_of(n), widths=widths(n), max_gap=SHORT_HOP)
        pending = [n for n in first if not go(n)]
        rest = [n for n in self.order if n not in first]
        # Short nets, while nothing is in their way; then a via beside every plane pad; then the long nets, which
        # have the room to go round the vias. Each search weighs a via against the detour that avoids it.
        pending += [n for n in rest if self.span(n) <= self.short_span and not go(n)]
        if not self.plane_done:
            self.plane_stubs()
            self.plane_done = True
        self.retry_plane()
        pending += [n for n in rest if self.span(n) > self.short_span and not go(n)]
        log(f'pass: {len(self.order) - len(pending)} of {len(self.order)} nets complete, {len(self.plane_fail)} plane pads without a via; '
            'searches: ' + ', '.join(f'{k} {v[0]} ({v[1]:.1f} s)' for k, v in sorted(self.stat.items())))
        # The back is the visible face. While fresh attempts are still to come a net that finds no way on the front
        # and the inner layer is left over (it then goes first in the next attempt, which is usually all it needs);
        # only the last attempt may put it on the back.
        for level in ((1, 2) if self.use_back else (1,)):
            for n in list(pending):
                if time.time() > self.deadline:
                    break
                lv = min(level, 0 if n.code in self.front_only else level)
                ok = (level == 2 and lv == 2 and self.route_net(n, 2, self.kind_of(n))) or self.rip_and_route(n, lv, self.kind_of(n))
                if ok:
                    pending.remove(n)
            self.retry_plane()
            log(f'after rip-up with {"+".join(d.lname[fl] for fl in self.layers_for(level))}: {len(pending)} nets incomplete'
                + (f' ({" ".join(n.name for n in pending)})' if pending else '') + f', {len(self.plane_fail)} plane pads without a via')
            if 0 < len(pending) <= 4:
                for n in list(pending):
                    if self.cluster_fix(n, level=level):
                        pending.remove(n)
                log(f'after re-ordering the nets round each one left: {len(pending)} nets incomplete'
                    + (f' ({" ".join(n.name for n in pending)})' if pending else ''))
            if not pending:
                break
        return pending

    def snapshot(self):
        return {c: list(rs) for c, rs in self.routes.items()}, dict(self.groups), list(self.plane_fail)

    def restore(self, snap):
        routes, groups, fail = snap
        for c in set(self.routes) | set(routes):
            want = routes.get(c, [])
            for r in list(self.routes[c]):
                if not any(r is q for q in want):
                    self.uncommit(r)
            for r in want:
                if not any(r is q for q in self.routes[c]):
                    self.recommit(r)
        self.groups = dict(groups)
        self.plane_fail = list(fail)

    # -- results --------------------------------------------------------------------------------------------------------
    def collect_unrouted(self):
        d = self.d
        out = []
        for n in d.nets.values():
            if not n.code or n.kind == 'plane' or n.code not in self.groups:
                continue
            for pa, pb, _, _ in self.missing(n):
                out.append(dict(net=n.name, a=pa.name, b=pb.name, a_xy=self.bxy(pa.x, pa.y), b_xy=self.bxy(pb.x, pb.y),
                                reason='no legal path found' + ('; ' + self.why[n.code] if n.code in self.why else '')))
        for n, g in self.island_fail:
            p = g.pads[0]
            out.append(dict(net=n.name, a=p.name, b=f'the rest of the {d.lname[n.plane]} pour', a_xy=self.bxy(p.x, p.y), b_xy=None,
                            reason='this piece of the pour is cut off by tracks and no bridge could be routed'))
        for n, p in getattr(self, 'plane_fail', []):
            out.append(dict(net=n.name, a=p.name, b=f'{d.lname[n.plane]} plane', a_xy=self.bxy(p.x, p.y), b_xy=None,
                            reason='no legal place for a via beside the pad'))
        return out

    def bxy(self, x, y):
        """Page millimetres -> board coordinates (from the outline's top-left corner, front view)."""
        return [round(x - self.d.bbox[0], 3), round(y - self.d.bbox[1], 3)]


# ---- writing, DRC, report ---------------------------------------------------------------------------------------------
class Output:
    def __init__(self, router, out):
        self.r = router
        self.out = Path(out)
        self.created = []
        self.by_uuid = {}
        self.repairs = []

    def write(self):
        r, d = self.r, self.r.d
        b = d.board
        for it in self.created:
            b.Remove(it)
        self.created, self.by_uuid = [], {}
        nm = lambda v: int(round(v * 1e6))
        for code, routes in r.routes.items():
            for rt in routes:
                for fl, pts, w in rt.segs:
                    for p, q in zip(pts, pts[1:]):
                        a, e = pcbnew.VECTOR2I(nm(p[0]), nm(p[1])), pcbnew.VECTOR2I(nm(q[0]), nm(q[1]))
                        if a == e:
                            continue
                        t = pcbnew.PCB_TRACK(b)
                        t.SetStart(a)
                        t.SetEnd(e)
                        t.SetWidth(nm(w))
                        t.SetLayer(d.cu[fl])
                        t.SetNetCode(d.kicad[code])
                        b.Add(t)
                        self.created.append(t)
                        self.by_uuid[t.m_Uuid.AsString()] = rt
                for x, y in rt.vias:
                    n = d.nets[code]
                    v = pcbnew.PCB_VIA(b)
                    v.SetViaType(pcbnew.VIATYPE_THROUGH)
                    v.SetPosition(pcbnew.VECTOR2I(nm(x), nm(y)))
                    v.SetLayerPair(d.cu[0], d.cu[-1])
                    v.SetWidth(nm(n.via_d))
                    v.SetDrill(nm(n.via_drill))
                    v.SetNetCode(d.kicad[code])
                    b.Add(v)
                    self.created.append(v)
                    self.by_uuid[v.m_Uuid.AsString()] = rt
        pcbnew.SaveBoard(str(self.out), b)

    def drc(self):
        """KiCad's own check on the saved board. kicad-cli refills the zones and saves them into the file: the filler
        reached from Python does not know the board-edge and hole clearances (tools/build_p4_board.py found that)."""
        rep = self.out.with_suffix('.drc.json')
        try:
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import build_p4_board
                return build_p4_board.run_drc(self.out, str(rep), refill=True)
            except ImportError:
                subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm', '-o', str(rep),
                                '--refill-zones', '--save-board', str(self.out)], capture_output=True, text=True, timeout=900)
                return json.loads(rep.read_text())
        except Exception as e:
            self.r.log.append(f'DRC could not be run: {e}')
            return None

    def routing_related(self, v):
        return v['type'] == 'unconnected_items' or any(i.get('uuid') in self.by_uuid for i in v.get('items', []))

    def repair(self, rep):
        """Rip up and re-route what DRC complains about. Returns the number of things changed."""
        r, d = self.r, self.r.d
        pad_by_uuid = {p.obj.m_Uuid.AsString(): p for p in d.pads}
        redo, changed = {}, 0
        # KiCad lists what it finds in an order that need not be the same twice (its checks run on several threads, and
        # every new track has a new random identifier). Taken in that order, the repairs would differ from run to run:
        # they are taken by kind and place instead.
        item_key = lambda i: (i.get('pos', {}).get('x', 0.0), i.get('pos', {}).get('y', 0.0), i.get('description', ''))
        in_order = lambda vs: sorted(vs, key=lambda v: (v.get('type', ''), v.get('severity', ''),
                                                        [item_key(i) for i in sorted(v.get('items', []), key=item_key)]))
        for v in in_order(rep.get('violations', [])):
            if v['type'] in ('unconnected_items', 'silk_over_copper', 'silk_overlap', 'solder_mask_bridge'):
                continue
            for it in sorted(v.get('items', []), key=item_key):
                rt = self.by_uuid.get(it.get('uuid'))
                if rt is not None and v.get('severity') == 'error':
                    redo[id(rt)] = (rt, v['type'])
        nets_done = set()
        for rt, why in redo.values():
            n = d.nets[rt.net]
            if rt.net in nets_done:
                continue
            r.extra[n.code] += 0.025
            if rt.kind == 'stub':
                r.uncommit(rt)
                ok = all(r.stub_pad(n, p) for p in rt.pads)
                if not ok:
                    r.plane_fail += [(n, p) for p in rt.pads if (n, p) not in r.plane_fail]
            elif rt.kind in ('diff', 'rf'):
                self.repairs.append(f'{n.name}: {why} on a locked route, left as is')
                continue
            else:
                nets_done.add(rt.net)
                was = r.reset_net(n)
                whole = len(was[1]) == 1
                ok = r.route_net(n, r.level_of(n), r.kind_of(n)) or (n.code not in r.front_only and (
                    r.rip_and_route(n, 1, r.kind_of(n)) or r.cluster_fix(n, level=1) or r.route_net(n, 2, r.kind_of(n))))
                if whole and not ok:                 # better a complete net with the fault named than a broken one
                    r.restore_net(n, was)
                    self.repairs.append(f'{n.name}: {why}; a re-route with more room failed, so the route was kept as it was')
                    continue
            self.repairs.append(f'{n.name}: {why}, re-routed with 0.025 mm more room' + ('' if ok else ' (incomplete)'))
            changed += 1
        # Copper islands: a pour cut in pieces by tracks on its layer, or a pad the pour did not reach. KiCad names two
        # items, one on each side of the gap; a track between them joins the pieces.
        done = getattr(self, 'bridged', set())
        for u in in_order(rep.get('unconnected_items', [])):
            its = sorted(u.get('items', []), key=item_key)
            if len(its) != 2:
                continue
            sides, net = [], None
            for it in its:
                pad, rt = pad_by_uuid.get(it.get('uuid')), self.by_uuid.get(it.get('uuid'))
                if pad is not None and pad.net:
                    net = d.nets[pad.net]
                    g = Group([pad])
                    g.routes = [x for x in r.routes[pad.net] if pad in x.pads]
                    sides.append((g, pad.name))
                elif rt is not None:
                    net = d.nets[rt.net]
                    g = Group(rt.pads if rt.kind == 'stub' else [])        # a bridge's pads are not its own
                    g.routes = [rt]
                    sides.append((g, ('/'.join(p.name for p in g.pads) or 'a track') + ' at (%.2f, %.2f)' % tuple(r.bxy(it['pos']['x'], it['pos']['y']))))
            if net is None or net.kind != 'plane' or len(sides) != 2:
                continue
            for g, _ in sides:
                for p in g.pads:
                    if (net, p) in r.plane_fail and r.stub_pad(net, p, reach=6.0):
                        r.plane_fail.remove((net, p))
                        changed += 1
            key = tuple(sorted(name for _, name in sides))
            if sides[0][1] == sides[1][1]:
                continue
            for lv in (0, 1, 2):
                rt = r.connect(net, sides[0][0], sides[1][0], lv, kind='bridge', widths=[r.neck(net), max(d.min_track, min(net.width, 0.2))])
                if rt is not None:
                    done.add(key)
                    rt.pads = []
                    r.commit(rt)
                    self.repairs.append(f'{net.name}: {key[0]} and {key[1]} were not joined through the pour; bridged with a track')
                    changed += 1
                    break
        self.bridged = done
        return changed

    def report(self, rep, run_time):
        r, d = self.r, self.r.d
        nets, vias, back = {}, [], []
        for n in sorted(d.nets.values(), key=lambda n: n.name):
            if not n.code or not n.pads:
                continue
            lay = defaultdict(float)
            nv, narrow = 0, 0.0
            for rt in r.routes[n.code]:
                for fl, pts, w in rt.segs:
                    lay[d.lname[fl]] += poly_len(pts)
                    if w < n.width - 1e-9 and rt.kind not in ('diff',):
                        narrow += poly_len(pts)
                    if fl in d.avoid_fls and fl != 0:
                        for p, q in zip(pts, pts[1:]):
                            back.append(dict(net=n.name, a=r.bxy(*p), b=r.bxy(*q), length=round(math.hypot(q[0] - p[0], q[1] - p[1]), 3)))
                for x, y in rt.vias:
                    nv += 1
                    vias.append(dict(net=n.name, xy=r.bxy(x, y)))
            complete = (len(r.groups.get(n.code, [])) <= 1) if n.kind != 'plane' else not any(q is n for q, _ in getattr(r, 'plane_fail', []))
            nets[n.name] = dict(net_class=n.cls, kind=n.kind, pads=len(n.pads), complete=bool(complete),
                                length_mm=round(sum(lay.values()), 3), layers={k: round(v, 3) for k, v in lay.items()},
                                vias=nv, narrower_than_class=bool(narrow), narrow_mm=round(narrow, 2))
        unrouted = r.collect_unrouted()
        out = dict(board=str(d.path), output=str(self.out), tool='tools/route_p4_b.py', grid_mm=r.h,
                   search_core='C' if r.lib is not None else 'Python',
                   coordinates='mm from the top-left corner of the board outline, front view',
                   run_time_s=round(run_time, 1), layers=d.lname,
                   totals=dict(nets=len(nets), complete=sum(1 for v in nets.values() if v['complete']),
                               track_mm=round(sum(v['length_mm'] for v in nets.values()), 1), vias=len(vias),
                               back_tracks=len(back), back_mm=round(sum(b['length'] for b in back), 2), unrouted=len(unrouted)),
                   pairs=r.pairs, nets=nets, vias=vias, back_tracks=back, unrouted=unrouted, notes=d.notes + r.log,
                   repairs=self.repairs)
        if rep is not None:
            mine, given = [], defaultdict(int)
            bytype = defaultdict(int)
            for v in rep.get('violations', []):
                if self.routing_related(v):
                    bytype[(v['type'], v.get('severity', ''))] += 1
                    mine.append(dict(type=v['type'], severity=v.get('severity'), description=v.get('description'),
                                     items=[dict(what=i.get('description'), xy=r.bxy(i['pos']['x'], i['pos']['y'])) for i in v.get('items', [])]))
                else:
                    given[f"{v['type']} ({v.get('severity', '')})"] += 1
            unc = [dict(description=u.get('description'),
                        items=[dict(what=i.get('description'), xy=r.bxy(i['pos']['x'], i['pos']['y'])) for i in u.get('items', [])])
                   for u in rep.get('unconnected_items', [])]
            out['drc'] = dict(kicad=rep.get('kicad_version'),
                              routing_related_by_type={f'{k[0]} ({k[1]})': v for k, v in sorted(bytype.items())},
                              routing_related=mine, unconnected=unc, unconnected_count=len(unc),
                              not_from_routing_by_type=dict(sorted(given.items())),
                              errors_from_routing=sum(1 for v in mine if v['severity'] == 'error'))
        else:
            out['drc'] = None
        self.out.with_suffix('.report.json').write_text(json.dumps(out, indent=1))
        return out


def main():
    global QUIET
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', default=str(DEFAULT_BOARD))
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--grid', type=float, default=None, help='lattice pitch in mm (default 0.05; 0.1 without the C core)')
    ap.add_argument('--time-limit', type=float, default=1200.0, help='seconds allowed for routing before it stops and writes')
    ap.add_argument('--no-drc', action='store_true')
    ap.add_argument('--attempts', type=int, default=6, help='fresh starts allowed, each with the nets left over routed first')
    ap.add_argument('--short-span', type=float, default=SHORT_SPAN, help='nets up to this size (mm) are routed before the plane vias')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    QUIET = a.quiet
    src, out = Path(a.board).resolve(), Path(a.out).resolve()
    if not src.exists():
        raise SystemExit(f'{src} does not exist')
    if src == out:
        raise SystemExit('the output must not be the input board')
    # Work on a copy from the start, with the project beside it, so the input is never opened for writing.
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    for ext in ('.kicad_pro', '.kicad_dru'):
        if src.with_suffix(ext).exists():
            shutil.copyfile(src.with_suffix(ext), out.with_suffix(ext))
    lib = compile_core()
    h = a.grid or (0.05 if lib is not None else 0.1)
    if lib is None:
        log('no C compiler: using the Python search core on a coarser lattice (slow)')
    design = Design(out)
    design.path = src
    log(f'{src.name}: {len(design.pads)} pads, {sum(1 for n in design.nets.values() if n.pads)} nets, layers {" ".join(design.lname)}')
    router = Router(design, h, lib, a.time_limit)
    router.short_span = a.short_span
    router.attempts = a.attempts
    output = Output(router, out)
    try:
        router.run()
    except Exception as e:                                                # write what there is, whatever went wrong
        import traceback
        router.log.append(f'routing stopped early: {e!r}')
        traceback.print_exc()
        if not hasattr(router, 'pending'):
            router.pending = []
    rep = None
    output.write()
    if not a.no_drc:
        for attempt in range(4):
            rep = output.drc()
            if rep is None or attempt == 3 or time.time() > router.deadline + 300:
                break
            if not output.repair(rep):
                break
            log(f'DRC pass {attempt + 1}: repaired {len(output.repairs)} things so far; checking again')
            output.write()
    res = output.report(rep, time.time() - T0)
    t = res['totals']
    print(f"routed {t['complete']} of {t['nets']} nets, {t['track_mm']} mm of track, {t['vias']} vias, "
          f"{t['back_tracks']} back-layer tracks, {t['unrouted']} connections not routed, {res['run_time_s']} s")
    for u in res['unrouted']:
        print(f"  NOT ROUTED {u['net']}: {u['a']} {u['a_xy']} to {u['b']} {u['b_xy'] or ''} ({u['reason']})")
    for e in res['pairs']:
        if e['coupled'] is False:
            print(f"  PAIR NOT COUPLED {e['pair']}: {e['why']}")
    for b in res['back_tracks']:
        print(f"  BACK TRACK {b['net']}: {b['a']} to {b['b']}")
    if res['drc']:
        print(f"DRC: {res['drc']['errors_from_routing']} errors from routing, {res['drc']['unconnected_count']} unconnected; "
              f"by type {res['drc']['routing_related_by_type']}")
        for v in res['drc']['routing_related'][:40]:
            print(f"  {v['type']} ({v['severity']}): {v['description']} at {[i['xy'] for i in v['items']]}")
    print(f'wrote {out} and {out.with_suffix(".report.json")}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
