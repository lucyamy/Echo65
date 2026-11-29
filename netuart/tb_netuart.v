`timescale 1ns/1ps
// Two nodes on a simulated RS-485 bus.
module tb;
    reg clk = 0; always #31.25 clk = ~clk;      // 16 MHz
    reg rst_n = 0;

    wire [7:0] dA, dB;
    reg  [7:0] dA_o, dB_o; reg dA_oe = 0, dB_oe = 0;
    assign dA = dA_oe ? dA_o : 8'bz;
    assign dB = dB_oe ? dB_o : 8'bz;
    reg [1:0] aA = 0, aB = 0;
    reg ncsA = 1, nrdA = 1, nwrA = 1, ncsB = 1, nrdB = 1, nwrB = 1;
    wire txA, deA, nreA, txB, deB, nreB, irqA, irqB;

    // RS-485 bus: driven by whoever has DE, otherwise fail-safe idle (1)
    wire line = deA ? txA : deB ? txB : 1'b1;

    netuart A (.clk(clk), .rst_n(rst_n), .d(dA), .a(aA), .ncs(ncsA), .nrd(nrdA),
               .nwr(nwrA), .nirq(irqA), .my_addr(8'h12), .rxd(line), .txd(txA),
               .de(deA), .nre(nreA), .rts(), .cts(1'b0));
    netuart B (.clk(clk), .rst_n(rst_n), .d(dB), .a(aB), .ncs(ncsB), .nrd(nrdB),
               .nwr(nwrB), .nirq(irqB), .my_addr(8'h34), .rxd(line), .txd(txB),
               .de(deB), .nre(nreB), .rts(), .cts(1'b0));

    integer errors = 0;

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

    reg [7:0] s, v, hs, hv;
    task sendA(input addr, input [7:0] b); begin
        s = 0; while (!s[1]) rdA(1, s);
        wrA(addr ? 2'b10 : 2'b00, b); end endtask

    // B's receive log
    reg [8:0] got [0:31]; integer ngot = 0;
    always @(negedge irqB) begin
        rdB(1, hs); rdB(0, hv);
        got[ngot] = {hs[2], hv}; ngot = ngot + 1;
        if (hs[3] | hs[4]) begin $display("B error status %h", hs); errors = errors + 1; end
    end

    task expect(input integer i, input [8:0] e); begin
        if (got[i] !== e) begin $display("FAIL got[%0d]=%h exp %h", i, got[i], e); errors = errors + 1; end
    end endtask

    reg [7:0] r;
    initial begin
        #500 rst_n = 1; #200;
        wrB(1, 8'h02);                 // B: RXIE
        sendA(1, 8'h34);               // address B
        sendA(0, 8'h55); sendA(0, 8'hAA);
        sendA(1, 8'h56);               // other node -> B deselected
        sendA(0, 8'h77);
        sendA(1, 8'hFF);               // broadcast
        sendA(0, 8'hC3);
        s = 0; while (!s[6]) rdA(1, s); // wait TX idle
        #10000;
        if (ngot != 5) begin $display("FAIL ngot=%0d", ngot); errors = errors + 1; end
        expect(0, 9'h134); expect(1, 9'h055); expect(2, 9'h0AA);
        expect(3, 9'h1FF); expect(4, 9'h0C3);
        if (deA | deB) begin $display("FAIL DE stuck"); errors = errors + 1; end

        // B replies to A in promiscuous mode on A
        wrA(1, 8'h01);
        wrB(1, 8'h00);
        s = 0; while (!s[1]) rdB(1, s); wrB(0, 8'h5A);
        #20000; rdA(1, s); rdA(0, r);
        if (!s[0] || r !== 8'h5A) begin $display("FAIL reply s=%h r=%h", s, r); errors = errors + 1; end

        // loopback on A
        wrA(1, 8'h09); wrA(0, 8'hE7); #20000; rdA(1, s); rdA(0, r);
        if (!s[0] || r !== 8'hE7 || deA) begin $display("FAIL loopback s=%h r=%h", s, r); errors = errors + 1; end

        if (errors == 0) $display("PASS"); else $display("%0d ERRORS", errors);
        $finish;
    end

    initial #2000000 begin $display("TIMEOUT"); $finish; end
endmodule
