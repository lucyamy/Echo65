#!/usr/bin/env python3
"""Independent checks on serial8.brd against serial8.sch."""
import xml.etree.ElementTree as ET, math, sys, collections, re
err = []
sch = ET.parse("serial8.sch").getroot(); brd = ET.parse("serial8.brd").getroot()
# schematic: part -> (package, value); net -> set of (part, pad)
lib = sch.find(".//library")
devs = {}
for d in lib.find("devicesets"):
    dev = d.find(".//device")
    devs[d.get("name")] = (dev.get("package"), {c.get("pin"): c.get("pad") for c in dev.find("connects")})
sparts = {p.get("name"): (devs[p.get("deviceset")][0], p.get("value"), p.get("deviceset")) for p in sch.find(".//parts")}
snets = collections.defaultdict(set)
for net in sch.iter("net"):
    for pr in net.iter("pinref"):
        snets[net.get("name")].add((pr.get("part"), devs[sparts[pr.get("part")][2]][1][pr.get("pin")]))
# board
bl = brd.find(".//libraries/library/packages")
pk = {p.get("name"): [(e.get("name"), float(e.get("x")), float(e.get("y")), float(e.get("diameter", 1.6)))
                      for e in p if e.tag == "pad"] for p in bl}
el = {e.get("name"): e for e in brd.find(".//elements")}
if set(el) != set(sparts): err.append("element/part mismatch %s" % (set(el) ^ set(sparts)))
for n, e in el.items():
    if (e.get("package"), e.get("value")) != sparts[n][:2]: err.append("%s package/value differs" % n)
bnets = {s.get("name"): {(c.get("element"), c.get("pad")) for c in s.iter("contactref")} for s in brd.find(".//signals")}
if bnets != dict(snets): err.append("board signals differ from schematic nets")
xs = [float(w.get(k)) for w in brd.find(".//plain").iter("wire") for k in ("x1", "x2")]
ys = [float(w.get(k)) for w in brd.find(".//plain").iter("wire") for k in ("y1", "y2")]
W, H = max(xs), max(ys)
def tf(e, x, y):
    a = math.radians(float((e.get("rot") or "R0")[1:])); c, s = round(math.cos(a)), round(math.sin(a))
    return float(e.get("x")) + c * x - s * y, float(e.get("y")) + s * x + c * y
pads = []
for n, e in el.items():
    for pd, x, y, dia in pk[e.get("package")]:
        X, Y = tf(e, x, y); pads.append((n, pd, X, Y, dia))
        if X - dia / 2 < 0.5 or Y - dia / 2 < 0.5 or X + dia / 2 > W - 0.5 or Y + dia / 2 > H - 0.5:
            err.append("%s.%s too close to board edge" % (n, pd))
for i in range(len(pads)):
    for j in range(i + 1, len(pads)):
        a, b = pads[i], pads[j]
        gap = math.hypot(a[2] - b[2], a[3] - b[3]) - (a[4] + b[4]) / 2
        if gap < 0.4: err.append("pads %s.%s / %s.%s gap %.2f mm" % (a[0], a[1], b[0], b[1], gap))
# body sizes (half-widths, mm, before rotation) for overlap checks
BODY = {"PLCC44-TH": (11.6, 11.6), "PLCC84-TH": (18.5, 18.5), "DIP16": (5.1, 10.2), "DIP20": (5.1, 12.7),
        "OSC-DIP14": (6.6, 10.4), "HDR2X3": (3.81, 2.54), "HDR2X5": (6.35, 2.54), "HDR2X40-RA": (50.8, 4.7),
        "R-AXIAL-0.4": (5.9, 1.0), "C-0.2": (3.4, 1.3), "CPOL-RAD-0.1": (2.6, 2.6)}
OFFS = {"HDR2X40-RA": -2.1}
box = {}
for n, e in el.items():
    hx, hy = BODY[e.get("package")]
    if e.get("rot") in ("R90", "R270"): hx, hy = hy, hx
    off = OFFS.get(e.get("package"), 0) * (-1 if e.get("rot") == "R180" else 1)
    cx, cy = float(e.get("x")), float(e.get("y")) + off
    box[n] = (cx - hx, cy - hy, cx + hx, cy + hy)
    if box[n][0] < 0 or box[n][1] < 0 or box[n][2] > W or box[n][3] > H: err.append("%s body off the board" % n)
# decoupling caps: the generator's INSIDE table is the intent; read it from the generator
import importlib.util
spec = importlib.util.spec_from_file_location("g", "gen_eagle.py"); g = importlib.util.module_from_spec(spec)
sys.argv = ["x"]; spec.loader.exec_module(g)
inside = g.INSIDE
names = sorted(box)
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        a, b = names[i], names[j]
        if inside.get(a) == b or inside.get(b) == a: continue
        if inside.get(a) and inside.get(a) == inside.get(b) and g.CPLD == inside.get(a): pass
        A, B = box[a], box[b]
        if A[0] < B[2] and B[0] < A[2] and A[1] < B[3] and B[1] < A[3]:
            err.append("bodies overlap: %s / %s" % (a, b))
for c, who in inside.items():
    o = [p for p in pads if p[0] == who]; cp = [p for p in pads if p[0] == c]
    x0, x1 = min(p[2] for p in o), max(p[2] for p in o); y0, y1 = min(p[3] for p in o), max(p[3] for p in o)
    if not all(x0 < p[2] < x1 and y0 < p[3] < y1 for p in cp): err.append("%s not inside %s" % (c, who))
# 4-layer stack and pours
dr = brd.find(".//designrules")
ls = dr.find("param[@name='layerSetup']").get("value") if dr is not None else None
if ls != "(1*(2*15)*16)": err.append("layer setup is %s" % ls)
pl = {(sg.get("name"), pg.get("layer")) for sg in brd.find(".//signals") for pg in sg.iter("polygon")}
if pl != {("+5V", "1"), ("GND", "16")}: err.append("pours wrong: %s" % pl)
# J1 on the top edge, port headers on the bottom edge, no JTAG parts
j1 = el["J1"]
if float(j1.get("y")) < H - 10 or j1.get("rot") != "R180": err.append("J1 not on the top edge")
if any(n in el for n in ("J2", "R4", "R5", "R6")): err.append("JTAG parts still present")
print("board %.2f x %.2f mm, %d elements, %d pads, %d signals, %d caps inside sockets"
      % (W, H, len(el), len(pads), len(bnets), len(inside)))
print("\n".join(err) if err else "ALL BOARD CHECKS PASSED")
sys.exit(1 if err else 0)
