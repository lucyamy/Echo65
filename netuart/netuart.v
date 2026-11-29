`timescale 1ns/1ps
// ============================================================================
// netuart.v  -  Fast 9-bit network serial port
// Target    : Altera MAX 7000S  EPM7128S  (~90 of 128 macrocells, estimated)
// Clock     : 16 MHz on GCLK1, async reset on GCLRn
//
// Frame     : start, D0..D7, A (9th bit, 1 = address frame), stop
// Baud      : 16 MHz / 2**OVS_LOG2
//               OVS_LOG2 = 3 -> 2 Mbaud (8x oversample)   <- default
//               OVS_LOG2 = 4 -> 1 Mbaud (16x oversample, more clock tolerance)
//               OVS_LOG2 = 2 -> 4 Mbaud (4x oversample, crystals on both ends)
//
// Two ways to use it:
//   RS-485 bus   : HALF_DUPLEX = 1. Wire rxd/txd/de/nre to a MAX485.
//                  Tie cts low, leave rts open.
//                  Address filter: an address frame matching my_addr, or 0xFF,
//                  selects this node; any other address deselects it.
//   Switched net : HALF_DUPLEX = 0. Wire txd/rxd/rts/cts to a netswitch port.
//                  Leave de/nre open. Run with PROMISC = 1 (the switch only
//                  delivers traffic meant for this host).
//
// Host bus (8-bit async, 8051/AVR/Z80 style strobes):
//   A1 A0   Read                    Write
//   0  0    RXDATA                  TXDATA  (send data frame,    9th bit = 0)
//   1  0    RXDATA                  TXADDR  (send address frame, 9th bit = 1)
//   x  1    STATUS                  CONTROL
//
//   STATUS : b0 RXRDY  b1 TXRDY  b2 RX9 (frame was an address)
//            b3 OVERRUN  b4 FRAMING  b5 SELECTED  b6 TXIDLE  b7 CTS
//   CONTROL: b0 PROMISC  b1 RXIE  b2 TXIE  b3 LOOPBACK  b4 RTS
//
//   Reading RXDATA clears RXRDY, OVERRUN and FRAMING.
//   nWR/nRD low time >= 150 ns, high time between accesses >= 150 ns.
//   Only write TXDATA/TXADDR when TXRDY = 1.
// ============================================================================
module netuart #(
    parameter OVS_LOG2    = 3,
    parameter HALF_DUPLEX = 1     // 1 = RS-485 bus, 0 = point-to-point to switch
)(
    input  wire       clk,        // 16 MHz
    input  wire       rst_n,      // active-low reset (GCLRn)

    // host processor bus
    inout  wire [7:0] d,
    input  wire [1:0] a,
    input  wire       ncs,
    input  wire       nrd,
    input  wire       nwr,
    output wire       nirq,       // active-low interrupt

    // node address (DIP switches / straps)
    input  wire [7:0] my_addr,

    // RS-485 transceiver (MAX485 / SN75176 etc.)
    input  wire       rxd,        // RO
    output wire       txd,        // DI
    output wire       de,         // DE  (high while we own the bus)
    output wire       nre,        // /RE (receiver off while transmitting)

    // switch handshake (leave cts low / rts open on an RS-485 bus)
    output wire       rts,
    input  wire       cts
);

    localparam                OVS  = 1 << OVS_LOG2;
    localparam [OVS_LOG2-1:0] MID  = OVS/2 - 1;   // sample point in bit
    localparam [OVS_LOG2-1:0] LAST = OVS - 1;     // end of bit

    // ------------------------------------------------------------------
    // Host interface
    // ------------------------------------------------------------------
    wire rd_cyc  = ~ncs & ~nrd;
    wire wr_cyc  = ~ncs & ~nwr;
    wire rd_data = rd_cyc & ~a[0];
    wire wr_data = wr_cyc & ~a[0];
    wire wr_ctrl = wr_cyc &  a[0];

    // Synchronise the strobes; act on the trailing (rising) edge.
    reg [2:0] rds, wrs;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rds <= 3'b000;
            wrs <= 3'b000;
        end else begin
            rds <= {rds[1:0], rd_data};
            wrs <= {wrs[1:0], wr_data};
        end

    wire rd_done = rds[2] & ~rds[1];
    wire wr_done = wrs[2] & ~wrs[1];

    // TX holding register and CONTROL are re-loaded on every clock while the
    // (unsynchronised) strobe is low, so the last load happens with the data
    // stable.  Nothing uses them until the synchronised strobe has ended.
    reg [8:0] tx_hold;
    reg [4:0] ctrl;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tx_hold <= 9'h000;
            ctrl    <= 5'h00;
        end else begin
            if (wr_data) tx_hold <= {a[1], d};
            if (wr_ctrl) ctrl    <= d[4:0];
        end

    wire promisc  = ctrl[0];
    wire rxie     = ctrl[1];
    wire txie     = ctrl[2];
    wire loopback = ctrl[3];
    assign rts    = ctrl[4];

    // ------------------------------------------------------------------
    // Transmitter
    //   tx_bit: 0 lead-in (DE on, line marking for 1 bit)
    //           1 start, 2..10 D0..D7,A, 11 stop, 12 tail (DE held 1 bit)
    //   Back-to-back frames skip lead-in and tail.
    // ------------------------------------------------------------------
    reg                tx_act;
    reg                tx_full;
    reg [OVS_LOG2-1:0] tx_cnt;
    reg [3:0]          tx_bit;
    reg [8:0]          tx_sr;
    reg                txd_r;

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tx_act  <= 1'b0;
            tx_full <= 1'b0;
            tx_cnt  <= 0;
            tx_bit  <= 4'd0;
            tx_sr   <= 9'h1FF;
            txd_r   <= 1'b1;
        end else begin
            if (wr_done) tx_full <= 1'b1;

            if (!tx_act) begin
                tx_cnt <= 0;
                tx_bit <= 4'd0;
                txd_r  <= 1'b1;
                if (tx_full) tx_act <= 1'b1;          // grab the bus
            end else begin
                tx_cnt <= tx_cnt + 1'b1;
                if (tx_cnt == LAST) begin
                    tx_bit <= tx_bit + 1'b1;
                    if (tx_bit == 4'd0 || (tx_bit == 4'd11 && tx_full)) begin
                        tx_sr   <= tx_hold;            // load + start bit
                        txd_r   <= 1'b0;
                        tx_bit  <= 4'd1;
                        tx_full <= 1'b0;
                    end else if (tx_bit <= 4'd10) begin
                        txd_r <= tx_sr[0];             // data, A, then stop
                        tx_sr <= {1'b1, tx_sr[8:1]};
                    end else if (tx_bit == 4'd12) begin
                        tx_act <= 1'b0;                // release the bus
                    end
                end
            end
        end

    assign txd = txd_r | loopback;
    assign de  = tx_act & ~loopback;
    assign nre = de;

    // ------------------------------------------------------------------
    // Receiver
    //   rx_bit: 0 start (verify), 1..9 D0..D7,A, 10 stop
    // ------------------------------------------------------------------
    wire rx_in = loopback ? txd_r : ((HALF_DUPLEX & tx_act) | rxd);

    reg [1:0] rx_sync;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) rx_sync <= 2'b11;
        else        rx_sync <= {rx_sync[0], rx_in};
    wire rx_s = rx_sync[1];

    reg                rx_busy;
    reg [OVS_LOG2-1:0] rx_cnt;
    reg [3:0]          rx_bit;
    reg [8:0]          rx_sr;
    reg [7:0]          rx_data;
    reg                rx_9, rx_rdy, rx_ovr, rx_ferr, rx_sel;

    wire addr_hit = (rx_sr[7:0] == my_addr) | (&rx_sr[7:0]);
    wire accept   = promisc | (rx_sr[8] ? addr_hit : rx_sel);

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rx_busy <= 1'b0;
            rx_cnt  <= 0;
            rx_bit  <= 4'd0;
            rx_sr   <= 9'h000;
            rx_data <= 8'h00;
            rx_9    <= 1'b0;
            rx_rdy  <= 1'b0;
            rx_ovr  <= 1'b0;
            rx_ferr <= 1'b0;
            rx_sel  <= 1'b0;
        end else begin
            if (rd_done) begin
                rx_rdy  <= 1'b0;
                rx_ovr  <= 1'b0;
                rx_ferr <= 1'b0;
            end

            if (!rx_busy) begin
                rx_cnt <= 0;
                rx_bit <= 4'd0;
                if (!rx_s) rx_busy <= 1'b1;            // falling edge = start
            end else begin
                rx_cnt <= rx_cnt + 1'b1;
                if (rx_cnt == MID) begin               // middle of bit
                    rx_bit <= rx_bit + 1'b1;
                    if (rx_bit == 4'd0) begin
                        if (rx_s) rx_busy <= 1'b0;     // glitch, not a start
                    end else if (rx_bit != 4'd10) begin
                        rx_sr <= {rx_s, rx_sr[8:1]};   // LSB first
                    end else begin                     // stop bit
                        rx_busy <= 1'b0;               // re-arm at mid-stop
                        if (!rx_s)
                            rx_ferr <= 1'b1;
                        else begin
                            if (rx_sr[8]) rx_sel <= addr_hit;
                            if (accept) begin
                                if (rx_rdy && !rd_done)
                                    rx_ovr <= 1'b1;    // keep unread byte
                                else begin
                                    rx_data <= rx_sr[7:0];
                                    rx_9    <= rx_sr[8];
                                    rx_rdy  <= 1'b1;
                                end
                            end
                        end
                    end
                end
            end
        end

    // ------------------------------------------------------------------
    // Status, read mux, interrupt
    // Flags are masked while an access is still in the synchroniser so a
    // fast polling loop never sees stale RXRDY / TXRDY.
    // ------------------------------------------------------------------
    wire rxrdy = rx_rdy & ~(|rds);
    wire txrdy = ~tx_full & ~(|wrs);

    reg [1:0] cts_sync;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) cts_sync <= 2'b00; else cts_sync <= {cts_sync[0], cts};

    wire [7:0] status = {cts_sync[1], ~tx_act & txrdy, rx_sel, rx_ferr,
                         rx_ovr, rx_9, txrdy, rxrdy};

    assign d    = rd_cyc ? (a[0] ? status : rx_data) : 8'bzzzzzzzz;
    assign nirq = ~((rxie & rxrdy) | (txie & txrdy));

endmodule
