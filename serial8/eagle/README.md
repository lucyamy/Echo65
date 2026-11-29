# Eagle 7.7 schematic for the 8-port serial card

| File | What it is |
|---|---|
| `serial8.sch` | The schematic. Open it in Eagle 7.7. All symbols and footprints are inside it (library `echo65`), so no other library is needed. |
| `gen_eagle.py` | Generates `serial8.sch`, `s8glue65_pins.tcl`, `netlist.txt` and `bom.csv`. Edit its tables and re-run `python3 gen_eagle.py`. |
| `check_sch.py` | Re-reads `serial8.sch` and checks it (see below). Run it after every regeneration. |
| `s8glue65_pins.tcl` | Quartus II pin assignments for the CPLD, matching the schematic. In Quartus: Tools > Tcl Scripts. |
| `netlist.txt` | Every net with its part.pad connections, for checking by eye. |
| `bom.csv` | Parts list, including sockets and cables. |

## Sheets
1. Bus connector J1, card CPLD U9, data buffer U10, JTAG header J2, pull-ups
2. Oscillator X1, clock buffer U11, clock resistors, decoupling capacitors
3. UARTs U1-U4
4. UARTs U5-U8
5. RS-232 transceivers U12-U15 (MAX3232), port headers J3-J6, charge-pump capacitors
6. RS-232 transceivers U16-U19 (MAX3232), port headers J7-J10, charge-pump capacitors

Nets are joined by **name labels**, not drawn wires. Two labels with the same name are the same net,
on any sheet. Hover over or click a label in Eagle to highlight the whole net.

Everything is through-hole and socketed. Each port uses only TXD, RXD, RTS and CTS, so one
MAX3232 (DIP-16, 2 drivers + 2 receivers) per port is enough.

## What `check_sch.py` verifies
* Every wire starts exactly on its pin, on every sheet (732 connections).
* Every symbol pin maps to exactly one footprint pad, and no pad is used twice.
* No two pads in any footprint are closer than 2.2 mm (through-hole) or 1 mm (SMD).
* Each UART's 44 pads go to the nets in the `DESIGN.md` wiring table (checked against the TI
  datasheet).
* The CPLD pins in the schematic match `s8glue65_pins.tcl`, and that file covers exactly the ports
  of `../s8glue65.v`.
* For every port, TXD, RXD, RTS and CTS run unbroken from the UART through the MAX3232 to the
  right header pins.
* No net has only one connection.

## Check before making a board
1. **J1 bus pinout is provisional.** Edit `BUS_PINOUT` in `gen_eagle.py` when it's final, then
   regenerate.
2. **PLCC socket footprints** (`PLCC44-TH`, `PLCC84-TH`) assume the usual through-hole pattern: posts
   on a 0.1 in grid in two staggered square rings, 0.6/0.8 in across for 44 pins and 1.1/1.3 in for
   84 pins, 0.9 mm drills. Compare them with the drawing for the socket you buy, and change
   `PLCC_RINGS` / `PLCC_DRILL` if needed. Or swap in a library footprint with Eagle's REPLACE
   command; the connections are kept.
3. **MAX3232 capacitor values:** 0.1 µF for C1 and 0.47 µF for C2 and the V+/V- reservoirs.
   These are the maker's values for a 3.0-5.5 V supply, as I remember them; check them against
   the datasheet. The pinout is the classic MAX232 one. A MAX232A or MAX202 is a pin-for-pin
   substitute: slower (about 120-200 kbps instead of 250 kbps), but the 0.1/0.47 µF caps suit it.
   A plain MAX232 needs 1 µF caps.
4. **EPM7128SLC84 power, JTAG and dedicated-input pins** are from memory: VCC 3, 13, 26, 38, 43,
   53, 66, 78; GND 7, 19, 32, 42, 47, 59, 72, 82; TDI 14, TMS 23, TCK 62, TDO 71; dedicated inputs 1,
   2, 83, 84. Check them against the Altera MAX 7000S datasheet. If any differ, fix the lists at the
   top of `gen_eagle.py` and regenerate; the Quartus pin file is regenerated with it.
5. Eagle's ERC may warn that power pins are connected to nets without supply symbols (`+5V` and
   `GND` are plain named nets). That is expected.

## Port headers J3-J10
One 2x3 pin header (0.1 in) per port:

| Header pin | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Signal | RXD (in) | RTS (out) | TXD (out) | CTS (in) | GND | GND |
| DB9 male pin (PC-style DTE) | 2 | 7 | 3 | 8 | 5 | 5 (or leave unconnected) |

The card is wired like a PC serial port (DTE). To connect it to another PC-style port, use a null-modem
cable or adapter (TXD to RXD and RTS to CTS, both ways).

On each UART, /DSR and /DCD
are tied low (always "on") and /RI is tied high (never ringing), so software that checks them
behaves sensibly.
