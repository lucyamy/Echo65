`timescale 1ns/1ps
// speed changes mid-access: random phase lengths between 31.25 and 500 ns
module tbmix;
    reg phi2 = 0; reg [15:0] a = 16'hFFFF; reg rw = 1, res_n = 0;
    wire irq_n, rdy, oe_n, dir, rd_n, wr_n, mr; wire [2:0] la; wire [3:0] cs_n; wire [7:0] ld;
    pullup(irq_n); pullup(rdy);
    s8glue65 U (a, rw, phi2, res_n, irq_n, rdy, ld, oe_n, dir, la, rd_n, wr_n, cs_n, mr, 4'h0, 4'hF);
    integer err = 0, nrd = 0, nwr = 0, k, exp_r = 0, exp_w = 0, seed = 7;
    always @(negedge rd_n) nrd = nrd + 1;
    always @(negedge wr_n) nwr = nwr + 1;
    always @(cs_n or la) if (!(rd_n && wr_n)) begin err = err + 1; $display("FAIL CS/A changed in strobe"); end
    function real ph; input integer s; begin ph = 31.25 * (1 << ({$random(seed)} % 5)); end endfunction
    reg stall; real lo, hi;
    task acc(input [15:0] ad, input r); begin
        stall = 1;
        while (stall) begin
            lo = ph(0); hi = ph(0);
            #(lo*0.5) a = ad; rw = r; #(lo*0.5) phi2 = 1;
            #(hi-2) stall = (rdy === 1'b0); #2 phi2 = 0; #0.1;
        end
    end endtask
    initial begin
        #300 res_n = 1;
        for (k = 0; k < 400; k = k + 1) begin
            case ({$random(seed)} % 3)
                0: begin acc(16'hC000 | ({$random(seed)} % 32), 1); exp_r = exp_r + 1; end
                1: begin acc(16'hC000 | ({$random(seed)} % 32), 0); exp_w = exp_w + 1; end
                2: acc((({$random(seed)} % 2) ? 16'hC020 : 16'h2000) | ({$random(seed)} % 32), 1);  // unfitted UARTs / elsewhere
            endcase
        end
        if (nrd != exp_r || nwr != exp_w) begin err = err + 1; $display("FAIL strobes %0d/%0d exp %0d/%0d", nrd, nwr, exp_r, exp_w); end
        if (err == 0) $display("PASS mixed-speed %0d reads %0d writes", nrd, nwr); else $display("%0d ERRORS", err);
        $finish;
    end
endmodule
