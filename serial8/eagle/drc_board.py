#!/usr/bin/env python3
"""
drc_board.py - exact design-rule and connectivity check of the routed serial8.brd.

Independent of route_board.py's grid: it measures real distances between the actual
wires, vias and pads.
  * copper clearance between different nets on each signal layer >= 0.2032 mm (8 mil)
  * hole-to-hole (pad and via drills) >= 0.25 mm
  * copper >= 0.5 mm from the board edge
  * every net is fully connected, using strict end-point rules: a wire joins a pad
    only at the pad centre, a via only at its centre, and another wire only at a
    shared end point (so Eagle's own ratsnest will agree)
  * no tracks on the pour layers (Top / Bottom)
"""
import math, sys, collections
import xml.etree.ElementTree as ET

CLR, HOLE, EDGE, EPS = 0.2032, 0.25, 0.5, 1e-3
b = ET.parse("serial8.brd").getroot().find(".//board")
pk = {p.get("name"): [(e.get("name"), float(e.get("x")), float(e.get("y")), float(e.get("diameter", 1.6)),
                       float(e.get("drill"))) for e in p if e.tag == "pad"] for p in b.find("libraries/library/packages")}
xs = [float(w.get(k)) for w in b.find("plain").iter("wire") for k in ("x1", "x2")]
ys = [float(w.get(k)) for w in b.find("plain").iter("wire") for k in ("y1", "y2")]
BW, BH = max(xs), max(ys)

def tf(e, x, y):
    a = math.radians(float((e.get("rot") or "R0")[1:])); c, s = round(math.cos(a)), round(math.sin(a))
    return float(e.get("x")) + c * x - s * y, float(e.get("y")) + s * x + c * y

padnet = {}
for s in b.find("signals"):
    for c in s.iter("contactref"):
        padnet[(c.get("element"), c.get("pad"))] = s.get("name")
pads = []          # (net, x, y, r, drill, key)
for e in b.find("elements"):
    for n, x, y, d, dr in pk[e.get("package")]:
        X, Y = tf(e, x, y)
        pads.append((padnet.get((e.get("name"), n)), X, Y, d / 2, dr, (e.get("name"), n)))
wires, vias = [], []
for s in b.find("signals"):
    for w in s.findall("wire"):
        wires.append((s.get("name"), int(w.get("layer")), float(w.get("x1")), float(w.get("y1")),
                      float(w.get("x2")), float(w.get("y2")), float(w.get("width")) / 2))
    for v in s.findall("via"):
        vias.append((s.get("name"), float(v.get("x")), float(v.get("y")), float(v.get("diameter")) / 2,
                     float(v.get("drill"))))
err = []

def seg_pt(ax, ay, bx, by, px, py):
    dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(ax + t * dx - px, ay + t * dy - py)
def seg_seg(a, b_):
    (ax, ay, bx, by), (cx, cy, dx, dy) = a, b_
    def ccw(p, q, r): return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    A, B, C, D = (ax, ay), (bx, by), (cx, cy), (dx, dy)
    d1, d2, d3, d4 = ccw(C, D, A), ccw(C, D, B), ccw(A, B, C), ccw(A, B, D)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4: return 0.0
    return min(seg_pt(cx, cy, dx, dy, ax, ay), seg_pt(cx, cy, dx, dy, bx, by),
               seg_pt(ax, ay, bx, by, cx, cy), seg_pt(ax, ay, bx, by, dx, dy))

# ---- layers ------------------------------------------------------------------
for w in wires:
    if w[1] in (1, 16): err.append("track on pour layer %d (%s)" % (w[1], w[0]))
    if w[0] in ("+5V", "GND"): err.append("power track %s" % w[0])
# shapes per signal layer: ('c', net, x, y, r) or ('s', net, x1, y1, x2, y2, r)
shapes = {2: [], 15: []}
for net, x, y, r, dr, k in pads:
    for l in shapes: shapes[l].append(("c", net, x, y, r, k))
for net, x, y, r, dr in vias:
    for l in shapes: shapes[l].append(("c", net, x, y, r, "via"))
for net, l, x1, y1, x2, y2, r in wires:
    if l in shapes: shapes[l].append(("s", net, x1, y1, x2, y2, r))

def bbox(sh):
    if sh[0] == "c": return sh[2] - sh[4], sh[3] - sh[4], sh[2] + sh[4], sh[3] + sh[4]
    return min(sh[2], sh[4]) - sh[6], min(sh[3], sh[5]) - sh[6], max(sh[2], sh[4]) + sh[6], max(sh[3], sh[5]) + sh[6]
def gap(a, c):
    if a[0] == "c" and c[0] == "c": return math.hypot(a[2] - c[2], a[3] - c[3]) - a[4] - c[4]
    if a[0] == "s" and c[0] == "s": return seg_seg(a[2:6], c[2:6]) - a[6] - c[6]
    s_, c_ = (a, c) if a[0] == "s" else (c, a)
    return seg_pt(*s_[2:6], c_[2], c_[3]) - s_[6] - c_[4]

CELL = 3.0
worst = 1e9
for l, sl in shapes.items():
    grid = collections.defaultdict(list)
    for i, sh in enumerate(sl):
        x0, y0, x1, y1 = bbox(sh)
        for gx in range(int(x0 // CELL), int(x1 // CELL) + 1):
            for gy in range(int(y0 // CELL), int(y1 // CELL) + 1):
                grid[(gx, gy)].append(i)
        if x0 < EDGE - EPS or y0 < EDGE - EPS or x1 > BW - EDGE + EPS or y1 > BH - EDGE + EPS:
            err.append("layer %d: %s copper within %.1f mm of the edge" % (l, sh[1], EDGE))
    seen = set()
    for cellk, idx in grid.items():
        for a in range(len(idx)):
            for c in range(a + 1, len(idx)):
                i, j = idx[a], idx[c]
                if (i, j) in seen: continue
                seen.add((i, j))
                A, B = sl[i], sl[j]
                if A[1] == B[1] and A[1] is not None: continue
                g = gap(A, B)
                worst = min(worst, g)
                if g < CLR - EPS:
                    err.append("layer %d: %s / %s clearance %.3f mm" % (l, A[1], B[1], g))
# holes
holes = [(x, y, dr / 2) for _, x, y, _, dr, _ in pads] + [(x, y, dr / 2) for _, x, y, _, dr in vias]
for i in range(len(holes)):
    for j in range(i + 1, len(holes)):
        a, c = holes[i], holes[j]
        if abs(a[0] - c[0]) < 3 and abs(a[1] - c[1]) < 3:
            if math.hypot(a[0] - c[0], a[1] - c[1]) - a[2] - c[2] < HOLE - EPS:
                err.append("holes too close at (%.2f, %.2f)" % (a[0], a[1]))

# ---- connectivity (strict end points) ---------------------------------------------
parent = {}
def find(a):
    while parent.setdefault(a, a) != a:
        parent[a] = parent[parent[a]]; a = parent[a]
    return a
def union(a, c): parent[find(a)] = find(c)
def P(l, x, y): return (l, round(x, 3), round(y, 3))
for net, l, x1, y1, x2, y2, r in wires: union(P(l, x1, y1), P(l, x2, y2))
for net, x, y, r, dr in vias: union(P(2, x, y), P(15, x, y))
for net, x, y, r, dr, k in pads:
    union(("pad", k), P(2, x, y)); union(("pad", k), P(15, x, y))
bynet = collections.defaultdict(list)
for net, x, y, r, dr, k in pads:
    if net: bynet[net].append(k)
unrouted = 0
for net, ks in bynet.items():
    if net in ("+5V", "GND") or len(ks) < 2: continue
    if len({find(("pad", k)) for k in ks}) > 1:
        unrouted += 1; err.append("net %s not fully connected" % net)
# dangling ends: every wire end must meet a pad centre, via or another wire end
ends = collections.Counter()
for net, l, x1, y1, x2, y2, r in wires: ends[P(l, x1, y1)] += 1; ends[P(l, x2, y2)] += 1
anchors = {P(l, x, y) for _, x, y, _, _, _ in pads for l in (2, 15)} | {P(l, x, y) for _, x, y, _, _ in vias for l in (2, 15)}
dang = [e for e, n in ends.items() if n == 1 and e not in anchors]
if dang: err.append("%d dangling wire ends, e.g. %s" % (len(dang), dang[:3]))

print("tracks %d, vias %d, signal nets %d, smallest clearance %.3f mm, unrouted %d"
      % (len(wires), len(vias), sum(1 for n, k in bynet.items() if n not in ("+5V", "GND") and len(k) > 1), worst, unrouted))
print("\n".join(err[:40]) + ("\n... %d more" % (len(err) - 40) if len(err) > 40 else "") if err else "DRC PASSED")
sys.exit(1 if err else 0)
