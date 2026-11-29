`timescale 1ns/1ps
// Two real netuart hosts through netswitch, driven over their CPU buses.
module tb_hosts;
    reg clk = 0; always #31.25 clk = ~clk;
    reg rst_n = 0;
    wire [3:0] rx, tx, rts, cts;
    netswitch S (.clk(clk), .rst_n(rst_n), .root(1'b0), .my_id(2'd0),
                 .rx(rx), .tx(tx), .rts_in(rts), .cts_out(cts),
                 .rts_out(), .cts_in(4'hF));
    assign rx[3:2] = 2'b11; assign rts[3:2] = 2'b00;

    wire [7:0] dA, dB; reg [7:0] dA_o, dB_o; reg dA_oe = 0, dB_oe = 0;
    assign dA = dA_oe ? dA_o : 8'bz;  assign dB = dB_oe ? dB_o : 8'bz;
    reg [1:0] aA = 0, aB = 0;
    reg ncsA = 1, nrdA = 1, nwrA = 1, ncsB = 1, nrdB = 1, nwrB = 1;

    netuart #(.HALF_DUPLEX(0)) A (.clk(clk), .rst_n(rst_n), .d(dA), .a(aA),
        .ncs(ncsA), .nrd(nrdA), .nwr(nwrA), .nirq(), .my_addr(8'h00),
        .rxd(tx[0]), .txd(rx[0]), .de(), .nre(), .rts(rts[0]), .cts(cts[0]));
    netuart #(.HALF_DUPLEX(0)) B (.clk(clk), .rst_n(rst_n), .d(dB), .a(aB),
        .ncs(ncsB), .nrd(nrdB), .nwr(nwrB), .nirq(), .my_addr(8'h01),
        .rxd(tx[1]), .txd(rx[1]), .de(), .nre(), .rts(rts[1]), .cts(cts[1]));

    task wrA(input [1:0] ad, input [7:0] v); begin
        aA = ad; dA_o = v; dA_oe = 1; #20 ncsA = 0; #10 nwrA = 0;
        #170 nwrA = 1; #10 ncsA = 1; dA_oe = 0; #200; end endtask
    task rdA(input [1:0] ad, output [7:0] v); begin
        aA = ad; #20 ncsA = 0; #10 nrdA = 0; #160 v = dA;
        #10 nrdA = 1; #10 ncsA = 1; #200; end endtask
    task wrB(input [1:0] ad, input [7:0] v); begin
        aB = ad; dB_o = v; dB_oe = 1; #20 ncsB = 0; #10 nwrB = 0;
        #170 nwrB = 1; #10 ncsB = 1; dB_oe = 0; #200; end endtask
    task rdB(input [1:0] ad, output [7:0] v); begin
        aB = ad; #20 ncsB = 0; #10 nrdB = 0; #160 v = dB;
        #10 nrdB = 1; #10 ncsB = 1; #200; end endtask

    // Host A firmware: send packet to address 1
    reg [7:0] s; integer k;
    reg [7:0] pkt [0:5];
    task putA(input addr, input [7:0] v); begin
        s = 0; while (!s[1]) rdA(1, s); wrA(addr ? 2'b10 : 2'b00, v); end endtask
    task sendA(input [7:0] dst); begin
        wrA(1, 8'h11);                                 // PROMISC | RTS
        s = 0; while (!s[7]) begin                     // request until CTS
            rdA(1, s); if (s[1] && !s[7]) wrA(2'b10, dst); end
        putA(1, dst); putA(0, 8'h00); putA(0, 8'd3);   // DST SRC LEN
        putA(0, 8'hDE); putA(0, 8'hAD); putA(0, 8'h42);
        s = 0; while (!s[6]) rdA(1, s);                // wait TX idle
        wrA(1, 8'h01);                                 // drop RTS
    end endtask

    // Host B firmware: log every byte
    reg [8:0] got [0:31]; integer n = 0; reg [7:0] bs, bv;
    initial begin
        #2000; wrB(1, 8'h01);
        forever begin
            rdB(1, bs);
            if (bs[0]) begin rdB(0, bv); got[n] = {bs[2], bv}; n = n + 1; end
        end
    end

    integer i, j, errors = 0;
    initial begin
        #1000 rst_n = 1; #3000;
        sendA(8'h01);
        #20000;
        // skip repeated DST request frames, then expect DST SRC LEN DE AD 42
        i = 0; while (i < n-1 && got[i+1] == 9'h101) i = i + 1;
        pkt[0]=8'h01; pkt[1]=8'h00; pkt[2]=8'h03; pkt[3]=8'hDE; pkt[4]=8'hAD; pkt[5]=8'h42;
        if (n - i != 6) begin errors = errors + 1; $display("FAIL got %0d frames", n); end
        for (j = 0; j < 6; j = j + 1)
            if (got[i+j][7:0] !== pkt[j] || got[i+j][8] !== (j == 0)) begin
                errors = errors + 1; $display("FAIL frame %0d = %h", j, got[i+j]); end
        $display("B received %0d frames (%0d repeated requests)", n, i);
        if (rts[0] | S.used) begin errors = errors + 1; $display("FAIL not released"); end
        if (errors == 0) $display("PASS"); else $display("%0d ERRORS", errors);
        $finish;
    end
    initial #2000000 begin $display("TIMEOUT"); $finish; end
endmodule
