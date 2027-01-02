# Timing of the committed route (README.md, "Timing"): with no wire delay,
# then with extracted wires under an ideal clock, then with the real clock
# tree. klt's own slacks assume an ideal clock and estimate the wires from the
# global route. Not part of run.sh or views/verify.sh: it needs openroad and
# the PDK. From the repository root, with PDK_ROOT exported:
#
#   OPENROAD_PDK_ROOT=$PDK_ROOT openroad -exit -no_init views/route/timing.tcl

set pdk $::env(OPENROAD_PDK_ROOT)/gf180mcuD
set cells $pdk/libs.ref/gf180mcu_fd_sc_mcu9t5v0
read_lef $cells/techlef/gf180mcu_fd_sc_mcu9t5v0__nom.tlef
read_lef $cells/lef/gf180mcu_fd_sc_mcu9t5v0.lef
read_lef views/sram_256x32.lef
read_liberty $cells/lib/gf180mcu_fd_sc_mcu9t5v0__tt_025C_3v30.lib
read_liberty views/liberty/sram_256x32__tt_025C_3v30.lib
read_def views/route/sram_256x32_wrap.def
create_clock -name clk -period 20 [get_ports clk]

# What the klt report calls worst_slack_ns and nominal_hold_slack_ns.
puts "=== ideal clock, no wire delay"
report_worst_slack -max -digits 5
report_worst_slack -min -digits 5

# OpenSTA takes the extracted wires from a file. The name has to be unique:
# the launcher's container runs openroad as process 1 on the host's own /tmp,
# so a name built from the process id is the same in every run on a host.
set_extraction_rules_file $pdk/libs.tech/librelane/rules.openrcx.gf180mcuD.nom
extract_parasitics
close [file tempfile spef sram_256x32_wrap.spef]
write_spef $spef
read_spef $spef
file delete $spef

foreach clock {ideal propagated} {
  if {$clock eq "propagated"} { set_propagated_clock [all_clocks] }
  puts "=== $clock clock"
  report_worst_slack -max -digits 3
  report_worst_slack -min -digits 3
  foreach pins {A[*] CEN GWEN D[*] WEN[*]} {
    set path [lindex [find_timing_paths -path_delay min -to [get_pins u_sram/$pins]] 0]
    puts "hold into $pins: [get_property $path slack]"
  }
  # The worst hold path, then the worst one into a flop, for the flop's own
  # hold time.
  report_checks -path_delay min -digits 3
  report_checks -path_delay min -to [get_pins u_out_q_*/D] -digits 3
}
