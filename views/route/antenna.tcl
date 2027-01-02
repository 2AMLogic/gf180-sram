# OpenROAD's antenna check on the committed route, net by net, for the two
# nets that reach a gate inside the macro (spec/antenna-decision.md; the
# results are in README.md, "Antenna"). Not part of views/verify.sh: it needs
# openroad and the PDK. From the repository root, with PDK_ROOT exported:
#
#   OPENROAD_PDK_ROOT=$PDK_ROOT OPENROAD_ANT_LEF=$PWD/views/sram_256x32.lef \
#     openroad -exit -no_init views/route/antenna.tcl
#
# The launcher passes OPENROAD_* variables into its container and mounts
# $PWD and $PDK_ROOT; OPENROAD_ANT_LEF selects the LEF to read, so the
# check can be run against any abstract of the macro (a copy without the
# antenna statements shows what the router saw before them).

set pdk $::env(OPENROAD_PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu9t5v0
read_lef $pdk/techlef/gf180mcu_fd_sc_mcu9t5v0__nom.tlef
read_lef $pdk/lef/gf180mcu_fd_sc_mcu9t5v0.lef
read_lef $::env(OPENROAD_ANT_LEF)
read_def views/route/sram_256x32_wrap.def

# clknet_1_0__leaf_clk_i: a clock buffer's output to the macro's CLK, the
# only input pin with a gate on its net. q_m[0]: the macro's Q[0] to a
# flop's D. Both names are the committed DEF's.
foreach net {clknet_1_0__leaf_clk_i q_m[0]} {
  puts "===ANTENNA_NET $net BEGIN==="
  check_antennas -net $net -verbose
  puts "===ANTENNA_NET $net END==="
}
check_antennas
