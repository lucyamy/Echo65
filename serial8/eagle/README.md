# Eagle 7.7 schematic and board for the 4-port serial card

| File | What it is |
|---|---|
| `serial8.sch` | The schematic, 4 sheets. Open it in Eagle 7.7. All symbols and footprints are inside it (library `echo65`), so no other library is needed. |
| `serial8.brd` | The board: 102.87 x 100.33 mm, 4 layers, +5V and GND pours, every part placed, and **all signals routed** on the inner layers. |
| `route_board.py` | The autorouter that routed it (inner layers only). |
| `drc_board.py` | Exact design-rule and connectivity check of the routed board. |
| `gen_eagle.py` | Generates all the files here. Edit its tables and re-run `python3 gen_eagle.py`. |
| `check_sch.py` | Re-reads `serial8.sch` and checks it (see below). |
| `check_brd.py` | Re-reads `serial8.brd` and checks it against the schematic (see below). |
| `s8glue65_pins.tcl` | Quartus II pin assignments for the CPLD, matching the schematic. In Quartus: Tools > Tcl Scripts. |
| `netlist.txt` | Every net with its part.pad connections. |
| `bom.csv` | Parts list, including sockets and cables. |

(The folder is still called `serial8` from when the card had 8 ports.)

## Opening the board
1. Open `serial8.sch`, then `serial8.brd`. They are generated together, so Eagle should find them
   consistent, and forward/back annotation works.
2. Click **RATSNEST**. This fills the +5V and GND pours, and should report **no airwires left**:
   every signal is already routed.
3. Run Eagle's **DRC**. The board carries matching design rules (below), so it should be clean. If
   you load your own `.dru` instead, keep at least these values.
4. If you reroute anything, keep tracks to the inner layers: in the autorouter dialog, set Top and
   Bottom to **N/A**.

## Routing
* 120 signal nets, all on the inner layers: about 4000 track segments and 168 vias.
* Tracks 0.2032 mm (8 mil), clearance 0.2032 mm (8 mil), vias 0.4 mm drill / 0.8 mm pad, copper at
  least 0.5 mm from the board edge.
* Power needs no tracks: every +5V pin joins the Top pour and every GND pin joins the Bottom pour.
* Routed by `route_board.py`, a grid router (0.25 mm grid) with rip-up and reroute. Its tracks
  stair-step on the grid. They are electrically fine, but you may want to tidy the longer runs in
  Eagle before ordering.
* Checked by `drc_board.py`, which measures real distances, not grid cells: smallest clearance
  0.204 mm, all nets connected with strict end-point joins, no dangling ends, no tracks on the
  pour layers.

To regenerate everything from scratch:

```
python3 gen_eagle.py && python3 route_board.py && python3 drc_board.py
python3 check_sch.py && python3 check_brd.py
```

Routing takes about 8 minutes.

## Layer stack (4 layers)
| Layer | Eagle name | Use |
|---|---|---|
| 1 | Top | +5V pour over the whole board (component side) |
| 2 | Route2 | signals |
| 15 | Route15 | signals |
| 16 | Bottom | GND pour over the whole board |

The board's design rules set `layerSetup = (1*(2*15)*16)`, 8 mil minimum width and clearances,
0.4 mm minimum drill, 0.5 mm copper-to-edge and 0.2 mm via annular ring, to match the routing. All parts are through-hole, so every +5V
and GND pin joins its pour through a thermal relief, and no power tracks are needed. If Eagle
reports problems with the design rules, load your usual `.dru` file and set Layers to
`(1*(2*15)*16)`.

## Sheets
1. Bus connector J1, card CPLD U5 (JTAG disabled), data buffer U6, pull-ups R2-R3
2. Oscillator X1, clock buffer U7 and R1, decoupling capacitors C1-C15, bulk C32-C33
3. UARTs U1-U4
4. RS-232 transceivers U8-U11 (MAX3232), port headers J3-J6, charge-pump capacitors C16-C31

Nets are joined by **name labels**, not drawn wires. Two labels with the same name are the same net,
on any sheet.

## Board placement
* J1 (2x40 right-angle) runs along the **top** 102.87 mm edge, with its body facing the edge.
* The CPLD sits top-left, under J1. The data buffer, clock buffer, oscillator, resistors and bulk
  capacitors are to its right.
* The four UARTs are in a row across the middle. Each port has a column below its UART: MAX3232,
  then the 2x3 header at the bottom edge with its four pump capacitors either side.
* There is no JTAG header: JTAG is disabled and the CPLD is programmed in a socket programmer.
* **Every 100 nF decoupling capacitor sits inside its chip's socket:** one in the middle of each
  PLCC and DIP socket, four inside the CPLD socket. Use **open-frame / open-centre sockets** and small,
  low-profile 0.2 in capacitors that fit under the chip. Fit the capacitors before the sockets.

This is a first placement, meant to be adjusted while routing.

## What the checkers verify
`check_sch.py`:
* Every wire starts exactly on its pin, on every sheet.
* Every symbol pin maps to exactly one footprint pad, and no pad is used twice.
* No two pads in any footprint are closer than 2.2 mm.
* Each UART's 44 pads go to the nets in the `DESIGN.md` wiring table (checked against the TI datasheet).
* For every port, TXD, RXD, RTS and CTS run unbroken from the UART through the MAX3232 to the right
  header pins.
* The JTAG pins are unconnected and the Quartus file turns JTAG off.
* The CPLD pins match `s8glue65_pins.tcl`, and that file covers exactly the ports of `../s8glue65.v`.
* No net has only one connection.

`check_brd.py`:
* The board's parts, packages, values and connections exactly match the schematic.
* The layer setup is `(1*(2*15)*16)`, with a +5V pour on Top and a GND pour on Bottom.
* J1 is on the top edge and no JTAG parts remain.
* Every pad is on the board, at least 0.5 mm from the edge.
* Every pair of pads, across all parts, has at least 0.4 mm of copper gap.
* No two part bodies overlap, except each decoupling capacitor inside its own socket.
* Each decoupling capacitor really is inside its socket.

## Check before making a board
1. **J1 bus pinout is provisional.** Edit `BUS_PINOUT` in `gen_eagle.py` when it's final, then
   regenerate.
2. **PLCC socket footprints** (`PLCC44-TH`, `PLCC84-TH`) assume the usual through-hole pattern: posts
   on a 0.1 in grid in two staggered square rings, 0.6/0.8 in across for 44 pins and 1.1/1.3 in for
   84 pins, 0.9 mm drills. Compare them with the drawing for the socket you buy, and change
   `PLCC_RINGS` / `PLCC_DRILL` if needed. Also check that its open centre is big enough for the
   capacitors.
3. **MAX3232 capacitor values:** 0.1 µF for C1 and 0.47 µF for C2 and the V+/V- reservoirs. These
   are the maker's values for a 3.0-5.5 V supply, as I remember them; check them against the
   datasheet. A MAX232A or MAX202 is a pin-for-pin substitute: slower (about 120-200 kbps instead
   of 250 kbps), but fine with these caps. A plain MAX232 needs 1 µF caps.
4. **EPM7128SLC84 power, JTAG and dedicated-input pins** are from memory: VCC 3, 13, 26, 38, 43,
   53, 66, 78; GND 7, 19, 32, 42, 47, 59, 72, 82; JTAG 14, 23, 62, 71 (left unconnected); dedicated
   inputs 1, 2, 83, 84. Check them against the Altera MAX 7000S datasheet.
5. **Quartus JTAG setting:** `s8glue65_pins.tcl` turns JTAG off with
   `MAX7000_ENABLE_JTAG_BST_SUPPORT OFF`. If your Quartus version doesn't recognise that name, use
   Assignments > Device > Device and Pin Options and untick "Enable JTAG BST support".
6. Eagle's ERC may warn that power pins connect to nets without supply symbols (`+5V` and `GND` are
   plain named nets). That is expected.

## Port headers J3-J6
One 2x3 pin header (0.1 in) per port:

| Header pin | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Signal | RXD (in) | RTS (out) | TXD (out) | CTS (in) | GND | GND |
| DB9 male pin (PC-style DTE) | 2 | 7 | 3 | 8 | 5 | 5 (or leave unconnected) |

The card is wired like a PC serial port (DTE). To connect it to another PC-style port, use a
null-modem cable or adapter (TXD to RXD and RTS to CTS, both ways).

On each UART, /DSR and /DCD are tied low (always "on") and /RI is tied high (never ringing), so
software that checks them behaves sensibly.
