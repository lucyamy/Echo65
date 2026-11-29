`timescale 1ns/1ps
module tb;
    reg [9:0] sa = 0; reg aen = 0, ior_n = 1, iow_n = 1, rst = 1;
    wire irq3, irq4, irq5, irq7, irq2, oe_n, dir;
    wire [7:0] ld, cs_n; reg [7:0] ldo; reg ldoe = 0;
    reg [7:0] intr = 0, out2_n = 8'hFF;
    assign ld = ldoe ? ldo : 8'bz;
    s8glue U (sa, aen, ior_n, iow_n, rst, irq3, irq4, irq5, irq7, irq2,
              ld, oe_n, dir, cs_n, intr, out2_n, 3'd5);
    integer err = 0;
    task chk(input c, input [255:0] m); if (!c) begin err = err + 1; $display("FAIL %0s", m); end endtask
    task iow(input [9:0] a, input [7:0] v); begin
        sa = a; ldo = v; ldoe = 1; #50 iow_n = 0; #500 iow_n = 1; #20 ldoe = 0; #100; end endtask
    reg [7:0] r;
    task ior(input [9:0] a); begin sa = a; #50 ior_n = 0; #400 r = ld; #100 ior_n = 1; #100; end endtask
    initial begin
        #100 rst = 0;
        sa = 10'h2A3; #10 chk(cs_n == 8'hEF, "cs uart4"); chk(!oe_n && dir, "buf on, ISA->card"); sa = 10'h2D0; #10 chk(oe_n, "buf off unused addr"); sa = 10'h2A3;
        aen = 1; #10 chk(cs_n == 8'hFF, "aen blocks"); aen = 0;
        sa = 10'h1A3; #10 chk(cs_n == 8'hFF, "other base");
        sa = 10'h2A3; ior_n = 0; #10 chk(!oe_n && !dir, "buf read"); ior_n = 1;
        iow(10'h2C1, 8'h02);                     // IRQ4
        ior(10'h2C1); chk(r == 8'h02, "ctl readback");
        chk(irq4 === 1'b0 && irq3 === 1'bz, "irq4 driven idle low");
        intr[3] = 1; #10 chk(irq4 === 1'b0, "masked by OUT2");
        out2_n[3] = 0; #10 chk(irq4 === 1'b1, "irq asserted");
        intr[6] = 1; out2_n[6] = 0;
        sa = 10'h2C0; #50 ior_n = 0; #100 chk(irq4 === 1'b0, "re-arm low"); #300 r = ld; #100 ior_n = 1; #10
        chk(r == 8'h48, "status 0x48"); chk(irq4 === 1'b1, "new edge");
        intr = 0; #10 chk(irq4 === 1'b0, "deassert");
        iow(10'h2C1, 8'h00); chk(irq4 === 1'bz, "irq off");
        if (err == 0) $display("PASS"); else $display("%0d ERRORS", err);
        $finish;
    end
endmodule
