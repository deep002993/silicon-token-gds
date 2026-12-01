# chip_top - timing constraints for SCL C1D (1.2 um, 5 V)
# Units: ns, pF (from c1d_core_*.lib)
set clk_period 50.0
set clk_port   [get_ports clk]

create_clock -name CLK -period $clk_period $clk_port
set_clock_uncertainty 1.0 [get_clocks CLK]
set_clock_transition   0.3 [get_clocks CLK]

# IO budget: 30% on each side
set non_clock_inputs [lsearch -inline -all -not -exact [all_inputs] $clk_port]
set_input_delay  [expr {0.30 * $clk_period}] -clock CLK $non_clock_inputs
set_output_delay [expr {0.30 * $clk_period}] -clock CLK [all_outputs]

# Pad drive/load estimates
set_input_transition 0.5 [all_inputs]
set_load 0.124 [all_outputs]
