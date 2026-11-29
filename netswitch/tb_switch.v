`timescale 1ns/1ps
// Behavioural host: sends REQUEST frames until CTS, then
// DST(addr frame) SRC LEN payload[3], drops RTS. Receiver checks packets.
module host #(parameter real BIT = 500.0, parameter [7:0] ME = 0)
             (output reg txd, input rxd, output reg rts, input cts);
    initial begin txd = 1; rts = 0; end

    task sendf(input a, input [7:0] b); integer k; begin
        txd = 0; #(BIT);
        for (k = 0; k < 8; k = k + 1) begin txd = b[k]; #(BIT); end
        txd = a; #(BIT); txd = 1; #(BIT);
    end endtask

    task packet(input [7:0] dst); begin
        rts = 1;
        while (!cts) sendf(1, dst);           // request until path is open
        sendf(1, dst); sendf(0, ME); sendf(0, 8'd3);
        sendf(0, ME ^ 8'h55); sendf(0, dst ^ 8'hA5); sendf(0, 8'h3C);
        #(BIT) rts = 0; #(3*BIT);
    end endtask

    // receiver
    integer npk = 0, bad = 0, st = 0, k;
    reg [7:0] dst, src, b; reg a; reg [15:0] from = 0;
    always @(negedge rxd) begin
        #(BIT/2);
        if (!rxd) begin
            for (k = 0; k < 8; k = k + 1) begin #(BIT); b[k] = rxd; end
            #(BIT); a = rxd; #(BIT);
            if (!rxd) begin bad = bad + 1; $display("%m framing err"); end
            if (a) begin dst = b; st = 1; end
            else case (st)
                1: begin src = b; st = 2; end
                2: st = (b == 3) ? 3 : 9;
                3: st = (b == (src ^ 8'h55)) ? 4 : 9;
                4: st = (b == (dst ^ 8'hA5)) ? 5 : 9;
                5: begin
                       if (b == 8'h3C) begin npk = npk + 1; from[src] = 1;
                           $display("%t  host %0d got packet from %0d (dst %h)",
                                    $realtime, ME, src, dst);
                       end else st = 9;
                       if (st == 9) ; else st = 0;
                   end
                default: ;
            endcase
            if (st == 9) begin bad = bad + 1; st = 0; $display("%m bad packet"); end
        end
    end
endmodule

module tb;
    reg clk = 0; always #31.25 clk = ~clk;
    reg rst_n = 0;
    integer errors = 0;

    // ---------------- standalone 4-host switch ----------------
    wire [3:0] s_rx, s_tx, s_rts, s_cts, s_rtso;
    netswitch S (.clk(clk), .rst_n(rst_n), .root(1'b0), .my_id(2'd0),
                 .rx(s_rx), .tx(s_tx), .rts_in(s_rts), .cts_out(s_cts),
                 .rts_out(s_rtso), .cts_in(4'hF));
    host #(500.0, 0) h0 (s_rx[0], s_tx[0], s_rts[0], s_cts[0]);
    host #(503.0, 1) h1 (s_rx[1], s_tx[1], s_rts[1], s_cts[1]);
    host #(497.0, 2) h2 (s_rx[2], s_tx[2], s_rts[2], s_cts[2]);
    host #(501.0, 3) h3 (s_rx[3], s_tx[3], s_rts[3], s_cts[3]);

    // ---------------- tree: root + leaf 0 + leaf 1 ----------------
    wire [3:0] r_rx, r_tx, r_rtsi, r_ctso, r_rtso, r_ctsi;
    wire [3:0] a_rx, a_tx, a_rtsi, a_ctso, a_rtso, a_ctsi;
    wire [3:0] b_rx, b_tx, b_rtsi, b_ctso, b_rtso, b_ctsi;
    netswitch R (clk, rst_n, 1'b1, 2'd0, r_rx, r_tx, r_rtsi, r_ctso, r_rtso, r_ctsi);
    netswitch LA(clk, rst_n, 1'b0, 2'd0, a_rx, a_tx, a_rtsi, a_ctso, a_rtso, a_ctsi);
    netswitch LB(clk, rst_n, 1'b0, 2'd1, b_rx, b_tx, b_rtsi, b_ctso, b_rtso, b_ctsi);
    // leaf A uplink (port 3) <-> root port 0, leaf B uplink <-> root port 1
    assign r_rx[0] = a_tx[3];   assign a_rx[3] = r_tx[0];
    assign r_rtsi[0] = a_rtso[3]; assign a_ctsi[3] = r_ctso[0];
    assign a_rtsi[3] = r_rtso[0]; assign r_ctsi[0] = a_ctso[3];
    assign r_rx[1] = b_tx[3];   assign b_rx[3] = r_tx[1];
    assign r_rtsi[1] = b_rtso[3]; assign b_ctsi[3] = r_ctso[1];
    assign b_rtsi[3] = r_rtso[1]; assign r_ctsi[1] = b_ctso[3];
    assign r_rx[3:2] = 2'b11; assign r_rtsi[3:2] = 2'b00; assign r_ctsi[3:2] = 2'b11;
    assign a_ctsi[2:0] = 3'b111; assign b_ctsi[2:0] = 3'b111;
    host #(500.0, 0) t0 (a_rx[0], a_tx[0], a_rtsi[0], a_ctso[0]);
    host #(505.0, 1) t1 (a_rx[1], a_tx[1], a_rtsi[1], a_ctso[1]);
    host #(495.0, 2) t2 (a_rx[2], a_tx[2], a_rtsi[2], a_ctso[2]);
    host #(502.0, 4) t4 (b_rx[0], b_tx[0], b_rtsi[0], b_ctso[0]);
    host #(498.0, 5) t5 (b_rx[1], b_tx[1], b_rtsi[1], b_ctso[1]);
    host #(500.0, 6) t6 (b_rx[2], b_tx[2], b_rtsi[2], b_ctso[2]);

    task chk(input integer got, input integer exp, input [127:0] name); begin
        if (got !== exp) begin errors = errors + 1;
            $display("FAIL %0s: got %0d expected %0d", name, got, exp); end
    end endtask

    initial begin
        #1000 rst_n = 1; #1000;
        $display("--- standalone: parallel unicast 0->2, 1->3");
        fork h0.packet(8'h02); h1.packet(8'h03); join
        $display("--- standalone: contention 0,1,2 -> 3");
        fork h0.packet(8'h03); h1.packet(8'h03); h2.packet(8'h03); join
        $display("--- standalone: multicast 0x8E from 0, broadcast 0x8F from 1");
        h0.packet(8'h8E); h1.packet(8'h8F);
        #5000;
        chk(h0.npk, 1, "h0"); chk(h1.npk, 1, "h1");
        chk(h2.npk, 3, "h2"); chk(h3.npk, 6, "h3");

        $display("--- tree: 0->6 and 4->1 across root, 2->1 local, at once");
        fork t0.packet(8'h06); t4.packet(8'h01); t2.packet(8'h01); join
        $display("--- tree: broadcast from 5");
        t5.packet(8'h8F);
        #5000;
        chk(t0.npk, 1, "t0"); chk(t1.npk, 3, "t1"); chk(t2.npk, 1, "t2");
        chk(t4.npk, 1, "t4"); chk(t5.npk, 0, "t5"); chk(t6.npk, 2, "t6");
        errors = errors + h0.bad + h1.bad + h2.bad + h3.bad + t0.bad + t1.bad
               + t2.bad + t4.bad + t5.bad + t6.bad;
        if (r_rtso | a_rtso | b_rtso | s_rtso) begin errors = errors + 1; $display("FAIL path not released"); end
        if (errors == 0) $display("PASS"); else $display("%0d ERRORS", errors);
        $finish;
    end
    initial #5000000 begin $display("TIMEOUT"); $finish; end
endmodule
