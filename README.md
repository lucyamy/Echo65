# echo65

Hardware for a 65C02 system, written in Verilog for Altera MAX 7000S CPLDs (EPM7128S, 16 MHz).

| Folder | What it is |
|---|---|
| `serial8/` | 4-port RS-232 card for the 65C02 bus: 4 x TL16C750 UARTs plus one card CPLD (`s8glue65.v`), RTS/CTS flow control. Start with `serial8/DESIGN.md`. Eagle 7.7 schematic and board in `serial8/eagle/`. The older 8-port ISA-bus version is in `serial8/isa/`. |
| `netuart/` | `netuart.v`: a 2 Mbaud UART with 9-bit addressing in one EPM7128S. Works on an RS-485 multidrop bus or with the switch below. |
| `netswitch/` | `netswitch.v`: a 4-port circuit-switched serial network switch in one EPM7128S. Several can be cascaded as a root plus leaves. Supports multicast and broadcast. |

## Simulation

The testbenches run with Icarus Verilog:

```
cd serial8
iverilog -g2005 -o sim s8glue65.v tb_s8glue65.v && vvp -n sim            # 4 MHz
iverilog -g2005 -Ptb.T=62.5 -o sim s8glue65.v tb_s8glue65.v && vvp -n sim # 16 MHz
iverilog -g2005 -o sim s8glue65.v tb_mixspeed.v && vvp -n sim            # random speed changes

cd ../netuart
iverilog -g2005 -o sim netuart.v tb_netuart.v && vvp -n sim

cd ../netswitch
iverilog -g2005 -o sim netswitch.v tb_switch.v && vvp -n sim
iverilog -g2005 -o sim netswitch.v ../netuart/netuart.v tb_hosts.v && vvp -n sim
```

None of these designs has been compiled in Quartus or built yet. Macrocell counts in the comments
are estimates.
