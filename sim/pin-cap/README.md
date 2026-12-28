# sim/pin-cap — input pin capacitance of the macro (issue #1014)

The Liberty views need a load for every input pin. This bench measures it on
the macro top netlist (`design/netlist/sram_256x32.spice`, the reduced array
of `sim/macro-smoke`) at the ratified 27 corners. It ratifies no limit.

**Method.** Each input pin has its own ideal source behind a 0 V ammeter and
swings over the full supply in 0.1 ns. A current-controlled source copies the
ammeter current onto a 1 pF integrating capacitor, and `C = |dQ| / VDD` over a
window holding one edge. A 10 fF capacitor measured the same way is in every
deck: `check-klt` refuses a report that reads it more than 0.5 % off.
(`.meas INTEG` of the ammeter current was tried first and read that capacitor
0.43 % off at a tight `chgtol`, so the simulator's own integration is used.)

Data pins are measured with `CLK` low (the `dff` master transmission gate
conducts) and with `CLK` high holding 0 and holding 1. `CLK` is measured with
every data pin at 0 and at 1. Wire capacitance comes from `klt extract
--parasitics` on `layout/macro/sram_256x32.gds`, not from the simulation; the
views carry device load plus wire.

| File | What |
|---|---|
| `pincap.py` | `gen-klt`: bodies + requests; `check-klt`: grade a report; `record`: write the record |
| `testbench/tb_pin_cap.klt.spice` | the 27-corner body (generated) |
| `testbench/tb_pin_cap_empty.klt.spice`, `..._solo.klt.spice` | one-corner checks: no bitcells; only one bit of each bus toggling |
| `requests/*.json` | one request per body (generated) |
| `records/` | append-only records |

## Run

```
python3 sim/pin-cap/pincap.py gen-klt
export PDK_ROOT=$HOME/.ciel PDK=gf180mcuD
# 4 fleet jobs of up to 7 corners each; the request sets that split
scripts/klt_sim_stored.sh pin-cap <run-id> sim/pin-cap/requests/pin_cap.json
# the shards come back as one merged 27-corner report. If a submit is cut off
# or refused for capacity, finish it with `klt sim <same request> --backend
# batch --resume -o .artifact-scratch/pin-cap-<run-id>/out --report-out ...`
# (the wrapper refuses an existing run id), then scripts/store_artifacts.py
# likewise pin_cap_empty.json and pin_cap_solo.json, under their own run ids

klt extract layout/macro/sram_256x32.gds --deck gf180mcu --top sram_256x32 \
  --parasitics --parasitics-net 'A[0]' ... --format json -o par.spice > par.json
# one --parasitics-net per input bit: A[0..7] D[0..31] WEN[0..31] CEN GWEN CLK
python3 sim/pin-cap/pincap.py record --record-id <run-id> --report <report> \
  --wire par.json --empty-array <report> --solo <report>
```

The extraction took about 11 minutes. A record is read by
`views/gen_liberty.py`; see [`../../views/README.md`](../../views/README.md).

## Limits: rise against fall

`rise_capacitance` and `fall_capacitance` are recorded separately, but the
measured asymmetry is small: in the 27 Liberty views the two differ by at
most 0.012 fF on any pin, and most pairs print identically. `capacitance`
(the larger of the two) is therefore not a characterized rise/fall effect.
