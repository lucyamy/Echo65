#!/usr/bin/env python3
"""
route_board.py - autoroute serial8.brd on the two inner layers (Route2, Route15).

    python3 gen_eagle.py && python3 route_board.py && python3 drc_board.py

Top (+5V) and Bottom (GND) are pours, and every part is through-hole, so power pins
need no tracks. All other signals are routed on layers 2 and 15 with vias between
them, using a grid maze router with negotiated-congestion rip-up and reroute.
The result is written back into serial8.brd as Eagle wires and vias.

Rules (mm): track 0.2032 (8 mil), clearance 0.2032, via drill 0.4 / diameter 0.8.
drc_board.py checks the result with exact geometry, independently of this grid.
"""
import heapq, math, re, sys, time
import xml.etree.ElementTree as ET

BRD = "serial8.brd"
GRID = 0.25
W_TRK, CLR = 0.2032, 0.2032
VIA_DRILL, VIA_DIA = 0.4, 0.8
EDGE = 0.5                          # copper keep-back from the board edge
POWER = {"+5V", "GND"}              # carried by the pours
LAYERS = (2, 15)
VIA_COST = 12.0
SQ2 = math.sqrt(2)

tree = ET.parse(BRD)
root = tree.getroot()
board = root.find(".//board")
pk = {p.get("name"): [(e.get("name"), float(e.get("x")), float(e.get("y")), float(e.get("diameter", 1.6)))
                      for e in p if e.tag == "pad"] for p in board.find("libraries/library/packages")}
xs = [float(w.get(k)) for w in board.find("plain").iter("wire") for k in ("x1", "x2")]
ys = [float(w.get(k)) for w in board.find("plain").iter("wire") for k in ("y1", "y2")]
BW, BH = max(xs), max(ys)
NX, NY = int(BW / GRID) + 1, int(BH / GRID) + 1
N = NX * NY

def tf(e, x, y):
    a = math.radians(float((e.get("rot") or "R0")[1:])); c, s = round(math.cos(a)), round(math.sin(a))
    return float(e.get("x")) + c * x - s * y, float(e.get("y")) + s * x + c * y

pad_at = {}
for e in board.find("elements"):
    for name, x, y, d in pk[e.get("package")]:
        pad_at[(e.get("name"), name)] = (*tf(e, x, y), d / 2)

nets = []                           # (name, [pad keys])
for s in board.find("signals"):
    for w in list(s):
        if w.tag in ("wire", "via"):
            s.remove(w)             # start from an unrouted board
    nm = s.get("name")
    pads = [(c.get("element"), c.get("pad")) for c in s.iter("contactref")]
    nets.append((nm, pads))
NETID = {nm: i for i, (nm, _) in enumerate(nets)}

def cell(ix, iy): return iy * NX + ix
def cxy(c): return (c % NX) * GRID, (c // NX) * GRID

# ---- hard keep-outs from pads (pads are on every layer) ------------------------
FREE, MULTI = -2, -1
trk_keep = [FREE] * N        # cell owner for track centres
via_keep = [FREE] * N        # cell owner for via centres
pad_cells = {}               # net -> set of cells inside its pads (targets)
def stamp(arr, x, y, r, net):
    i0, i1 = max(0, int((x - r) / GRID)), min(NX - 1, int((x + r) / GRID) + 1)
    j0, j1 = max(0, int((y - r) / GRID)), min(NY - 1, int((y + r) / GRID) + 1)
    out = []
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            if (i * GRID - x) ** 2 + (j * GRID - y) ** 2 < r * r:
                c = cell(i, j)
                if arr is not None:
                    arr[c] = net if arr[c] in (FREE, net) else MULTI
                out.append(c)
    return out
for (el, pd), (x, y, r) in pad_at.items():
    owner = None
    for nm, pads in nets:
        if (el, pd) in pads:
            owner = NETID[nm]
    o = owner if owner is not None else MULTI          # unconnected pad: blocks everyone
    stamp(trk_keep, x, y, r + CLR + W_TRK / 2 + 0.03, o)   # +0.03: diagonal steps cut corners
    stamp(via_keep, x, y, r + CLR + VIA_DIA / 2, MULTI)     # no vias near any pad (drill spacing)
    if owner is not None:
        # target cells: track centre inside the pad, far enough in that the stub stays in copper
        pad_cells.setdefault(owner, set()).update(stamp(None, x, y, r - 0.05, owner))
# board edge
for j in range(NY):
    for i in range(NX):
        x, y = i * GRID, j * GRID
        dt = min(x, y, BW - x, BH - y)
        if dt < EDGE + W_TRK / 2: trk_keep[cell(i, j)] = MULTI
        if dt < EDGE + VIA_DIA / 2: via_keep[cell(i, j)] = MULTI

# ---- congestion bookkeeping ------------------------------------------------------
# U[l][c] counts other nets' copper cells in the 3x3 around c (clearance at 0.25 mm grid)
U = {l: [0] * N for l in LAYERS}
HIST = {l: [0.0] * N for l in LAYERS}
OWN = {l: [None] * N for l in LAYERS}   # set of nets with copper on this cell
VIA_FOOT = [(di, dj) for di in range(-2, 3) for dj in range(-2, 3) if di * di + dj * dj <= 4]
NB3 = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1)]

route = {}           # net id -> dict(cells={l: set}, vias=set, paths=[list of (l, c)])

def copper_cells(r):
    out = {l: set(r["cells"][l]) for l in LAYERS}
    for v in r["vias"]:
        vi, vj = v % NX, v // NX
        for di, dj in VIA_FOOT:
            i, j = vi + di, vj + dj
            if 0 <= i < NX and 0 <= j < NY:
                for l in LAYERS: out[l].add(cell(i, j))
    return out

def apply(nid, sign):
    for l, cs in copper_cells(route[nid]).items():
        u, own = U[l], OWN[l]
        for c in cs:
            i, j = c % NX, c // NX
            for di, dj in NB3:
                ii, jj = i + di, j + dj
                if 0 <= ii < NX and 0 <= jj < NY:
                    u[cell(ii, jj)] += sign
            if sign > 0:
                (own.__setitem__(c, set()) if own[c] is None else None); own[c].add(nid)
            else:
                own[c].discard(nid)

# ---- A* from a source pad to the net's existing tree ---------------------------------
MOVES = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, SQ2), (1, -1, SQ2), (-1, 1, SQ2), (-1, -1, SQ2)]

def search(nid, src, targets, pres, box):
    """src: set of (l, c); targets: set of (l, c). Returns path list of (l, c)."""
    tx = [cxy(c)[0] for _, c in targets]; ty = [cxy(c)[1] for _, c in targets]
    bx0, bx1, by0, by1 = min(tx), max(tx), min(ty), max(ty)
    def h(c):
        x, y = cxy(c)
        dx = max(bx0 - x, 0, x - bx1) / GRID; dy = max(by0 - y, 0, y - by1) / GRID
        return max(dx, dy) + (SQ2 - 1) * min(dx, dy)
    i0, i1, j0, j1 = box
    best = {}; prev = {}; heap = []
    for s in src:
        best[s] = 0.0; heapq.heappush(heap, (h(s[1]), 0.0, s))
    while heap:
        f, g, s = heapq.heappop(heap)
        if g > best.get(s, 1e18): continue
        if s in targets:
            path = [s]
            while path[-1] in prev: path.append(prev[path[-1]])
            path = path[::-1]
            dirty = sum(U[l][c] for l, c in path)
            return path, dirty
        l, c = s; i, j = c % NX, c // NX
        u, hist = U[l], HIST[l]
        for di, dj, step in MOVES:
            ii, jj = i + di, j + dj
            if not (i0 <= ii <= i1 and j0 <= jj <= j1): continue
            n = cell(ii, jj)
            k = trk_keep[n]
            if k != FREE and k != nid: continue
            if di and dj:   # diagonal: both side cells must be passable too (no corner cutting through pads)
                if trk_keep[cell(ii, j)] not in (FREE, nid) or trk_keep[cell(i, jj)] not in (FREE, nid): continue
            ng = g + step * (1 + hist[n] + pres * u[n])
            t = (l, n)
            if ng < best.get(t, 1e18):
                best[t] = ng; prev[t] = s; heapq.heappush(heap, (ng + h(n), ng, t))
        # via to the other layer
        if via_keep[c] in (FREE, nid):
            ol = LAYERS[1] if l == LAYERS[0] else LAYERS[0]
            vc = 0.0
            for di, dj in VIA_FOOT:
                ii, jj = i + di, j + dj
                if 0 <= ii < NX and 0 <= jj < NY:
                    nn = cell(ii, jj); vc += U[LAYERS[0]][nn] + U[LAYERS[1]][nn]
            ng = g + VIA_COST + pres * vc + HIST[ol][c]
            t = (ol, c)
            if ng < best.get(t, 1e18):
                best[t] = ng; prev[t] = s; heapq.heappush(heap, (ng + h(c), ng, t))
    return None, 0

def route_net(nid, pres):
    nm, pads = nets[nid]
    pts = [pad_at[p] for p in pads]
    pc = {p: set(stamp(None, *pad_at[p][:2], pad_at[p][2] - 0.05, nid)) for p in pads}
    r = {"cells": {l: set() for l in LAYERS}, "vias": set(), "paths": []}
    # Prim-style: start with the first pad, add the nearest remaining pad each time
    done = [pads[0]]; todo = pads[1:]
    while todo:
        tset = set()
        for p in done:
            for c in pc[p]:
                for l in LAYERS: tset.add((l, c))
        for l in LAYERS:
            for c in r["cells"][l]: tset.add((l, c))
        # nearest pad to the tree
        def dist(p):
            x, y, _ = pad_at[p]
            return min(math.hypot(x - pad_at[q][0], y - pad_at[q][1]) for q in done)
        todo.sort(key=dist); p = todo.pop(0)
        src = {(l, c) for c in pc[p] for l in LAYERS}
        xs_ = [pad_at[q][0] for q in done + [p]]; ys_ = [pad_at[q][1] for q in done + [p]]
        path = None
        for m in (8.0, 25.0, 1e9):
            box = (max(0, int((min(xs_) - m) / GRID)), min(NX - 1, int((max(xs_) + m) / GRID)),
                   max(0, int((min(ys_) - m) / GRID)), min(NY - 1, int((max(ys_) + m) / GRID)))
            path, dirty = search(nid, src, tset, pres, box)
            if path and not dirty: break         # clean path: accept; otherwise look wider
        if not path:
            return None
        for a, b in zip(path, path[1:]):
            if a[1] == b[1] and a[0] != b[0]:
                r["vias"].add(a[1])
        for l, c in path:
            r["cells"][l].add(c)
        r["paths"].append(path)
        done.append(p)
    return r

def conflicts(cells=None):
    bad = set()
    for nid, r in route.items():
        for l, cs in copper_cells(r).items():
            for c in cs:
                i, j = c % NX, c // NX
                for di, dj in NB3:
                    ii, jj = i + di, j + dj
                    if 0 <= ii < NX and 0 <= jj < NY:
                        o = OWN[l][cell(ii, jj)]
                        if o and (len(o) > 1 or nid not in o):
                            bad.add(nid); bad.update(o - {nid})
                            if cells is not None: cells.add((l, c))
    return bad

def main():
    t0 = time.time()
    order = sorted((i for i, (nm, p) in enumerate(nets) if nm not in POWER and len(p) > 1),
                   key=lambda i: (lambda xs, ys: (max(xs) - min(xs)) + (max(ys) - min(ys)))(
                       [pad_at[p][0] for p in nets[i][1]], [pad_at[p][1] for p in nets[i][1]]))
    pres = 0.5
    todo = list(order)
    for it in range(60):
        for nid in todo:
            if nid in route:
                apply(nid, -1); del route[nid]
            r = route_net(nid, pres)
            if r is None:
                print("  could not route", nets[nid][0]); continue
            route[nid] = r; apply(nid, +1)
        hot = set()
        bad = conflicts(hot)
        print("pass %2d: %3d nets routed, %3d in conflict, %.0fs" % (it + 1, len(route), len(bad), time.time() - t0))
        sys.stdout.flush()
        if not bad and len(route) == len(order):
            break
        for l, c in hot:                 # history cost on and around every contested cell
            i, j = c % NX, c // NX
            for di in range(-2, 3):
                for dj in range(-2, 3):
                    if 0 <= i + di < NX and 0 <= j + dj < NY:
                        HIST[l][cell(i + di, j + dj)] += 1.0
        pres *= 1.6
        todo = [n for n in order if n in bad or n not in route]
    write(order)
    return 0 if not conflicts() and len(route) == len(order) else 1

def write(order):
    sig = {s.get("name"): s for s in board.find("signals")}
    nwire = nvia = 0
    for nid, r in route.items():
        nm, pads = nets[nid]
        s = sig[nm]
        # breakpoints: path ends, vias, and anywhere another path of this net joins
        joints = {(l, c) for p in r["paths"] for l, c in (p[0], p[-1])}
        joints |= {(l, v) for v in r["vias"] for l in LAYERS}
        segs = []
        for path in r["paths"]:
            run = [path[0]]
            def flush(run):
                if len(run) > 1:
                    pts = [run[0]]
                    for k in range(1, len(run) - 1):
                        a, b, c = run[k - 1][1], run[k][1], run[k + 1][1]
                        d1 = (b % NX - a % NX, b // NX - a // NX); d2 = (c % NX - b % NX, c // NX - b // NX)
                        if d1 != d2 or run[k] in joints: pts.append(run[k])
                    pts.append(run[-1])
                    for a, b in zip(pts, pts[1:]):
                        segs.append((a[0], cxy(a[1]), cxy(b[1])))
            for a, b in zip(path, path[1:]):
                if a[0] != b[0]:
                    flush(run); run = [b]
                else:
                    run.append(b)
            flush(run)
        # stubs from the pad centre to where each path touches the pad
        for path in r["paths"]:
            for end in (path[0], path[-1]):
                l, c = end; x, y = cxy(c)
                for p in pads:
                    px, py, pr = pad_at[p]
                    if math.hypot(x - px, y - py) < pr and (abs(x - px) > 1e-6 or abs(y - py) > 1e-6):
                        segs.append((l, (px, py), (x, y)))
                        break
        for l, (x1, y1), (x2, y2) in segs:
            ET.SubElement(s, "wire", {"x1": "%.4f" % x1, "y1": "%.4f" % y1, "x2": "%.4f" % x2, "y2": "%.4f" % y2,
                                      "width": "%.4f" % W_TRK, "layer": str(l)}); nwire += 1
        for v in sorted(r["vias"]):
            x, y = cxy(v)
            ET.SubElement(s, "via", {"x": "%.4f" % x, "y": "%.4f" % y, "extent": "1-16",
                                     "drill": "%.4f" % VIA_DRILL, "diameter": "%.4f" % VIA_DIA}); nvia += 1
    tree.write(BRD, encoding="utf-8", xml_declaration=True)
    txt = open(BRD).read().replace("<?xml version='1.0' encoding='utf-8'?>",
                                   '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE eagle SYSTEM "eagle.dtd">', 1)
    open(BRD, "w").write(txt)
    print("wrote %d wires, %d vias to %s" % (nwire, nvia, BRD))

if __name__ == "__main__":
    sys.exit(main())
