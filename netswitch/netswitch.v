`timescale 1ns/1ps
// ============================================================================
// netswitch.v - 4-port circuit-switched serial network switch, EPM7128S
// Clock 16 MHz, same baud as the hosts (16 MHz / 2**OVS_LOG2).
//
// Each port has 6 wires:
//   rx      in   data from the attached device (host TXD)
//   tx      out  data to the attached device   (host RXD)
//   rts_in  in   device wants to send          (host RTS)
//   cts_out out  path to destination is open   (host CTS)
//   rts_out out  switch is sending to device   (uplink only / "packet" flag)
//   cts_in  in   device accepts                (uplink only; tie HIGH on hosts)
//
// The switch never buffers data. A sender raises RTS and repeats a REQUEST
// (an address frame holding the destination) until CTS goes high. The switch
// decodes request frames, and at the stop bit of one whose outputs are all
// free it connects the port straight through the crossbar (combinational, no
// added jitter). The path is released when the sender drops RTS.
//
// Destination address (8 bits, sent as an address frame, 9th bit = 1):
//   0 x x x  s s p p   unicast: switch/leaf id ss, port pp
//   1 x x x  m m m m   multicast: port mask (excluding the sender's port)
//                      on a leaf, bit 3 = uplink = "also all other leaves"
//                      0x8F = broadcast to everyone
// Roles (pins):
//   root=0 : leaf / standalone switch, id = my_id; ports 0..2 hosts, port 3
//            is the uplink (or a 4th host if standalone).
//            Unicast with ss == my_id -> port pp, otherwise -> port 3.
//   root=1 : root switch; port k connects to the uplink of leaf k.
//            Unicast -> port ss. Multicast -> all ports except the sender.
// ============================================================================
module netswitch #(
    parameter OVS_LOG2 = 3              // 3 -> 2 Mbaud at 16 MHz
)(
    input  wire       clk,
    input  wire       rst_n,
    input  wire       root,
    input  wire [1:0] my_id,
    input  wire [3:0] rx,
    output wire [3:0] tx,
    input  wire [3:0] rts_in,
    output wire [3:0] cts_out,
    output wire [3:0] rts_out,
    input  wire [3:0] cts_in
);
    localparam                K   = OVS_LOG2;
    localparam [K-1:0]        MID = (1 << K)/2 - 1;

    wire [3:0]  stop_ev;    // valid request frame ended on this port
    wire [3:0]  rts_s;      // synchronised RTS
    wire [15:0] want;       // requested output mask, 4 bits per port

    // ------------------------------------------------------------------
    // Per-port request decoder. Only grabs D0..D3, D7 and the 9th bit.
    // ------------------------------------------------------------------
    genvar g;
    generate for (g = 0; g < 4; g = g + 1) begin : ing
        reg [1:0] rs, xs;
        reg       busy, hi, a9;
        reg [K-1:0] cnt;
        reg [3:0] bitn, lo;

        always @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                rs <= 2'b00; xs <= 2'b11; busy <= 1'b0; cnt <= 0;
                bitn <= 4'd0; lo <= 4'd0; hi <= 1'b0; a9 <= 1'b0;
            end else begin
                rs <= {rs[0], rts_in[g]};
                xs <= {xs[0], rx[g]};
                if (!busy) begin
                    cnt <= 0; bitn <= 4'd0;
                    if (!xs[1]) busy <= 1'b1;
                end else begin
                    cnt <= cnt + 1'b1;
                    if (cnt == MID) begin
                        bitn <= bitn + 1'b1;
                        case (bitn)
                            4'd0:  if (xs[1]) busy <= 1'b0;   // false start
                            4'd1:  lo[0] <= xs[1];
                            4'd2:  lo[1] <= xs[1];
                            4'd3:  lo[2] <= xs[1];
                            4'd4:  lo[3] <= xs[1];
                            4'd8:  hi    <= xs[1];
                            4'd9:  a9    <= xs[1];
                            4'd10: busy  <= 1'b0;             // stop bit
                            default: ;
                        endcase
                    end
                end
            end

        assign rts_s[g]   = rs[1];
        assign stop_ev[g] = busy & (cnt == MID) & (bitn == 4'd10)
                          & xs[1] & a9 & rs[1];

        wire [3:0] dec_pp = 4'b0001 << lo[1:0];
        wire [3:0] dec_ss = 4'b0001 << lo[3:2];
        wire [3:0] uni    = root ? dec_ss
                          : ((lo[3:2] == my_id) ? dec_pp : 4'b1000);
        wire [3:0] m      = hi ? (root ? 4'b1111 : lo) : uni;
        assign want[g*4 +: 4] = m & ~(4'b0001 << g);
    end endgenerate

    // ------------------------------------------------------------------
    // Crossbar allocation
    // ------------------------------------------------------------------
    reg [3:0] used;          // output o is in use
    reg [7:0] sel;           // output o is driven by port sel[o*2+:2]
    reg [3:0] conn;          // port i owns a path
    reg [3:0] grant, claim;
    integer i, o;

    always @* begin          // same-cycle ties: lower port number wins
        claim = 4'b0000;
        for (i = 0; i < 4; i = i + 1) begin
            grant[i] = stop_ev[i] & ~conn[i] & (|want[i*4 +: 4])
                     & ~(|(want[i*4 +: 4] & (used | claim)));
            if (grant[i]) claim = claim | want[i*4 +: 4];
        end
    end

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            used <= 4'b0000; sel <= 8'h00; conn <= 4'b0000;
        end else begin
            for (o = 0; o < 4; o = o + 1)
                if (used[o] && !rts_s[sel[o*2 +: 2]]) used[o] <= 1'b0;
            for (i = 0; i < 4; i = i + 1) begin
                if (conn[i] && !rts_s[i]) conn[i] <= 1'b0;
                if (grant[i]) begin
                    conn[i] <= 1'b1;
                    for (o = 0; o < 4; o = o + 1)
                        if (want[i*4 + o]) begin
                            used[o]        <= 1'b1;
                            sel[o*2 +: 2]  <= i[1:0];
                        end
                end
            end
        end

    // ------------------------------------------------------------------
    // Data path and handshakes
    // ------------------------------------------------------------------
    generate for (g = 0; g < 4; g = g + 1) begin : outp
        wire [1:0] s = sel[g*2 +: 2];
        assign tx[g]      = ~used[g] | rx[s];
        assign rts_out[g] = used[g];
        // CTS: own a path, and every downstream device on it says go
        wire [3:0] own;
        assign own[0] = used[0] & (sel[1:0] == g);
        assign own[1] = used[1] & (sel[3:2] == g);
        assign own[2] = used[2] & (sel[5:4] == g);
        assign own[3] = used[3] & (sel[7:6] == g);
        assign cts_out[g] = conn[g] & (&(~own | cts_in));
    end endgenerate

endmodule
