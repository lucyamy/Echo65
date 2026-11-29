// ============================================================================
// s8glue.v - glue logic for an 8-port ISA serial card (8 x TL16C750)
// Target   : EPM7128S (uses ~30 macrocells; an EPM7064S also fits)
//
// I/O map (128-byte block, base = J[2:0] * 0x80, e.g. J=5 -> 0x280):
//   BASE+0x00..0x07  UART 0      ...   BASE+0x38..0x3F  UART 7
//   BASE+0x40  R   interrupt status, bit n = UART n wants service
//                  (INTRPT high AND its OUT2 enabled, as on a PC COM port)
//   BASE+0x41  R/W IRQ select [2:0]: 0 off, 1 IRQ3, 2 IRQ4, 3 IRQ5,
//                  4 IRQ7, 5 IRQ2/9
// ISA interrupts are edge-triggered, so the IRQ output is forced low while
// the status register is being read. If any UART is still pending after
// that read, a fresh rising edge reaches the PIC. A driver ISR should read
// BASE+0x40, service every set bit, and repeat until it reads 0.
// ============================================================================
module s8glue (
    // ISA bus
    input  wire [9:0] sa,
    input  wire       aen,
    input  wire       ior_n,
    input  wire       iow_n,
    input  wire       resetdrv,
    output wire       irq3, irq4, irq5, irq7, irq2,
    // local (buffered) data bus, shared with the UARTs
    inout  wire [7:0] ld,
    // 74ACT245 between ISA SD[7:0] (A side) and local bus (B side)
    output wire       buf_oe_n,
    output wire       buf_dir,      // 1 = A->B (ISA to card), 0 = card to ISA
    // UARTs
    output wire [7:0] cs_n,         // to each UART's /CS2
    input  wire [7:0] intrpt,       // UART INTRPT (active high)
    input  wire [7:0] out2_n,       // UART /OUT2 (low = interrupts enabled)
    // base address jumpers (closed = 0 with pull-ups, so invert on board
    // or pick the encoding you like; here J is read directly)
    input  wire [2:0] jbase
);
    wire card  = ~aen & (sa[9:7] == jbase);
    wire uarts = card & ~sa[6];
    wire isr   = card & (sa[6:0] == 7'h40);
    wire ctl   = card & (sa[6:0] == 7'h41);
    wire mine  = uarts | isr | ctl;
    wire rd    = ~ior_n;

    // chip selects: address decode only; the UARTs see /IOR, /IOW directly
    genvar i;
    generate for (i = 0; i < 8; i = i + 1) begin : g_cs
        assign cs_n[i] = ~(uarts & (sa[5:3] == i));
    end endgenerate

    // Data buffer: on for the whole time our address is on the bus, not just
    // the strobe, so write data is still on the local bus when the UARTs and
    // this CPLD latch it on the rising edge of /IOW. Points at ISA only
    // while we are being read.
    assign buf_oe_n = ~mine;
    assign buf_dir  = ~rd;

    // IRQ select register, written on the trailing edge of /IOW
    reg [2:0] irqsel;
    always @(posedge iow_n or posedge resetdrv)
        if (resetdrv)  irqsel <= 3'd0;
        else if (ctl)  irqsel <= ld[2:0];

    wire [7:0] pend = intrpt & ~out2_n;
    wire       irq  = (|pend) & ~(isr & rd);       // re-arm on status read

    assign irq3 = (irqsel == 3'd1) ? irq : 1'bz;
    assign irq4 = (irqsel == 3'd2) ? irq : 1'bz;
    assign irq5 = (irqsel == 3'd3) ? irq : 1'bz;
    assign irq7 = (irqsel == 3'd4) ? irq : 1'bz;
    assign irq2 = (irqsel == 3'd5) ? irq : 1'bz;

    assign ld = (isr & rd) ? pend :
                (ctl & rd) ? {5'b0, irqsel} : 8'bzzzzzzzz;
endmodule
