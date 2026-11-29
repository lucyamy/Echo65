# 4-port serial card for a 65C02 system: 4 x TL16C750

A plug-in card for an 8-bit 65C02 bus. It has four RS-232 ports (TXD, RXD, RTS, CTS) and one CPLD that produces /RD, /WR
and the chip selects.

UART pin numbers, polarities, timing and register bits are checked against the TL16C750 datasheet
(TI SLLS191C, Dec 1997). 65C02 timing figures are the WDC W65C02S 5 V values as I remember them;
**check them against your CPU's own datasheet and speed grade.** The older ISA version of this card
is in `isa/`.

## Block diagram

```
65C02 D7-D0 <──> U6 74ACT245 <──> local data bus LD7-LD0 ──┬── U1..U4 D0-D7
                    ^ /OE, DIR                             └── U5 CPLD (status register)
65C02 A15-A0, R/W, PHI2, /RES ──> U5 CPLD ──┬─ /RD, /WR ───────> U1..U4 /RD1, /WR1
                                            ├─ LA2-LA0 ────────> U1..U4 A2-A0
                                            ├─ /CS3-/CS0 ──────> U1..U4 /CS2
                                            ├─ MR ─────────────> U1..U4 MR
                                            ├─ /IRQ (open-drain) to 65C02 /IRQ
                                            └─ RDY  (open-drain) to 65C02 RDY
U1..U4 INTRPT, /OUT2 ───────────> U5 CPLD
14.7456 MHz osc X1 ──> U7 74ACT244 (1 gate) ──> R1 33R ──> U1..U4 XIN
U1..U4 TXD/RXD/RTS/CTS <──> U8..U11 MAX3232 <──> J3..J6 2x3 headers ──> cables to DB9M
```

## Memory map (128 bytes; base set by the `BASE` parameter, default $C000)

| Address | Read | Write |
|---|---|---|
| BASE+$00-$07 | UART 0 registers | UART 0 registers |
| ... | ... | ... |
| BASE+$18-$1F | UART 3 | UART 3 |
| BASE+$20-$3F | (unused: no UART, no wait states) | |
| BASE+$40 | Interrupt status: bit n = UART n pending (bits 0-3; 4-7 read 0) | - |
| BASE+$41-$7F | (unused, nothing responds) | |

`BASE` is the A15-A7 value in `s8glue65.v` ($180 means $C000). Change it and reprogram the CPLD to
move the card. Your system's own address decoder must leave this range free.

A UART only counts as pending when its MCR OUT2 bit is set. That gives each port its own interrupt
enable, as on a PC.

## The CPLD's job (`s8glue65.v`)

Your system runs PHI2 at 1, 2, 4, 8 or 16 MHz, and RDY is on the bus. The card adds **2 wait states
to every card access** (parameter `WAITS = 2`). That meets the TL16C750's timing at every switch
setting, so the CPLD doesn't need to know the clock speed.

How one access runs (each cycle = PHI2 low, then PHI2 high):

| Cycle | RDY | What happens |
|---|---|---|
| c1 | low | address decoded; at PHI2 fall, /CS, A2-A0 and R/W are registered |
| c2 | low | at PHI2 rise the /RD or /WR strobe starts, half a cycle after /CS |
| c3 | high | the CPU completes the cycle; at PHI2 fall it takes read data and the strobe ends |

* /CS and A2-A0 are re-registered at every PHI2 fall, so they stay valid for a full cycle after the
  strobe ends.
* **Strobes are glitch-free.** Each one is the XOR of a flip-flop toggled on PHI2 rise and one
  toggled on PHI2 fall, so only one input ever changes at a time. An earlier draft ANDed PHI2 with
  the registered decode. Simulation showed that could fire a short spurious /RD at the previous
  cycle's UART and silently pop a byte from its FIFO.
* **CPU:** needs a **W65C02S**. It honours RDY on write cycles; the Rockwell R65C02 does not. RDY
  needs a pull-up (3.3k) if your bus doesn't already have one.
* **/IRQ** is pulled low while any UART is pending and floats otherwise. It wire-ORs onto the 65C02's
  level-triggered /IRQ, so no interrupt is lost.
* **MR** = inverted /RES.
* **Data buffer:** for writes it is on from the end of c1 until a cycle after /WR ends. For reads it
  drives the CPU bus only during PHI2-high of c3.
* **Cost:** a card access takes 3 cycles instead of 1. At 16 MHz that's 187 ns.

## Timing (5 V; EPM7128S-7, about 7.5 ns per path; 74ACT245 up to about 7 ns)

T = PHI2 period. Times are measured from the end of c1.

| TL16C750 requirement | This design | At 16 MHz (T = 62.5 ns) |
|---|---|---|
| /CS, A valid 7 ns before strobe | T/2 | 31 ns ✔ |
| Strobe width 40 ns | 1.5 T | 94 ns ✔ |
| /CS, A hold 10 ns (write), 20 ns (read) after strobe | T | 62 ns ✔ |
| Read data valid 45 ns after /RD falls; CPU needs it 10 ns before PHI2 falls | T/2 + 7.5 + 45 + 7 must be at most 2T - 10, so T of 46 ns or more | 16 ns spare ✔ (works up to about 21 MHz) |
| RDY valid 10 ns before PHI2 falls (W65C02S setup) | address valid 30 ns into the cycle + 7.5 ns decode | 15 ns spare ✔ |
| Read/write cycle 87 ns | strobes at least 3 cycles apart | 187 ns ✔ |
| Write data setup 15 ns / hold 5 ns at /WR rise | see note | see note |

**Write data note.** The W65C02S guarantees write data only from about 25 ns after PHI2 rises until
10 ns after it falls. At 16 MHz that window is about 16 ns wide, which is close to the UART's whole
15 + 5 ns setup-and-hold need. (No placement of /WR inside one cycle can fully meet it; your system's
RAM has the same squeeze.) What saves it here: during the stalled cycles the CPU writes **the same
byte** in c1, c2 and c3. Between those, nothing else drives the data bus, so the bus holds the value.
The 245 is on throughout, so the UART sees stable data from c1 until after /WR ends.
* At 8 MHz and below, the c3 window alone meets the 15 ns setup.
* At every speed the hold is about 4 ns on paper, using the CPLD's *maximum* delay. Real hold is
  longer.

If anything else drives your data bus during PHI2-low (DMA, video), tell me and I'll latch the write
data inside the CPLD. That costs 8 pins, which can come from using your system's card-select line in
place of A15-A7.

**Your CPU at 16 MHz.** The W65C02S is rated to 14 MHz, so its timing figures at 16 MHz aren't
guaranteed. The table uses its 14 MHz numbers.

**Speed setting (`WAITS`).** `WAITS = 2` covers all your settings. `WAITS = 1` works up to about
7 MHz. If you ever want 1 wait state at low speeds, the speed switch could be wired to a CPLD pin;
it isn't needed.

**Software speed switching.** Your system's clock CPLD changes PHI2 under software control. The card
needs no change for this. It measures nothing in nanoseconds: every step is tied to a PHI2 edge, and
the timing table only assumes that **no PHI2 high or low phase is shorter than 31 ns**, the length of
a 16 MHz half-cycle. So a speed change can happen anywhere, even in the middle of a card access: a
longer phase only adds margin. The one thing to rule out is a runt (short) PHI2 pulse at the moment
of switching. That would upset the 65C02 as well, so your clock CPLD probably already switches only
at a safe point in the cycle. The UART baud rates come from the card's own oscillator, so they don't
change when PHI2 does.

**FIFO read spacing.** In FIFO mode the TL16C750 needs at least 425 ns between a receive-FIFO read and
the next LSR/IIR read. At 16 MHz that is 7 CPU cycles, and a card read alone takes 6 (LDA abs plus
2 waits). A normal receive loop (read data, store it, update the index, branch back) is longer than
that, but don't read LSR immediately after RBR.

## Parts list

| Ref | Part | Notes |
|---|---|---|
| U1-U4 | TL16C750FN in through-hole PLCC-44 sockets (open centre) | not the TL16C750**E**, which has a different pinout |
| U5 | EPM7128SLC84-7 in a through-hole PLCC-84 socket (open centre) | 18 flip-flops, 49 I/O pins (an EPM7064S also fits); **VCCIO = 5 V** |
| U6 | 74ACT245 (DIP-20, socketed) | data buffer; A = 65C02 bus, B = local bus |
| U7 | 74ACT244 (DIP-20, socketed) | clock buffer (1 gate drives all 4 UARTs); unused inputs tied to GND |
| U8-U11 | MAX3232CPE (DIP-16, socketed) | 2 drivers / 2 receivers per port (TXD, RTS out; RXD, CTS in), 5 V, 250 kbps. MAX232A/MAX202 are pin-compatible but slower |
| X1 | 14.7456 MHz 5 V CMOS oscillator | up to 921.6 kbaud. UART max 16 MHz at 5 V; a 16 MHz can gives exactly 1 Mbaud |
| J1 | 2x40 right-angle pin header (101.6 mm) | bus connector on the top 102.87 mm edge (pinout provisional) |
| J3-J6 | 2x3 pin headers | one per port: 1 RXD, 2 RTS, 3 TXD, 4 CTS, 5 and 6 GND |
| R1 | 33 Ω | clock series resistor |
| R2, R3 | 3.3k | /IRQ and RDY pull-ups, only if your system doesn't already have them |
| C | 100 nF per IC, **inside each chip's socket** (4 inside the CPLD socket); 2 x 10 µF bulk; per MAX3232: 0.1 µF (C1) and 3 x 0.47 µF pump caps | Use open-frame/open-centre sockets and small, low-profile caps that fit under the chip |

## CPLD programming (no JTAG)
JTAG is turned off in the CPLD (`MAX7000_ENABLE_JTAG_BST_SUPPORT OFF` in `eagle/s8glue65_pins.tcl`),
and the board has no JTAG header. Program the EPM7128S in a device programmer with a PLCC-84
adapter, then fit it in its socket. Note that a MAX 7000S chip programmed with JTAG disabled can't
later be reprogrammed through JTAG, only in a programmer, which suits a socketed chip.

## Board
* 102.87 x 100.33 mm, **4 layers**: Top = +5V pour, two inner layers (Route2, Route15) for signals,
  Bottom = GND pour. All parts are through-hole, so power and ground pins connect straight to the
  pours through thermal reliefs and need no routing.
* J1 runs along the **top** edge; the port headers J3-J6 are on the bottom edge.
* All signals are routed on the inner layers: 8 mil tracks and clearances, 0.4/0.8 mm vias. An exact
  design-rule check passes.
* Eagle files, placement and checks: `eagle/README.md`.

## Logic levels: important
At 5 V the TL16C750 inputs need **at least 3.5 V for a high** (0.7 x VCC). Every UART input here is
driven by a CMOS-output part: the CPLD at VCCIO = 5 V (check its VOH in the datasheet), the 74ACT245/244,
and the MAX3232 receivers (about 4.4 V). Don't use LS-TTL parts between the 65C02 bus and the UARTs.

## Wiring, per UART n (n = 0..3), PLCC-44 (FN) pins

| Pin | Signal | Connect to |
|---|---|---|
| 2-9 | D0-D7 | LD0-LD7 |
| 10 | RCLK | its own /BAUDOUT (pin 17) |
| 11 | SIN | MAX3232 n, R1OUT (RXD) |
| 13 | SOUT | MAX3232 n, T1IN (TXD) |
| 14, 15 | CS0, CS1 | +5 V |
| 16 | /CS2 | U5 `cs_n[n]` |
| 17 | /BAUDOUT | pin 10 |
| 18 | XIN | clock, from U7 through R1 (33 Ω) |
| 19 | XOUT | no connection |
| 20 | /WR1 | U5 `wr_n` |
| 21 | WR2 | GND |
| 22 | VSS | GND |
| 24 | /RD1 | U5 `rd_n` |
| 25 | RD2 | GND |
| 26 | DDIS | no connection |
| 27 | /TXRDY | no connection |
| 28 | /ADS | GND |
| 29, 30, 31 | A2, A1, A0 | U5 `la[2]`, `la[1]`, `la[0]` |
| 32 | /RXRDY | no connection |
| 33 | INTRPT | U5 `intrpt[n]` |
| 35 | /OUT2 | U5 `out2_n[n]` |
| 36 | /RTS | MAX3232 n, T2IN (RTS) |
| 37 | /DTR | no connection |
| 38 | /OUT1 | no connection |
| 39 | MR | U5 `mr` |
| 40 | /CTS | MAX3232 n, R2OUT (CTS) |
| 41, 42 | /DSR, /DCD | GND (always on; unused) |
| 43 | /RI | +5 V (never ringing; unused) |
| 44 | VCC | +5 V |
| 1, 12, 23, 34 | NC | |

This matches TI's reference connection (datasheet Fig. 20).

## CPLD U5 connections

| Signal | Dir | Connect to |
|---|---|---|
| `a[15:0]` | in | 65C02 A15-A0 |
| `rw`, `res_n` | in | 65C02 R/W, /RES |
| `phi2` | in | 65C02 PHI2, **on a global clock pin** |
| `irq_n` | out (low or Z) | 65C02 /IRQ |
| `rdy` | out (low or Z) | 65C02 RDY |
| `ld[7:0]` | in/out | local data bus |
| `buf_oe_n`, `buf_dir` | out | U6 /OE (pin 19), DIR (pin 1) |
| `la[2:0]`, `rd_n`, `wr_n`, `mr` | out | all 4 UARTs |
| `cs_n[3:0]` | out | UART n /CS2 |
| `intrpt[3:0]`, `out2_n[3:0]` | in | UART n INTRPT, /OUT2 |

That is 49 pins. JTAG is disabled, so all 64 I/O pins are usable; pins 14, 23, 62 and 71 (the JTAG pins) are left free. The exact pin numbers are in `eagle/s8glue65_pins.tcl`, generated with the schematic. If you're short of pins,
`a[15:7]` can be replaced by a single card-select line from your system decoder.

## Serial connectors
One 2x3 header per port (J3-J6). Only RXD, TXD, RTS and CTS are used.

| Header pin | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Signal | RXD (in) | RTS (out) | TXD (out) | CTS (in) | GND | GND |
| DB9 male pin (PC-style DTE) | 2 | 7 | 3 | 8 | 5 | 5 (or leave unconnected) |

The card is wired like a PC serial port (DTE). To connect it to another PC-style port, use a null-modem
cable or adapter (TXD to RXD and RTS to CTS, both ways).

The Eagle 7.7 schematic, footprints, parts list and matching Quartus pin assignments are in `eagle/`.

## Software

Set up each UART n at `U = BASE + 8*n`:

```
LCR = $80                  ; DLAB = 1
DLL = 16, DLM = 0          ; 14.7456 MHz / 16 / 16 = 57600 baud (divisor 1 = 921600)
FCR = $A1                  ; FIFO on + 64-byte mode (bit 5 needs DLAB = 1), trigger 32
LCR = $03                  ; 8N1, DLAB = 0
MCR = $2A                  ; RTS, OUT2 (interrupt enable), AFE (auto RTS/CTS)
IER = $01                  ; receive-data interrupt (add $02 for transmit)
```

Interrupt handler:

```
IRQ:    PHA
        PHX
        PHY
NEXT:   LDA STATUS          ; BASE+$40
        BEQ DONE            ; nothing pending on this card
        LDX #0              ; find the lowest set bit -> X = port number
FIND:   LSR
        BCS GOT
        INX
        BRA FIND
GOT:    JSR SERVICE         ; read that UART's IIR, empty RX FIFO / refill TX FIFO
        BRA NEXT            ; repeat until the card reads 0
DONE:   PLY
        PLX
        PLA
        RTI
```

Because /IRQ is level-triggered and wired-OR, the handler can return as soon as the card reads 0.
Any UART that becomes pending later just pulls /IRQ low again.
