#!/usr/bin/env bash

flat_block_lvs_request() {
  local gds="$1" cell="$2"
  local root="${ROOT:?flat_block_lvs_request: ROOT (the repository root) must be set by the sourcing script}"
  printf '%s\n' \
    "{\"layout\":{\"file\":\"$root/$gds\",\"deck\":\"gf180mcu\",\"top\":\"$cell\"},\
\"reference\":{\"netlist\":\"$root/design/netlist/$cell.spice\",\"form\":\"subckt-call\"},\
\"options\":{\"flatten_reference\":true}}"
}

# Pre-extracted LVS request: the layout side is an already-extracted SPICE
# netlist (klt extract output), not a GDS. Usage:
#   pre_extracted_lvs_request <layout-netlist> <top> <reference-repo-relpath> [flatten]
# The reference path is emitted absolute ($ROOT/<relpath>): klt lvs resolves a
# request document's reference.netlist against the document's own directory,
# so a repo-relative path fails for a request file in a scratch dir. Pass the
# literal word `flatten` to add options.flatten_reference=true (arrays); omit
# it for the bitcell, which carries no `options`.
pre_extracted_lvs_request() {
  local netlist="$1" top="$2" ref="$3" flatten="${4:-}"
  local root="${ROOT:?pre_extracted_lvs_request: ROOT (the repository root) must be set by the sourcing script}"
  local opts=""
  [ "$flatten" = flatten ] && opts=",\"options\":{\"flatten_reference\":true}"
  printf '%s\n' \
    "{\"layout\":{\"netlist\":\"$netlist\",\"top\":\"$top\"},\
\"reference\":{\"netlist\":\"$root/$ref\",\"form\":\"subckt-call\"}$opts}"
}
