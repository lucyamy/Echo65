// ============================================================================
// s8glue65.v - card CPLD for a 4-port serial card (4 x TL16C750) on a
//              65C02 bus with PHI2 = 1, 2, 4, 8 or 16 MHz.
// Target EPM7128SLC84-7 (an EPM7064S also fits). VCCIO = 5 V.
//
// Generates /RD, /WR, the card select, the UART /CS2 lines, A2..A0 for the
// UARTs, the data-buffer controls, UART reset, a wired-OR /IRQ and RDY.
//
// Memory map: 128-byte block at BASE (A15..A7 match)
//   BASE+$00..$07 UART 0 ... BASE+$18..$1F UART 3 (NPORTS = 4)
//   BASE+$20..$3F unused (no UART answers)
//   BASE+$40      read: interrupt status, bit n = UART n pending
//                 (INTRPT high AND that UART's MCR OUT2 bit set)
//
// Every card access is stretched by WAITS cycles using RDY (needs a W65C02S,
// which honours RDY on writes; the Rockwell R65C02 does not).
// Cycles of one access (each cycle = PHI2 low, then PHI2 high):
//   c1      : RDY low. At its PHI2 fall the chip select, A2..A0 and R/W are
//             registered.
//   c2      : at PHI2 rise the strobe starts (half a cycle after /CS).
//   ...     : RDY low through cycle WAITS.
//   c(W+1)  : RDY high, the CPU completes. At PHI2 fall the strobe ends and
//             the CPU takes read data.
// /CS and A2..A0 are re-registered at every PHI2 fall, so they stay valid
// for a full cycle after the strobe ends.
// Strobes are the XOR of a flip-flop toggled on PHI2 rise (start) and one
// toggled on PHI2 fall (end), so they cannot glitch.
//
// WAITS = 2 covers every speed up to 16 MHz (and about 20 MHz).
// WAITS = 1 is enough up to about 7 MHz.
// ============================================================================
module s8glue65 #(
    parameter [8:0] BASE  = 9'h180,  // A15..A7 -> card at $C000-$C07F
    parameter       WAITS = 2,       // 1..3
    parameter       NPORTS = 4       // 1..8 UARTs fitted
)(
    // 65C02 bus
    input  wire [15:0] a,
    input  wire        rw,          // R/W: 1 = read
    input  wire        phi2,        // global clock pin
    input  wire        res_n,
    output wire        irq_n,       // low or Z (wired-OR)
    output wire        rdy,         // low or Z (wired-OR)
    // card local bus
    inout  wire [7:0]  ld,
    output wire        buf_oe_n,    // 74ACT245 /OE
    output wire        buf_dir,     // 74ACT245 DIR: 1 = A->B (CPU -> card)
    output reg  [2:0]  la,          // UART A2..A0
    output wire        rd_n,        // UART /RD1 (all 8)
    output wire        wr_n,        // UART /WR1 (all 8)
    output reg  [NPORTS-1:0] cs_n,  // UART /CS2
    output wire        mr,          // UART MR
    input  wire [NPORTS-1:0] intrpt,
    input  wire [NPORTS-1:0] out2_n
);
    // combinational decode (valid from about 40 ns into each cycle)
    wire hit    = (a[15:7] == BASE);
    wire hit_u  = hit & ~a[6] & (a[5:3] < NPORTS);
    wire hit_s  = hit & (a[6:0] == 7'h40);

    // ---------------- access sequencer (PHI2 fall) ---------------------------
    reg [1:0] cnt;                  // 0 idle, 1..WAITS
    reg       sel_u, sel_s, rw_q;   // registered decode of this access
    integer i;
    always @(negedge phi2 or negedge res_n)
        if (!res_n) begin
            cnt <= 2'd0; cs_n <= {NPORTS{1'b1}}; la <= 3'd0;
            sel_u <= 1'b0; sel_s <= 1'b0; rw_q <= 1'b1;
        end else begin
            for (i = 0; i < NPORTS; i = i + 1)
                cs_n[i] <= ~(hit_u & (a[5:3] == i));
            la    <= a[2:0];
            sel_u <= hit_u;
            sel_s <= hit_s;
            rw_q  <= rw;
            if (cnt == WAITS)            cnt <= 2'd0;      // access complete
            else if (cnt != 0)           cnt <= cnt + 1'b1;
            else if (hit_u | hit_s)      cnt <= 2'd1;      // end of c1
        end

    // RDY: low in cycles c1..cWAITS. Sampled by the CPU at PHI2 fall.
    assign rdy = ((hit_u | hit_s) && cnt != WAITS) ? 1'b0 : 1'bz;

    // ---------------- strobes ------------------------------------------------
    wire start = (cnt == 2'd1);          // PHI2 rise in c2
    wire stop  = (cnt == WAITS);         // PHI2 fall at the end of the access
    reg tp_r, tp_w, tp_s, tn_r, tn_w, tn_s;
    always @(posedge phi2 or negedge res_n)
        if (!res_n) begin tp_r <= 0; tp_w <= 0; tp_s <= 0; end
        else if (start) begin
            tp_r <= tp_r ^ (sel_u &  rw_q);
            tp_w <= tp_w ^ (sel_u & ~rw_q);
            tp_s <= tp_s ^ (sel_s &  rw_q);
        end
    always @(negedge phi2 or negedge res_n)
        if (!res_n) begin tn_r <= 0; tn_w <= 0; tn_s <= 0; end
        else if (stop) begin tn_r <= tp_r; tn_w <= tp_w; tn_s <= tp_s; end

    wire rd_on = tp_r ^ tn_r;
    wire wr_on = tp_w ^ tn_w;
    wire st_on = tp_s ^ tn_s;
    assign rd_n = ~rd_on;
    assign wr_n = ~wr_on;

    // ---------------- data buffer --------------------------------------------
    // Write: on from the end of c1 until a full cycle after /WR ends.
    // Read : drive the CPU bus only in PHI2-high of the final cycle.
    wire wr_buf = sel_u & ~rw_q;
    wire rd_buf = phi2 & stop & (rd_on | st_on);
    assign buf_oe_n = ~(wr_buf | rd_buf);
    assign buf_dir  = ~rw_q;

    // ---------------- interrupts and status ----------------------------------
    wire [7:0] pend = {{(8-NPORTS){1'b0}}, intrpt & ~out2_n};
    assign irq_n = (|pend) ? 1'b0 : 1'bz;
    assign ld    = st_on ? pend : 8'bzzzzzzzz;

    assign mr = ~res_n;
endmodule
