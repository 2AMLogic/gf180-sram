#!/usr/bin/env bash

flat_block_lvs_request() {
  local gds="$1" cell="$2"
  local root="${ROOT:?flat_block_lvs_request: ROOT (the repository root) must be set by the sourcing script}"
  printf '%s\n' \
    "{\"layout\":{\"file\":\"$root/$gds\",\"deck\":\"gf180mcu\",\"top\":\"$cell\"},\
\"reference\":{\"netlist\":\"$root/design/netlist/$cell.spice\",\"form\":\"subckt-call\"},\
\"options\":{\"flatten_reference\":true}}"
}
