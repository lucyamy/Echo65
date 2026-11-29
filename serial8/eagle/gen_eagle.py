#!/usr/bin/env python3
"""
gen_eagle.py - generate the Eagle 7.7 schematic and board for the echo65 4-port serial card.

    python3 gen_eagle.py  -> serial8.sch, serial8.brd, s8glue65_pins.tcl, netlist.txt, bom.csv

Everything is in tables below, so the bus connector pinout, CPLD pin choice and
footprints can be changed here and the files regenerated.

Every part's symbol and footprint is embedded in the .sch (library "echo65"), so
it opens without any other library. Nets are joined by name labels.
"""
import os, sys
from xml.sax.saxutils import escape

G = 2.54                      # 0.1 inch in mm

def f(v):
    s = "%.4f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s

# =============================================================================
# 1. EDITABLE TABLES
# =============================================================================

NPORTS = 4                                     # must match NPORTS in s8glue65.v

# --- board outline (mm). J1 sits on the bottom edge (y = 0). ---
BOARD_W, BOARD_H = 102.87, 100.33

# --- J1: 2x40 right-angle bus header (101.6 mm). PROVISIONAL pinout - edit when final. ---
BUS_PINOUT = {
    1: "GND", 2: "GND", 3: "+5V", 4: "+5V",
    **{5 + i: "A%d" % i for i in range(16)},          # 5..20  A0..A15
    **{21 + i: "D%d" % i for i in range(8)},          # 21..28 D0..D7
    29: "RW", 30: "PHI2", 31: "RES_N", 32: "IRQ_N", 33: "RDY",
    77: "+5V", 78: "+5V", 79: "GND", 80: "GND",
}

# --- CPLD (EPM7128SLC84) signal -> pin. Must match the Quartus assignment. ---
CPLD_FIXED = {"res_n": 1, "phi2": 83}          # GCLRn and GCLK1 dedicated inputs
CPLD_TIE_GND = [2, 84]                          # unused dedicated inputs
CPLD_VCC = [3, 13, 26, 38, 43, 53, 66, 78]
CPLD_GND = [7, 19, 32, 42, 47, 59, 72, 82]
# JTAG is disabled in the CPLD (program it in a socket programmer), so these four pins are
# ordinary I/O. They are left free; the signals below use other pins.
CPLD_JTAG_PINS = [14, 23, 62, 71]

# signal name in s8glue65.v -> schematic net
CPLD_SIGNALS = (
    [("a[%d]" % i, "A%d" % i) for i in range(16)] +
    [("rw", "RW"), ("irq_n", "IRQ_N"), ("rdy", "RDY")] +
    [("ld[%d]" % i, "LD%d" % i) for i in range(8)] +
    [("buf_oe_n", "BUF_OE_N"), ("buf_dir", "BUF_DIR")] +
    [("la[%d]" % i, "LA%d" % i) for i in range(3)] +
    [("rd_n", "RD_N"), ("wr_n", "WR_N"), ("mr", "MR")] +
    [("cs_n[%d]" % i, "CS%d_N" % i) for i in range(NPORTS)] +
    [("intrpt[%d]" % i, "INT%d" % i) for i in range(NPORTS)] +
    [("out2_n[%d]" % i, "OUT2_%d_N" % i) for i in range(NPORTS)]
)

# --- through-hole PLCC socket geometry (CHECK against your socket's drawing) ---
# Posts on a 0.1" grid in two square rings, staggered; centre-to-ring distance:
PLCC_RINGS = {44: (0.30, 0.40), 84: (0.55, 0.65)}   # inches (inner, outer)
PLCC_DRILL, PLCC_PAD = 0.9, 1.6                     # mm

# =============================================================================
# 2. LIBRARY: packages
# =============================================================================
packages = {}

def pkg(name, body):
    packages[name] = '<package name="%s">\n%s</package>\n' % (name, body)

def pad(n, x, y, drill, dia, square=False):
    return '<pad name="%s" x="%s" y="%s" drill="%s" diameter="%s"%s/>\n' % (
        n, f(x), f(y), f(drill), f(dia), ' shape="square"' if square else "")

def smd(n, x, y, dx, dy):
    return '<smd name="%s" x="%s" y="%s" dx="%s" dy="%s" layer="1"/>\n' % (n, f(x), f(y), f(dx), f(dy))

def wire(x1, y1, x2, y2, layer, width=0.127):
    return '<wire x1="%s" y1="%s" x2="%s" y2="%s" width="%s" layer="%d"/>\n' % (
        f(x1), f(y1), f(x2), f(y2), f(width), layer)

def rect_outline(x1, y1, x2, y2, layer=21, width=0.2032):
    return (wire(x1, y1, x2, y1, layer, width) + wire(x2, y1, x2, y2, layer, width) +
            wire(x2, y2, x1, y2, layer, width) + wire(x1, y2, x1, y1, layer, width))

def names(x, y):
    return ('<text x="%s" y="%s" size="1.27" layer="25">&gt;NAME</text>\n' % (f(x), f(y + 1.0)) +
            '<text x="%s" y="%s" size="1.27" layer="27">&gt;VALUE</text>\n' % (f(x), f(y - 0.5)))

def plcc_th(n):
    """Through-hole PLCC socket. Returns pad positions too, for checking."""
    h = n // 8                         # per side = 2h+1
    inner, outer = (r * 25.4 for r in PLCC_RINGS[n])
    step = 0.05 * 25.4
    pos = {}
    def ring(off):
        return outer if (h - abs(off)) % 2 == 0 else inner
    # top: pin1 at centre, going left
    for j in range(h + 1):
        pos[1 + j] = (-j * step, ring(j))
    for s in range(2 * h + 1):         # left side, top to bottom
        off = h - s
        pos[h + 2 + s] = (-ring(off), off * step)
    for s in range(2 * h + 1):         # bottom, left to right
        off = -h + s
        pos[3 * h + 3 + s] = (off * step, -ring(off))
    for s in range(2 * h + 1):         # right, bottom to top
        off = -h + s
        pos[5 * h + 4 + s] = (ring(off), off * step)
    for s in range(h):                 # top right, going left towards pin 1
        off = h - s
        pos[7 * h + 5 + s] = (off * step, ring(off))
    assert sorted(pos) == list(range(1, n + 1)), "PLCC numbering"
    body = "".join(pad(p, x, y, PLCC_DRILL, PLCC_PAD, square=(p == 1)) for p, (x, y) in sorted(pos.items()))
    e = outer + 2.0
    body += rect_outline(-e, -e, e, e)
    body += wire(-1.5, e, 0, e - 1.5, 21) + wire(0, e - 1.5, 1.5, e, 21)   # pin-1 notch
    body += names(-e, e + 0.5)
    pkg("PLCC%d-TH" % n, body)
    return pos

PLCC44_POS = plcc_th(44)
PLCC84_POS = plcc_th(84)

def dip(n, name, only=None):
    body = ""
    half = n // 2
    for i in range(n):
        p = i + 1
        if only and p not in only:
            continue
        if i < half:
            x, y = -3.81, ((half - 1) / 2 - i) * G
        else:
            x, y = 3.81, (i - half - (half - 1) / 2) * G
        body += pad(p, x, y, 0.8, 1.6, square=(p == 1))
    t = (half - 1) / 2 * G + 1.6
    body += rect_outline(-2.6, -t, 2.6, t)
    body += wire(-1.0, t, 0, t - 1.0, 21) + wire(0, t - 1.0, 1.0, t, 21)
    body += names(-2.6, t + 0.5)
    pkg(name, body)

dip(20, "DIP20")
dip(14, "OSC-DIP14", only=(1, 7, 8, 14))
dip(16, "DIP16")

def soic28w():
    body = ""
    for i in range(14):
        body += smd(i + 1, -4.7, (6.5 - i) * 1.27, 2.0, 0.6)
        body += smd(15 + i, 4.7, (i - 6.5) * 1.27, 2.0, 0.6)
    body += rect_outline(-3.75, -9.0, 3.75, 9.0, 21)
    body += '<circle x="-2.8" y="8.0" radius="0.4" width="0.2" layer="21"/>\n'
    body += names(-3.75, 9.5)
    pkg("SOIC28W", body)
soic28w()

def header(rows, cols, name, right_angle=False):
    body = ""
    x0 = -(cols - 1) / 2 * G
    for k in range(cols):
        body += pad(2 * k + 1, x0 + k * G, -G / 2, 1.0, 1.7, square=(k == 0))
        body += pad(2 * k + 2, x0 + k * G, G / 2, 1.0, 1.7)
    w = (cols - 1) / 2 * G + 1.27
    if right_angle:   # pins exit towards -y (board edge side)
        body += rect_outline(-w, -G / 2 - 1.27, w, G / 2 + 1.27)
        body += rect_outline(-w, -G / 2 - 3.0, w, -G / 2 - 3.0 - 2.54, 21)
    else:
        body += rect_outline(-w, -G / 2 - 1.27, w, G / 2 + 1.27)
    body += names(-w, G / 2 + 1.8)
    pkg(name, body)

header(2, 5, "HDR2X5")
header(2, 3, "HDR2X3")
header(2, 40, "HDR2X40-RA", right_angle=True)

pkg("R-AXIAL-0.4", pad(1, -5.08, 0, 0.8, 1.6) + pad(2, 5.08, 0, 0.8, 1.6) +
    rect_outline(-3.0, -1.0, 3.0, 1.0) + names(-3.0, 1.5))
pkg("C-0.2", pad(1, -2.54, 0, 0.8, 1.6) + pad(2, 2.54, 0, 0.8, 1.6) +
    rect_outline(-3.6, -1.2, 3.6, 1.2) + names(-3.6, 1.7))
pkg("CPOL-RAD-0.1", pad("+", -1.27, 0, 0.8, 1.6, square=True) + pad("-", 1.27, 0, 0.8, 1.6) +
    '<circle x="0" y="0" radius="2.6" width="0.2" layer="21"/>\n' + names(-2.6, 3.0))

# =============================================================================
# 3. LIBRARY: symbols and devices
# =============================================================================
symbols, devicesets = {}, {}
SYMPINS = {}          # symbol -> {pin: (x, y, side)}

def rect_symbol(name, left, right, width):
    """left/right: lists of (pin_name, direction) or None for a gap."""
    n = max(len(left), len(right))
    top = ((n - 1) // 2) * G
    hw = width / 2
    out, pins = "", {}
    for side, lst in (("L", left), ("R", right)):
        for i, p in enumerate(lst):
            if p is None:
                continue
            pn, d = p
            y = top - i * G
            x = -hw - G if side == "L" else hw + G
            rot = "" if side == "L" else ' rot="R180"'
            out += '<pin name="%s" x="%s" y="%s" length="short" direction="%s"%s/>\n' % (
                escape(pn), f(x), f(y), d, rot)
            pins[pn] = (x, y, side)
    yb = top - (n - 1) * G - G
    out += rect_outline(-hw, top + G, hw, yb, 94, 0.254)
    out += '<text x="%s" y="%s" size="1.778" layer="95">&gt;NAME</text>\n' % (f(-hw), f(top + G + 0.8))
    out += '<text x="%s" y="%s" size="1.778" layer="96">&gt;VALUE</text>\n' % (f(-hw), f(yb - 2.6))
    symbols[name] = '<symbol name="%s">\n%s</symbol>\n' % (name, out)
    SYMPINS[name] = pins

def two_pin_symbol(name, p1, p2, kind):
    out = ('<pin name="%s" x="-5.08" y="0" length="short" direction="pas"/>\n' % p1 +
           '<pin name="%s" x="5.08" y="0" length="short" direction="pas" rot="R180"/>\n' % p2)
    if kind == "R":
        out += rect_outline(-2.54, -1.016, 2.54, 1.016, 94, 0.254)
    else:
        out += wire(-2.54, 0, -0.508, 0, 94, 0.1524) + wire(0.508, 0, 2.54, 0, 94, 0.1524)
        out += wire(-0.508, -1.524, -0.508, 1.524, 94, 0.4064)
        out += wire(0.508, -1.524, 0.508, 1.524, 94, 0.4064 if kind == "C" else 0.1524)
    out += '<text x="-2.54" y="1.8" size="1.778" layer="95">&gt;NAME</text>\n'
    out += '<text x="-2.54" y="-3.6" size="1.778" layer="96">&gt;VALUE</text>\n'
    symbols[name] = '<symbol name="%s">\n%s</symbol>\n' % (name, out)
    SYMPINS[name] = {p1: (-5.08, 0, "L"), p2: (5.08, 0, "R")}

DEV = {}      # deviceset -> (symbol, package, {pin: pad}, prefix)

def device(dsname, sym, package, pinpad, prefix):
    assert set(pinpad) == set(SYMPINS[sym]), "%s: pins %s" % (dsname, set(pinpad) ^ set(SYMPINS[sym]))
    connects = "".join('<connect gate="G$1" pin="%s" pad="%s"/>\n' % (escape(p), pd)
                       for p, pd in pinpad.items())
    devicesets[dsname] = (
        '<deviceset name="%s" prefix="%s" uservalue="yes">\n<gates>\n'
        '<gate name="G$1" symbol="%s" x="0" y="0"/>\n</gates>\n<devices>\n'
        '<device name="" package="%s">\n<connects>\n%s</connects>\n'
        '<technologies>\n<technology name=""/>\n</technologies>\n</device>\n'
        '</devices>\n</deviceset>\n' % (dsname, prefix, sym, package, connects))
    DEV[dsname] = (sym, package, pinpad, prefix)

# --- TL16C750 (pins from TI SLLS191C, FN package) ---
UART_PADS = {
    "D0": 2, "D1": 3, "D2": 4, "D3": 5, "D4": 6, "D5": 7, "D6": 8, "D7": 9,
    "RCLK": 10, "SIN": 11, "SOUT": 13, "CS0": 14, "CS1": 15, "!CS2": 16,
    "!BAUDOUT": 17, "XIN": 18, "XOUT": 19, "!WR1": 20, "WR2": 21, "VSS": 22,
    "!RD1": 24, "RD2": 25, "DDIS": 26, "!TXRDY": 27, "!ADS": 28,
    "A2": 29, "A1": 30, "A0": 31, "!RXRDY": 32, "INTRPT": 33, "!OUT2": 35,
    "!RTS": 36, "!DTR": 37, "!OUT1": 38, "MR": 39, "!CTS": 40, "!DSR": 41,
    "!DCD": 42, "!RI": 43, "VCC": 44,
}
rect_symbol("TL16C750",
    [("D%d" % i, "io") for i in range(8)] + [None] +
    [("A0", "in"), ("A1", "in"), ("A2", "in"), ("!ADS", "in"), None,
     ("CS0", "in"), ("CS1", "in"), ("!CS2", "in"), None,
     ("!RD1", "in"), ("RD2", "in"), ("!WR1", "in"), ("WR2", "in"), None,
     ("MR", "in"), ("XIN", "in"), ("XOUT", "out"), ("RCLK", "in"), None,
     ("VCC", "pwr"), ("VSS", "pwr")],
    [("SIN", "in"), ("SOUT", "out"), None, ("!RTS", "out"), ("!DTR", "out"),
     ("!CTS", "in"), ("!DSR", "in"), ("!DCD", "in"), ("!RI", "in"), None,
     ("INTRPT", "out"), ("!OUT1", "out"), ("!OUT2", "out"), None,
     ("!BAUDOUT", "out"), ("DDIS", "out"), ("!TXRDY", "out"), ("!RXRDY", "out")],
    25.4)
device("TL16C750", "TL16C750", "PLCC44-TH", UART_PADS, "U")

# --- EPM7128SLC84 ---
def cpld_pin_name(p):
    if p in CPLD_VCC: return "VCC@%d" % p
    if p in CPLD_GND: return "GND@%d" % p
    return {1: "IN1/GCLRN", 2: "IN2/GCLK2", 83: "IN83/GCLK1", 84: "IN84/OE1",
            14: "IO14/TDI", 23: "IO23/TMS", 62: "IO62/TCK", 71: "IO71/TDO"}.get(p, "IO%d" % p)
def cpld_dir(p):
    if p in CPLD_VCC or p in CPLD_GND: return "pwr"
    if p in (1, 2, 83, 84): return "in"
    return "io"
CPLD_PADS = {cpld_pin_name(p): p for p in range(1, 85)}
rect_symbol("EPM7128S-84",
    [(cpld_pin_name(p), cpld_dir(p)) for p in range(1, 43)],
    [(cpld_pin_name(p), cpld_dir(p)) for p in range(43, 85)], 30.48)
device("EPM7128SLC84", "EPM7128S-84", "PLCC84-TH", CPLD_PADS, "U")

# --- 74ACT245 / 74ACT244 ---
P245 = {"DIR": 1, "!OE": 19, "GND": 10, "VCC": 20,
        **{"A%d" % i: 1 + i for i in range(1, 9)}, **{"B%d" % i: 19 - i for i in range(1, 9)}}
rect_symbol("74245", [("DIR", "in"), ("!OE", "in"), None] + [("A%d" % i, "io") for i in range(1, 9)] +
            [None, ("VCC", "pwr"), ("GND", "pwr")], [None, None, None] + [("B%d" % i, "io") for i in range(1, 9)], 15.24)
device("74ACT245", "74245", "DIP20", P245, "U")

P244 = {"!1OE": 1, "1A1": 2, "2Y4": 3, "1A2": 4, "2Y3": 5, "1A3": 6, "2Y2": 7, "1A4": 8,
        "2Y1": 9, "GND": 10, "2A1": 11, "1Y4": 12, "2A2": 13, "1Y3": 14, "2A3": 15,
        "1Y2": 16, "2A4": 17, "1Y1": 18, "!2OE": 19, "VCC": 20}
rect_symbol("74244",
    [("!1OE", "in")] + [("1A%d" % i, "in") for i in range(1, 5)] + [None, ("!2OE", "in")] +
    [("2A%d" % i, "in") for i in range(1, 5)] + [None, ("VCC", "pwr"), ("GND", "pwr")],
    [None] + [("1Y%d" % i, "out") for i in range(1, 5)] + [None, None] + [("2Y%d" % i, "out") for i in range(1, 5)],
    15.24)
device("74ACT244", "74244", "DIP20", P244, "U")

# --- oscillator ---
rect_symbol("OSC", [("VCC", "pwr"), ("GND", "pwr")], [("OUT", "out")], 12.7)
device("OSC-DIP14", "OSC", "OSC-DIP14", {"VCC": 14, "GND": 7, "OUT": 8}, "X")

# --- MAX3232 (DIP-16; same pinout as MAX232/MAX232A/MAX202) ---
P3232 = {"C1+": 1, "V+": 2, "C1-": 3, "C2+": 4, "C2-": 5, "V-": 6, "T2OUT": 7, "R2IN": 8,
         "R2OUT": 9, "T2IN": 10, "T1IN": 11, "R1OUT": 12, "R1IN": 13, "T1OUT": 14,
         "GND": 15, "VCC": 16}
rect_symbol("MAX3232",
    [("T1IN", "in"), ("T2IN", "in"), None, ("R1OUT", "out"), ("R2OUT", "out"), None,
     ("VCC", "pwr"), ("GND", "pwr")],
    [("T1OUT", "out"), ("T2OUT", "out"), None, ("R1IN", "in"), ("R2IN", "in"), None,
     ("C1+", "pas"), ("C1-", "pas"), ("C2+", "pas"), ("C2-", "pas"), None, ("V+", "pas"), ("V-", "pas")],
    15.24)
device("MAX3232", "MAX3232", "DIP16", P3232, "U")

# --- headers ---
def header_sym(name, n):
    rect_symbol(name, [(str(p), "pas") for p in range(1, n + 1, 2)],
                [(str(p), "pas") for p in range(2, n + 1, 2)], 7.62)
header_sym("HDR2X5", 10)
header_sym("HDR2X3", 6)
header_sym("HDR2X40", 80)
device("HDR2X5", "HDR2X5", "HDR2X5", {str(p): p for p in range(1, 11)}, "J")
device("HDR2X3", "HDR2X3", "HDR2X3", {str(p): p for p in range(1, 7)}, "J")
device("HDR2X40-RA", "HDR2X40", "HDR2X40-RA", {str(p): p for p in range(1, 81)}, "J")

# --- passives ---
two_pin_symbol("R", "1", "2", "R")
two_pin_symbol("C", "1", "2", "C")
two_pin_symbol("CPOL", "+", "-", "CPOL")
device("R", "R", "R-AXIAL-0.4", {"1": 1, "2": 2}, "R")
device("C", "C", "C-0.2", {"1": 1, "2": 2}, "C")
device("CPOL", "CPOL", "CPOL-RAD-0.1", {"+": "+", "-": "-"}, "C")

# =============================================================================
# 4. PARTS, PLACEMENT AND CONNECTIONS
# =============================================================================
parts = {}     # name -> dict(ds, value, sheet, x, y, conn={pin: net})
sheet_titles = {}
cap_no = [0]

def part(name, ds, value, sheet, x, y, conn):
    pins = SYMPINS[DEV[ds][0]]
    for p in conn:
        assert p in pins, "%s has no pin %s" % (name, p)
    parts[name] = dict(ds=ds, value=value, sheet=sheet, x=x, y=y, conn=conn)

def cap(sheet, x, y, n1, n2, value="100nF"):
    cap_no[0] += 1
    name = "C%d" % cap_no[0]
    part(name, "C", value, sheet, x, y, {"1": n1, "2": n2})
    return name

# Reference designators
UART = ["U%d" % (1 + n) for n in range(NPORTS)]          # U1-U4
CPLD, BUF, CLKBUF = "U5", "U6", "U7"
XCVR = ["U%d" % (8 + n) for n in range(NPORTS)]          # U8-U11
PORTJ = ["J%d" % (3 + n) for n in range(NPORTS)]         # J3-J6
INSIDE = {}            # decoupling cap -> socket it sits inside on the board

def cap(name, sheet, x, y, n1, n2, value="100nF", inside=None):
    part(name, "C", value, sheet, x, y, {"1": n1, "2": n2})
    if inside:
        INSIDE[name] = inside

# ---------- sheet 1: bus connector, CPLD, data buffer ----------
sheet_titles[1] = "Bus connector, card CPLD (JTAG disabled), data buffer"
part("J1", "HDR2X40-RA", "BUS 2x40 RA", 1, 25.4, 165.1,
     {str(p): n for p, n in BUS_PINOUT.items()})

used = set(CPLD_VCC) | set(CPLD_GND) | set(CPLD_JTAG_PINS) | {1, 2, 83, 84}
free_io = [p for p in range(1, 85) if p not in used]
assert len(CPLD_SIGNALS) <= len(free_io), "not enough CPLD pins"
CPLD_ASSIGN = dict(CPLD_FIXED)
for (sig, net), p in zip(CPLD_SIGNALS, free_io):
    CPLD_ASSIGN[sig] = p
SIG2NET = dict(CPLD_SIGNALS); SIG2NET["res_n"] = "RES_N"; SIG2NET["phi2"] = "PHI2"
cconn = {}
for sig, p in CPLD_ASSIGN.items():
    cconn[cpld_pin_name(p)] = SIG2NET[sig]
for p in CPLD_VCC: cconn[cpld_pin_name(p)] = "+5V"
for p in CPLD_GND: cconn[cpld_pin_name(p)] = "GND"
for p in CPLD_TIE_GND: cconn[cpld_pin_name(p)] = "GND"
part(CPLD, "EPM7128SLC84", "EPM7128SLC84-7", 1, 127.0, 190.5, cconn)

part(BUF, "74ACT245", "74ACT245", 1, 228.6, 228.6,
     {"DIR": "BUF_DIR", "!OE": "BUF_OE_N", "VCC": "+5V", "GND": "GND",
      **{"A%d" % i: "D%d" % (i - 1) for i in range(1, 9)},
      **{"B%d" % i: "LD%d" % (i - 1) for i in range(1, 9)}})
part("R2", "R", "3k3", 1, 228.6, 149.86, {"1": "IRQ_N", "2": "+5V"})
part("R3", "R", "3k3", 1, 228.6, 142.24, {"1": "RDY", "2": "+5V"})

# ---------- sheet 2: clock and decoupling ----------
sheet_titles[2] = "Clock, decoupling (each 100nF sits inside its chip's socket)"
part("X1", "OSC-DIP14", "14.7456MHz", 2, 38.1, 190.5, {"VCC": "+5V", "GND": "GND", "OUT": "OSC"})
part(CLKBUF, "74ACT244", "74ACT244", 2, 101.6, 190.5,
     {"!1OE": "GND", "1A1": "OSC", "1A2": "GND", "1A3": "GND", "1A4": "GND",
      "!2OE": "GND", "2A1": "GND", "2A2": "GND", "2A3": "GND", "2A4": "GND",
      "1Y1": "CLK_R", "VCC": "+5V", "GND": "GND"})
part("R1", "R", "33R", 2, 162.56, 203.2, {"1": "CLK_R", "2": "CLK"})
owners = UART + [CPLD] * 4 + [BUF, CLKBUF, "X1"] + XCVR
for i, who in enumerate(owners):
    cap("C%d" % (i + 1), 2, 30.48 + (i % 5) * 30.48, 127.0 - (i // 5) * 15.24, "+5V", "GND", inside=who)
NDEC = len(owners)                                        # C1-C15
part("C%d" % (NDEC + 4 * NPORTS + 1), "CPOL", "10uF 16V", 2, 30.48, 60.96, {"+": "+5V", "-": "GND"})
part("C%d" % (NDEC + 4 * NPORTS + 2), "CPOL", "10uF 16V", 2, 60.96, 60.96, {"+": "+5V", "-": "GND"})

# ---------- sheet 3: UARTs ----------
sheet_titles[3] = "UARTs 0-%d (TL16C750)" % (NPORTS - 1)
for n in range(NPORTS):
    x = 50.8 + (n % 2) * 127.0
    y = 203.2 - (n // 2) * 101.6
    part(UART[n], "TL16C750", "TL16C750FN", 3, x, y, {
        **{"D%d" % i: "LD%d" % i for i in range(8)},
        "A0": "LA0", "A1": "LA1", "A2": "LA2", "!ADS": "GND",
        "CS0": "+5V", "CS1": "+5V", "!CS2": "CS%d_N" % n,
        "!RD1": "RD_N", "RD2": "GND", "!WR1": "WR_N", "WR2": "GND",
        "MR": "MR", "XIN": "CLK",
        "RCLK": "BAUD%d" % n, "!BAUDOUT": "BAUD%d" % n,
        "VCC": "+5V", "VSS": "GND",
        "SIN": "SIN%d" % n, "SOUT": "SOUT%d" % n,
        "!RTS": "RTS%d_N" % n,
        "!CTS": "CTS%d_N" % n,
        "!DSR": "GND", "!DCD": "GND", "!RI": "+5V",   # unused: DSR/DCD always on, no ring
        "INTRPT": "INT%d" % n, "!OUT2": "OUT2_%d_N" % n,
    })

# ---------- sheet 4: RS-232 transceivers and port headers ----------
sheet_titles[4] = "RS-232 ports 0-%d" % (NPORTS - 1)
PUMP = {}                                                 # port -> its 4 pump caps
for n in range(NPORTS):
    y = 228.6 - n * 63.5
    part(XCVR[n], "MAX3232", "MAX3232CPE", 4, 63.5, y, {
        "T1IN": "SOUT%d" % n, "T2IN": "RTS%d_N" % n,
        "R1OUT": "SIN%d" % n, "R2OUT": "CTS%d_N" % n,
        "VCC": "+5V", "GND": "GND",
        "T1OUT": "P%d_TXD" % n, "T2OUT": "P%d_RTS" % n,
        "R1IN": "P%d_RXD" % n, "R2IN": "P%d_CTS" % n,
        "C1+": "C1P_%d" % n, "C1-": "C1N_%d" % n, "C2+": "C2P_%d" % n, "C2-": "C2N_%d" % n,
        "V+": "VP_%d" % n, "V-": "VN_%d" % n,
    })
    # port header 2x3: 1 RXD, 2 RTS, 3 TXD, 4 CTS, 5 GND, 6 GND
    part(PORTJ[n], "HDR2X3", "PORT %d" % n, 4, 160.02, y, {
        "1": "P%d_RXD" % n, "2": "P%d_RTS" % n, "3": "P%d_TXD" % n, "4": "P%d_CTS" % n,
        "5": "GND", "6": "GND"})
    c0 = NDEC + 1 + 4 * n
    PUMP[n] = ["C%d" % (c0 + k) for k in range(4)]
    cap(PUMP[n][0], 4, 210.82, y + 10.16, "C1P_%d" % n, "C1N_%d" % n, "100nF")
    cap(PUMP[n][1], 4, 210.82, y + 2.54, "C2P_%d" % n, "C2N_%d" % n, "470nF")
    cap(PUMP[n][2], 4, 210.82, y - 5.08, "VP_%d" % n, "GND", "470nF")
    cap(PUMP[n][3], 4, 210.82, y - 12.7, "GND", "VN_%d" % n, "470nF")

# =============================================================================
# 5. WRITE THE .SCH
# =============================================================================
LAYERS = [(1, "Top", 4), (2, "Route2", 1), (15, "Route15", 4), (16, "Bottom", 1), (17, "Pads", 2), (18, "Vias", 2), (19, "Unrouted", 6),
          (20, "Dimension", 15), (21, "tPlace", 7), (22, "bPlace", 7), (23, "tOrigins", 15),
          (24, "bOrigins", 15), (25, "tNames", 7), (26, "bNames", 7), (27, "tValues", 7),
          (28, "bValues", 7), (29, "tStop", 7), (30, "bStop", 7), (31, "tCream", 7),
          (32, "bCream", 7), (35, "tGlue", 7), (36, "bGlue", 7), (39, "tKeepout", 4),
          (40, "bKeepout", 1), (41, "tRestrict", 4), (42, "bRestrict", 1), (43, "vRestrict", 2),
          (44, "Drills", 7), (45, "Holes", 7), (46, "Milling", 3), (47, "Measures", 7),
          (48, "Document", 7), (49, "Reference", 7), (51, "tDocu", 7), (52, "bDocu", 7),
          (91, "Nets", 2), (92, "Busses", 1), (93, "Pins", 2), (94, "Symbols", 4),
          (95, "Names", 7), (96, "Values", 7), (97, "Info", 7), (98, "Guide", 6)]

STUB = 2 * G
abs_pin = {}          # (part, pin) -> (x, y)

def sheet_xml(sh):
    inst, nets = "", {}
    for name, p in sorted(parts.items()):
        if p["sheet"] != sh:
            continue
        inst += '<instance part="%s" gate="G$1" x="%s" y="%s"/>\n' % (name, f(p["x"]), f(p["y"]))
        sym = DEV[p["ds"]][0]
        for pin, net in p["conn"].items():
            px, py, side = SYMPINS[sym][pin]
            ax, ay = p["x"] + px, p["y"] + py
            abs_pin[(name, pin)] = (ax, ay)
            ex = ax - STUB if side == "L" else ax + STUB
            seg = ('<segment>\n<pinref part="%s" gate="G$1" pin="%s"/>\n' % (name, escape(pin)) +
                   wire(ax, ay, ex, ay, 91, 0.1524) +
                   '<label x="%s" y="%s" size="1.27" layer="95"%s/>\n</segment>\n' % (
                       f(ex), f(ay), ' rot="R180"' if side == "L" else ""))
            nets.setdefault(net, []).append(seg)
    netxml = "".join('<net name="%s" class="0">\n%s</net>\n' % (escape(n), "".join(s))
                     for n, s in sorted(nets.items()))
    title = ('<text x="0" y="285" size="3.81" layer="97">echo65 4-port serial card - sheet %d: %s</text>\n'
             % (sh, escape(sheet_titles[sh])))
    if sh == 1:
        title += ('<text x="0" y="278" size="2.54" layer="97">J1 PINOUT IS PROVISIONAL - edit BUS_PINOUT in gen_eagle.py</text>\n'
                  '<text x="0" y="273" size="2.54" layer="97">CPLD pins must match s8glue65_pins.tcl (generated together)</text>\n')
    if sh == 4:
        title += ('<text x="0" y="278" size="2.54" layer="97">MAX3232 (DIP-16, MAX232 pinout). Only TXD/RXD/RTS/CTS are used.</text>\n')
    return ('<sheet>\n<plain>\n%s</plain>\n<instances>\n%s</instances>\n<busses>\n</busses>\n'
            '<nets>\n%s</nets>\n</sheet>\n' % (title, inst, netxml))

def write_sch(path):
    lib = ('<library name="echo65">\n<description>Parts for the echo65 serial card '
           '(generated by gen_eagle.py)</description>\n<packages>\n%s</packages>\n'
           '<symbols>\n%s</symbols>\n<devicesets>\n%s</devicesets>\n</library>\n' % (
               "".join(packages.values()), "".join(symbols.values()), "".join(devicesets.values())))
    partxml = "".join('<part name="%s" library="echo65" deviceset="%s" device="" value="%s"/>\n' % (
        n, p["ds"], escape(p["value"])) for n, p in sorted(parts.items()))
    sheets = "".join(sheet_xml(s) for s in sorted(sheet_titles))
    layers = "".join('<layer number="%d" name="%s" color="%d" fill="1" visible="yes" active="yes"/>\n'
                     % l for l in LAYERS)
    doc = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE eagle SYSTEM "eagle.dtd">\n'
           '<eagle version="7.7.0">\n<drawing>\n<settings>\n<setting alwaysvectorfont="no"/>\n'
           '<setting verticaltext="up"/>\n</settings>\n'
           '<grid distance="0.1" unitdist="inch" unit="inch" style="lines" multiple="1" display="no" '
           'altdistance="0.01" altunitdist="inch" altunit="inch"/>\n<layers>\n%s</layers>\n'
           '<schematic xreflabel="%%F%%N/%%S.%%C%%R" xrefpart="/%%S.%%C%%R">\n<libraries>\n%s</libraries>\n'
           '<attributes>\n</attributes>\n<variantdefs>\n</variantdefs>\n<classes>\n'
           '<class number="0" name="default" width="0" drill="0">\n</class>\n</classes>\n'
           '<parts>\n%s</parts>\n<sheets>\n%s</sheets>\n</schematic>\n</drawing>\n</eagle>\n'
           % (layers, lib, partxml, sheets))
    open(path, "w").write(doc)

def write_pins(path):
    with open(path, "w") as fh:
        fh.write("# Quartus II pin assignments for s8glue65 on EPM7128SLC84 - generated by gen_eagle.py\n")
        fh.write("# Source in Quartus: Tools > Tcl Scripts, or  quartus_sh -t s8glue65_pins.tcl\n")
        fh.write("set_global_assignment -name DEVICE EPM7128SLC84-7\n")
        fh.write("# JTAG off: pins 14, 23, 62, 71 become user I/O (program the chip in a socket programmer)\n")
        fh.write("set_global_assignment -name MAX7000_ENABLE_JTAG_BST_SUPPORT OFF\n")
        for sig, p in sorted(CPLD_ASSIGN.items(), key=lambda t: t[1]):
            fh.write("set_location_assignment PIN_%d -to %s\n" % (p, sig))

def write_netlist(path):
    nets = {}
    for name, p in parts.items():
        pinpad = DEV[p["ds"]][2]
        for pin, net in p["conn"].items():
            nets.setdefault(net, []).append("%s.%s" % (name, pinpad[pin]))
    with open(path, "w") as fh:
        fh.write("# net: part.pad ...  (generated by gen_eagle.py)\n")
        for n in sorted(nets):
            fh.write("%-12s %s\n" % (n, " ".join(sorted(nets[n]))))
    return nets

SOCKETS = [("PLCC-44 through-hole socket, open centre", NPORTS, "U1-U4"),
           ("PLCC-84 through-hole socket, open centre", 1, "U5"),
           ("DIP-20 socket (0.3in), open frame", 2, "U6, U7"),
           ("DIP-16 socket (0.3in), open frame", NPORTS, "U8-U11"),
           ("Full-size DIP-14 oscillator socket, open frame", 1, "X1")]

def write_bom(path):
    groups = {}
    for name, p in parts.items():
        key = (p["ds"], p["value"], DEV[p["ds"]][1])
        groups.setdefault(key, []).append(name)
    def k(n):
        return (n.rstrip("0123456789"), int("0" + n[len(n.rstrip("0123456789")):]))
    with open(path, "w") as fh:
        fh.write("qty,value,part,footprint,references\n")
        for (ds, val, pk), refs in sorted(groups.items(), key=lambda t: k(sorted(t[1], key=k)[0])):
            refs = sorted(refs, key=k)
            fh.write('%d,"%s",%s,%s,"%s"\n' % (len(refs), val, ds, pk, " ".join(refs)))
        for what, q, refs in SOCKETS:
            fh.write('%d,"%s",socket,-,"%s"\n' % (q, what, refs))
        fh.write('%d,"6-way header cable to DB9 male (see README for wiring)",cable,-,"J3-J6"\n' % NPORTS)


# =============================================================================
# 6. BOARD: outline and first placement (x, y in mm, rotation in degrees)
#    J1 along the bottom edge; CPLD bottom-left; UARTs in a row across the
#    middle; each port's MAX3232, header and pump caps in a column above its
#    UART. Every 100 nF decoupling cap sits INSIDE its chip's socket.
# =============================================================================
COLX = [13.9 + 25.0 * n for n in range(NPORTS)]           # port column centres
# Bus connector J1 on the TOP edge (rotated 180 so its right-angle body faces the edge);
# CPLD top-left under it; UARTs across the middle; each port's MAX3232, header and pump
# caps in a column below its UART, headers on the bottom edge.
H = BOARD_H
PLACE = {
    "J1": (BOARD_W / 2, H - 7.0, 180),
    CPLD: (21.5, H - 30.5, 0),
    BUF: (58.0, H - 18.0, 90),
    CLKBUF: (58.0, H - 34.0, 90),
    "X1": (88.0, H - 34.0, 90),
    "R1": (52.0, H - 43.0, 0), "R2": (66.0, H - 43.0, 0), "R3": (80.0, H - 43.0, 0),
    "C%d" % (NDEC + 4 * NPORTS + 1): (86.0, H - 18.0, 0),     # bulk caps by J1's power pins
    "C%d" % (NDEC + 4 * NPORTS + 2): (93.0, H - 18.0, 0),
}
for n in range(NPORTS):
    cx = COLX[n]
    PLACE[UART[n]] = (cx, H - 64.0, 0)
    PLACE[XCVR[n]] = (cx, H - 84.0, 90)
    PLACE[PORTJ[n]] = (cx, H - 96.0, 0)
    for k, (dx, y) in enumerate(((-8.3, 92.5), (-8.3, 97.5), (8.3, 92.5), (8.3, 97.5))):
        PLACE[PUMP[n][k]] = (cx + dx, H - y, 0)
# decoupling caps inside their sockets
_cpld_slots = [(-6.0, 5.0), (6.0, 5.0), (-6.0, -5.0), (6.0, -5.0)]
for c, who in sorted(INSIDE.items(), key=lambda t: int(t[0][1:])):
    ox, oy, _ = PLACE[who]
    if who == CPLD:
        dx, dy = _cpld_slots.pop(0)
        PLACE[c] = (ox + dx, oy + dy, 0)
    else:
        PLACE[c] = (ox, oy, 0)
assert set(PLACE) == set(parts), set(PLACE) ^ set(parts)

def write_brd(path):
    used = sorted({DEV[p["ds"]][1] for p in parts.values()})
    lib = ('<library name="echo65">\n<packages>\n%s</packages>\n</library>\n'
           % "".join(packages[u] for u in used))
    outline = "".join(wire(x1, y1, x2, y2, 20, 0) for x1, y1, x2, y2 in (
        (0, 0, BOARD_W, 0), (BOARD_W, 0, BOARD_W, BOARD_H),
        (BOARD_W, BOARD_H, 0, BOARD_H), (0, BOARD_H, 0, 0)))
    outline += '<text x="45" y="49.5" size="1.27" layer="21">echo65 4-port serial</text>\n'

    elems = ""
    for name in sorted(parts):
        p = parts[name]; x, y, rot = PLACE[name]
        elems += '<element name="%s" library="echo65" package="%s" value="%s" x="%s" y="%s"%s/>\n' % (
            name, DEV[p["ds"]][1], escape(p["value"]), f(x), f(y), ' rot="R%d"' % rot if rot else "")
    sig = {}
    for name, p in parts.items():
        pinpad = DEV[p["ds"]][2]
        for pin, net in p["conn"].items():
            sig.setdefault(net, []).append((name, pinpad[pin]))
    # 4-layer stack: Top = +5V pour, Route2/Route15 = signals, Bottom = GND pour
    def pour(layer):
        m = 0.5
        v = "".join('<vertex x="%s" y="%s"/>\n' % (f(x), f(y)) for x, y in
                    ((m, m), (BOARD_W - m, m), (BOARD_W - m, BOARD_H - m), (m, BOARD_H - m)))
        return ('<polygon width="0.3048" layer="%d" isolate="0.3048" thermals="yes" orphans="no" rank="1">\n'
                '%s</polygon>\n' % (layer, v))
    POUR = {"+5V": pour(1), "GND": pour(16)}
    sigs = "".join('<signal name="%s">\n%s%s</signal>\n' % (escape(n), "".join(
        '<contactref element="%s" pad="%s"/>\n' % (e, pd) for e, pd in sorted(c)), POUR.get(n, ""))
        for n, c in sorted(sig.items()))
    rules = ('<designrules name="echo65-4layer">\n<description>4 layers: Top +5V pour, Route2 and '
             'Route15 signals, Bottom GND pour</description>\n'
             '<param name="layerSetup" value="(1*(2*15)*16)"/>\n<param name="mdWireWire" value="8mil"/>\n<param name="mdWirePad" value="8mil"/>\n<param name="mdWireVia" value="8mil"/>\n<param name="mdPadPad" value="8mil"/>\n<param name="mdPadVia" value="8mil"/>\n<param name="mdViaVia" value="8mil"/>\n<param name="mdCopperDimension" value="0.5mm"/>\n<param name="mdDrill" value="0.25mm"/>\n<param name="msWidth" value="8mil"/>\n<param name="msDrill" value="0.4mm"/>\n<param name="rlMinViaOuter" value="0.2mm"/>\n<param name="rlMinViaInner" value="0.2mm"/>\n</designrules>\n')
    layers = "".join('<layer number="%d" name="%s" color="%d" fill="1" visible="yes" active="yes"/>\n'
                     % l for l in LAYERS)
    doc = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE eagle SYSTEM "eagle.dtd">\n'
           '<eagle version="7.7.0">\n<drawing>\n<settings>\n<setting alwaysvectorfont="no"/>\n'
           '<setting verticaltext="up"/>\n</settings>\n'
           '<grid distance="0.05" unitdist="inch" unit="inch" style="lines" multiple="1" display="no" '
           'altdistance="0.025" altunitdist="inch" altunit="inch"/>\n<layers>\n%s</layers>\n'
           '<board>\n<plain>\n%s</plain>\n<libraries>\n%s</libraries>\n<attributes>\n</attributes>\n'
           '<variantdefs>\n</variantdefs>\n<classes>\n<class number="0" name="default" width="0" drill="0">\n'
           '</class>\n</classes>\n%s<elements>\n%s</elements>\n<signals>\n%s</signals>\n</board>\n'
           '</drawing>\n</eagle>\n' % (layers, outline, lib, rules, elems, sigs))
    open(path, "w").write(doc)

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    write_sch(os.path.join(here, "serial8.sch"))
    write_brd(os.path.join(here, "serial8.brd"))
    write_pins(os.path.join(here, "s8glue65_pins.tcl"))
    write_netlist(os.path.join(here, "netlist.txt"))
    write_bom(os.path.join(here, "bom.csv"))
    print("parts: %d, sheets: %d" % (len(parts), len(sheet_titles)))
