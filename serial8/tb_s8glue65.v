`timescale 1ns/1ps
module tb;
    parameter WAITS = 2;
    parameter real T = 250.0;               // PHI2 period (ns)
    reg phi2 = 0; reg [15:0] a = 16'hFFFF; reg rw = 1, res_n = 0;
    wire irq_n, rdy, oe_n, dir, rd_n, wr_n, mr; wire [2:0] la; wire [3:0] cs_n; wire [7:0] ld;
    reg [3:0] intr = 0, out2_n = 4'hF;
    pullup(irq_n); pullup(rdy);
    s8glue65 #(.WAITS(WAITS)) U (a, rw, phi2, res_n, irq_n, rdy, ld, oe_n, dir,
                                 la, rd_n, wr_n, cs_n, mr, intr, out2_n);
    integer err = 0, nrd = 0, nwr = 0, ncyc;
    task chk(input c, input [255:0] m); if (!c) begin err = err + 1; $display("FAIL %0s @%0t", m, $time); end endtask
    always @(negedge rd_n) nrd = nrd + 1;
    always @(negedge wr_n) nwr = nwr + 1;
    // strobe must only ever be active with a matching /CS and stable A
    always @(negedge rd_n or negedge wr_n) chk(cs_n != 4'hF, "strobe without CS");
    always @(cs_n or la) chk(rd_n && wr_n, "CS/A changed during strobe");

    // one CPU access: repeated while RDY is low at PHI2 fall
    reg stall; reg [7:0] rv;
    task acc(input [15:0] ad, input r); begin
        stall = 1; ncyc = 0;
        while (stall) begin
            #(T*0.12) a = ad; rw = r;
            #(T*0.38) phi2 = 1;
            #(T*0.45) stall = (rdy === 1'b0); rv = ld;
            #(T*0.05) phi2 = 0; ncyc = ncyc + 1; #1;
        end
    end endtask
    initial begin
        #300 res_n = 1; #1 chk(mr == 0, "mr released");
        acc(16'h1234, 1); chk(ncyc == 1 && nrd + nwr == 0, "non-card: no wait, no strobe");
        acc(16'hC02B, 0); chk(nwr == 0 && ncyc == 1 && cs_n == 4'hF, "UART 5 not fitted: ignored");
        acc(16'hC00B, 0); chk(nwr == 1 && nrd == 0, "one write strobe");
        chk(ncyc == WAITS + 1, "wait states");
        chk(cs_n == 4'hD && la == 3, "cs1/la3 held after access");
        acc(16'h1000, 1); chk(cs_n == 4'hF, "cs released next cycle");
        acc(16'hC005, 1); chk(nrd == 1, "one read strobe");
        acc(16'hC005, 1); acc(16'hC01D, 0); chk(nrd == 2 && nwr == 2, "back-to-back card accesses");
        intr = 4'h9; #10 chk(irq_n === 1'b1, "masked by OUT2");
        out2_n[3] = 0; #10 chk(irq_n === 1'b0, "irq low");
        acc(16'hC040, 1); chk(rv == 8'h08, "status = 0x08"); chk(nrd == 2, "status read: no UART strobe");
        intr = 0; #10 chk(irq_n === 1'b1, "irq released");
        acc(16'hC07F, 1); chk(ncyc == 1 && nrd == 2, "unused address ignored");
        if (err == 0) $display("PASS WAITS=%0d T=%0.1f ns", WAITS, T); else $display("%0d ERRORS", err);
        $finish;
    end
endmodule
