# 8-port ISA serial card: 8 x TL16C750

An 8-bit ISA card with eight RS-232 ports, a shared interrupt and one CPLD for the glue logic.

Pin numbers, polarities, timing and register bits are checked against the TL16C750 datasheet
(TI SLLS191C, Dec 1997): FN pinout p.2, terminal functions pp.4-5, operating conditions p.8, timing
p.10, TI's reference CPU connection Fig. 20 p.21, registers pp.23-24. Do not substitute the
TL16C750**E**, which has a different pinout.

## Block diagram

```
ISA SD[7:0] <──> U10 74ACT245 <──> local data bus LD[7:0] ──┬── U1..U8 D0-D7
                    ^ OE, DIR                               └── U9 CPLD (status/IRQ regs)
ISA SA[9:0], AEN ─────────────────> U9 CPLD ── /CS[7:0] ──> U1..U8 /CS2
ISA SA[2:0], /IOR, /IOW, RESETDRV ─> U11 74ACT244 ─> U1..U8 A2-A0, /RD, /WR, MR
14.7456 MHz osc X1 ───────────────> U11 (2 spare gates) ─> U1..U8 XIN
U1..U8 INTRPT, /OUT2 ─────────────> U9 CPLD ──> one of IRQ3/4/5/7/2(9)
U1..U8 serial pins <──> U12..U19 MAX3243 <──> J1 DB-78 ──> octopus cable to 8 x DB9M
```

## I/O map (128 bytes, base = jumpers x 0x80; default 0x280)

| Address | Read | Write |
|---|---|---|
| BASE+0x00-0x07 | UART 0 (COM-style registers) | UART 0 |
| ... | ... | ... |
| BASE+0x38-0x3F | UART 7 | UART 7 |
| BASE+0x40 | Interrupt status: bit n = UART n pending | - |
| BASE+0x41 | IRQ select | IRQ select: 0 off, 1 IRQ3, 2 IRQ4, 3 IRQ5, 4 IRQ7, 5 IRQ2/9 |

A UART's interrupt counts only when its MCR OUT2 bit is set, as on a standard PC COM port, so
standard drivers behave normally.

## Parts list

| Ref | Part | Notes |
|---|---|---|
| U1-U8 | TL16C750FN (PLCC-44, socketed) | UART, 64-byte FIFOs, auto RTS/CTS |
| U9 | EPM7128SLC84 (PLCC-84) | glue logic, `s8glue.v`; uses about 30 macrocells |
| U10 | 74ACT245 | ISA data buffer |
| U11 | 74ACT244 | buffers SA0-2, /IOR, /IOW, RESETDRV to 8 UARTs; 2 gates for the clock |
| U12-U19 | MAX3243 (3 drivers / 5 receivers) | RS-232, runs from 5 V; 250 kbps. For faster speeds use a 1 Mbps 3/5 part (e.g. MAX3245, check its data sheet) |
| X1 | 14.7456 MHz 5 V CMOS oscillator can | max 921.6 kbaud. The data sheet allows up to 16 MHz at 5 V (14 MHz at 3.3 V); 16 MHz gives exactly 1 Mbaud |
| J1 | DB-78 female, bracket mount | 9 pins per port |
| J2 | 10-pin JTAG header | CPLD programming (Altera ByteBlaster) |
| JP1-JP3 | jumpers + 10k pull-ups | base address bits SA9-SA7 |
| R1, R2 | 33 Ω | series resistors on the two clock outputs |
| C | 100 nF per IC, 10 µF bulk x2; MAX3243 pump caps per its data sheet (0.1 µF at 5 V) | |

## Wiring, per UART n (n = 0..7), PLCC-44 (FN) pins

| Pin | Signal | Connect to |
|---|---|---|
| 2-9 | D0-D7 | LD0-LD7 |
| 10 | RCLK | its own BAUDOUT (pin 17) |
| 11 | SIN | MAX3243 n, receiver output (RX) |
| 13 | SOUT | MAX3243 n, driver input (TX) |
| 14, 15 | CS0, CS1 (active high) | +5 V |
| 16 | /CS2 (active low) | U9 `cs_n[n]` |
| 17 | /BAUDOUT | pin 10 |
| 18 | XIN | clock: UARTs 0-3 from U11 clock gate A via R1, UARTs 4-7 from gate B via R2 |
| 19 | XOUT | no connection |
| 20 | /WR1 (active-low write) | buffered /IOW |
| 21 | WR2 (active-high write) | GND |
| 22 | VSS | GND |
| 24 | /RD1 (active-low read) | buffered /IOR |
| 25 | RD2 (active-high read) | GND |
| 26 | DDIS | no connection |
| 27 | /TXRDY | no connection (no DMA) |
| 28 | /ADS | GND (address latch transparent) |
| 29, 30, 31 | A2, A1, A0 | buffered SA2, SA1, SA0 |
| 32 | /RXRDY | no connection |
| 33 | INTRPT | U9 `intrpt[n]` |
| 35 | /OUT2 | U9 `out2_n[n]` |
| 36 | /RTS | MAX3243 n, driver input |
| 37 | /DTR | MAX3243 n, driver input |
| 38 | /OUT1 | no connection |
| 39 | MR (reset, active high) | buffered RESETDRV |
| 40-43 | /CTS, /DSR, /DCD, /RI | MAX3243 n, receiver outputs |
| 44 | VCC | +5 V |
| 1, 12, 23, 34 | NC | |

This matches TI's Fig. 20: /RD1 and /WR1 from the CPU strobes; RD2, WR2 and /ADS tied low; CS0 and CS1
tied high. INTRPT (pin 33) is an ordinary always-driven output, active high.

### Logic levels: important
At 5 V the TL16C750 inputs are **CMOS level: high needs at least 0.7 x VCC = 3.5 V** (low at most 1 V).
TTL levels are only quoted for 3.3 V operation. So:
* Every UART input must be driven by a CMOS-output part. ISA signals reach the UARTs only through the
  74**ACT**245/244, whose outputs swing rail to rail. Don't use 74LS parts here.
* The CPLD /CS outputs: set the EPM7128S VCCIO pins to 5 V so its outputs give CMOS-level highs into
  these light loads. Check the CPLD data sheet's VOH figure.
* The MAX3243 receiver outputs swing to about VCC - 0.6 V, which meets 3.5 V.
* Use a 5 V CMOS-output oscillator (it is buffered by the 74ACT244 anyway).

## CPLD U9 connections (`s8glue.v`)

| Signal | Direction | Connect to |
|---|---|---|
| `sa[9:0]`, `aen`, `ior_n`, `iow_n`, `resetdrv` | in | ISA bus directly (1 load each) |
| `irq3, irq4, irq5, irq7, irq2` | out (tri-state) | ISA IRQ3, IRQ4, IRQ5, IRQ7, IRQ2/9 (B25, B24, B23, B21, B4) |
| `ld[7:0]` | in/out | local data bus |
| `buf_oe_n`, `buf_dir` | out | U10 /OE (pin 19), DIR (pin 1); A side = ISA SD, B side = LD |
| `cs_n[7:0]` | out | UART n /CS2 |
| `intrpt[7:0]`, `out2_n[7:0]` | in | UART n INTRPT, /OUT2 |
| `jbase[2:0]` | in | JP3-JP1 with 10k pull-ups. Default 0x280 = jbase 5 = 101 |

That is 57 I/O pins. The 84-pin CPLD has 64 usable I/O pins with JTAG enabled. Put `iow_n` on a global
clock pin if you can.

## ISA connector (8-bit slot, edge A/B)

| Signal | Pin |
|---|---|
| SD0-SD7 | A9-A2 (SD7 = A2, SD0 = A9) |
| SA0-SA9 | A31-A22 (SA0 = A31, SA9 = A22) |
| AEN | A11 |
| /IOR, /IOW | B14, B13 |
| RESETDRV | B2 |
| +5 V | B3, B29 |
| GND | B1, B10, B31 |

## Serial connector

Use 9 consecutive DB-78 pins per port: TX, RX, RTS, CTS, DTR, DSR, DCD, RI, GND. That uses 72 pins;
make the other 6 extra grounds. Wire the octopus cable to DB9 males in the standard PC pinout:
1 DCD, 2 RX, 3 TX, 4 DTR, 5 GND, 6 DSR, 7 RTS, 8 CTS, 9 RI.

## Interrupts and software

* ISA interrupts are edge-triggered and can't be shared between cards. All 8 UARTs share the one
  IRQ the card drives. The CPLD forces the IRQ line low while BASE+0x40 is being read, so if
  anything is still pending afterwards the PIC sees a new rising edge and no interrupt is lost.
* **Custom / DOS interrupt routine:** read BASE+0x40, service each UART whose bit is set (read IIR,
  then RX/TX/LSR/MSR as usual), repeat until it reads 0, then send EOI.
* **Linux:** configure each port with `setserial /dev/ttySn port 0x280+8n irq N uart 16750`. With
  shared-IRQ support (`CONFIG_SERIAL_8250_SHARE_IRQ`), the 8250 driver keeps polling every port on
  that IRQ until none is pending, which suits this card.
* **TL16C750 features** (data sheet pp.6, 23-24):
  * 64-byte FIFOs: set LCR bit 7 = 1, write FCR with bits 0 and 5 set, then clear LCR bit 7.
    Receive trigger levels in 64-byte mode are 1, 16, 32 or 56 bytes (FCR bits 7:6).
  * Auto RTS/CTS flow control: set MCR bit 5 (AFE) with the FIFOs enabled.
  * IIR bits 7:5 read 111 in 64-byte mode, so software can tell it found a '750.
  * In FIFO mode, leave at least 425 ns between a receive-FIFO read and the next IIR/LSR read.
    8-bit ISA I/O cycles (about 700 ns or more) already meet this.

## Bus timing check (5 V, data sheet p.10)

| Requirement | TL16C750 | This card |
|---|---|---|
| Read / write strobe width | 40 ns min | ISA 8-bit I/O strobe is several hundred ns |
| Write data setup before /WR1 rises | 15 ns | ISA data is valid long before /IOW ends |
| Write data hold after /WR1 rises | 5 ns | the 245 stays on while the address is held, so ISA's data hold carries through |
| Address hold after strobe | 10 ns (write), 20 ns (read) | address and strobes pass through the same 74ACT244, so ISA's address hold (about 25 ns or more) carries through |
| /CS hold after strobe | 10 ns | /CS changes only after the address does, plus the CPLD delay |
| Read data valid after /RD1 falls | 45 ns max | ISA allows far longer |

## Layout notes

* Keep the clock nets short: two star groups of 4 UARTs, each fed from its own 244 gate through a
  33 Ω series resistor.
* Put a 100 nF capacitor at every VCC pin and a ground pour on both sides. Place the MAX3243 chips
  next to the connector, with their charge-pump capacitors tight against them.
* ISA allows about 1 standard load per card on each signal. The 245 and 244 provide that; the CPLD
  is the only other load on SA/AEN/IOR/IOW.
