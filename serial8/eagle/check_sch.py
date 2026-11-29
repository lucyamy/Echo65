#!/usr/bin/env python3
"""Independent checks on serial8.sch (re-reads the XML, not the generator's tables)."""
import xml.etree.ElementTree as ET, math, re, sys, collections
t = ET.parse("serial8.sch"); r = t.getroot()
err = []
lib = r.find(".//library")
pk = {p.get("name"): p for p in lib.find("packages")}
sy = {s.get("name"): s for s in lib.find("symbols")}
ds = {d.get("name"): d for d in lib.find("devicesets")}
symp = {n: {p.get("name"): (float(p.get("x")), float(p.get("y"))) for p in s.findall("pin")} for n, s in sy.items()}
pads = {n: {(e.get("name")): (float(e.get("x")), float(e.get("y")), e.tag) for e in p if e.tag in ("pad", "smd")}
        for n, p in pk.items()}
# 1. devices: every symbol pin connected once, to an existing pad
devmap = {}
for n, d in ds.items():
    sym = d.find(".//gate").get("symbol"); dev = d.find(".//device")
    pkg = dev.get("package"); m = {}
    for c in dev.find("connects"):
        if c.get("pad") not in pads[pkg]: err.append("%s: pad %s missing" % (n, c.get("pad")))
        if c.get("pin") in m: err.append("%s: pin %s twice" % (n, c.get("pin")))
        m[c.get("pin")] = c.get("pad")
    if set(m) != set(symp[sym]): err.append("%s: unconnected symbol pins" % n)
    if len(set(m.values())) != len(m): err.append("%s: pad used twice" % n)
    devmap[n] = (sym, pkg, m)
# 2. pad clearance in every package (through-hole: centres >= 2.2 mm apart)
for n, pp in pads.items():
    v = list(pp.values())
    for i in range(len(v)):
        for j in range(i + 1, len(v)):
            dmin = 2.2 if v[i][2] == "pad" else 1.0
            d = math.hypot(v[i][0] - v[j][0], v[i][1] - v[j][1])
            if d < dmin: err.append("%s: pads %.2f mm apart" % (n, d))
# 3. every net segment's wire starts exactly on its pin
partds = {p.get("name"): p.get("deviceset") for p in r.find(".//parts")}
pad_net = collections.defaultdict(dict); nseg = 0
for sh in r.iter("sheet"):
    inst = {i.get("part"): (float(i.get("x")), float(i.get("y"))) for i in sh.find("instances")}
    for net in sh.find("nets"):
        for seg in net:
            nseg += 1
            pr = seg.find("pinref"); w = seg.find("wire")
            part, pin = pr.get("part"), pr.get("pin")
            sym, pkg, m = devmap[partds[part]]
            px, py = symp[sym][pin]; ix, iy = inst[part]
            if abs(ix + px - float(w.get("x1"))) > 1e-3 or abs(iy + py - float(w.get("y1"))) > 1e-3:
                err.append("wire not on pin %s.%s" % (part, pin))
            if m[pin] in pad_net[part]: err.append("%s pad %s connected twice" % (part, m[pin]))
            pad_net[part][m[pin]] = net.get("name")
# 4. net sizes
nets = collections.defaultdict(list)
for part, d in pad_net.items():
    for pd, n in d.items(): nets[n].append("%s.%s" % (part, pd))
single = [n for n, v in nets.items() if len(v) < 2]
if single: err.append("single-connection nets: %s" % single)
# 5. UART pads vs DESIGN.md wiring table (datasheet SLLS191C)
NP = sum(1 for d in partds.values() if d == "TL16C750")
for n in range(NP):
    u = "U%d" % (n + 1); g = pad_net[u]
    exp = {**{str(2 + i): "LD%d" % i for i in range(8)}, "10": "BAUD%d" % n, "17": "BAUD%d" % n,
           "11": "SIN%d" % n, "13": "SOUT%d" % n, "14": "+5V", "15": "+5V", "16": "CS%d_N" % n,
           "18": "CLK", "20": "WR_N", "21": "GND", "22": "GND", "24": "RD_N",
           "25": "GND", "28": "GND", "29": "LA2", "30": "LA1", "31": "LA0", "33": "INT%d" % n,
           "35": "OUT2_%d_N" % n, "36": "RTS%d_N" % n, "39": "MR",
           "40": "CTS%d_N" % n, "41": "GND", "42": "GND", "43": "+5V", "44": "+5V"}
    if g != exp: err.append("%s wiring differs: %s" % (u, set(g.items()) ^ set(exp.items())))
# 5b. transceiver + header per port: TXD, RXD, RTS, CTS end to end
for n in range(NP):
    u, j, x = "U%d" % (n + 1), "J%d" % (3 + n), "U%d" % (8 + n)
    chain = [((u, "13"), (x, "11")), ((x, "14"), (j, "3")),      # TXD: SOUT -> T1IN, T1OUT -> hdr 3
             ((u, "36"), (x, "10")), ((x, "7"), (j, "2")),       # RTS: /RTS -> T2IN, T2OUT -> hdr 2
             ((j, "1"), (x, "13")), ((x, "12"), (u, "11")),      # RXD: hdr 1 -> R1IN, R1OUT -> SIN
             ((j, "4"), (x, "8")), ((x, "9"), (u, "40"))]        # CTS: hdr 4 -> R2IN, R2OUT -> /CTS
    for (p1, d1), (p2, d2) in chain:
        if pad_net[p1].get(d1) is None or pad_net[p1].get(d1) != pad_net[p2].get(d2):
            err.append("port %d: %s.%s not joined to %s.%s" % (n, p1, d1, p2, d2))
    if set(pad_net[j]) != {"1", "2", "3", "4", "5", "6"} or pad_net[j]["5"] != "GND" or pad_net[j]["6"] != "GND" or partds[j] != "HDR2X3":
        err.append("%s header pins wrong" % j)
# 6. CPLD pins vs Quartus tcl vs Verilog ports
tcl = dict(re.findall(r"PIN_(\d+) -to (\S+)", open("s8glue65_pins.tcl").read()))
ports = set()
for m in re.finditer(r"(input|output|inout)\s+(?:wire|reg)?\s*(\[(\d+):0\])?\s*([\w,\s]+?)(?=,\s*(?://.*)?\n\s*(?:input|output|inout|\))|\s*//|\n\s*\))",
                     re.sub(r"\[NPORTS-1:0\]", "[%d:0]" % (int(re.search(r"parameter\s+NPORTS\s*=\s*(\d+)", open("../s8glue65.v").read()).group(1)) - 1),
                            open("../s8glue65.v").read())):
    for nm in m.group(4).split(","):
        nm = nm.strip()
        if not nm: continue
        if m.group(3): ports |= {"%s[%d]" % (nm, i) for i in range(int(m.group(3)) + 1)}
        else: ports.add(nm)
for jp in ("14", "23", "62", "71"):
    if jp in pad_net["U5"]: err.append("JTAG pin %s is connected" % jp)
if "MAX7000_ENABLE_JTAG_BST_SUPPORT OFF" not in open("s8glue65_pins.tcl").read(): err.append("JTAG not disabled in tcl")
if set(tcl.values()) != ports: err.append("tcl/Verilog port mismatch: %s" % (set(tcl.values()) ^ ports))
for p, sig in tcl.items():
    if p not in pad_net["U5"]: err.append("CPLD pin %s (%s) not wired" % (p, sig))
print("segments checked: %d, nets: %d, parts: %d" % (nseg, len(nets), len(partds)))
print("\n".join(err) if err else "ALL CHECKS PASSED")
sys.exit(1 if err else 0)
