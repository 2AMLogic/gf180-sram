# Stored evidence: clk-pattern 20261224-145228-f0e4c5e5-probe

The bytes of this run are in the fleet artifact store, not in git ([manifests/README.md](../README.md)). This manifest and summary are the committed record.

- **Bench**: `clk-pattern`
- **Run**: `20261224-145228-f0e4c5e5-probe`
- **Stored by**: `klt` 0.10.11.dev1159+gdfacaa51dee3 at `2AMLogic/gf180-sram` commit `f0e4c5e5e43d71e73b2c475872b24ab3f264fde2`
- **Objects**: 8 (823158 B)
- **Manifest**: [`clk-pattern-20261224-145228-f0e4c5e5-probe.manifest.json`](clk-pattern-20261224-145228-f0e4c5e5-probe.manifest.json)
- **Note**: Single-corner local debug probes of the sim/clk-pattern decks (issue #1006), klt sim --backend local, tt / 3.30 V / 25 C only: h06_l04, h08_l06, idle and phase, each graded PASS by pattern.py check-klt. Not a record: one corner, nominal only. The 27-corner collection was submitted to the batch fleet and refused for capacity (batch_no_capacity) at the time of this store.
- **Note**: wl_en widths at this corner (ns): h06_l04 3.30 (clk_to_wlen 1.92), h08_l06 3.62 (clk_to_wlen 1.62), in every active cycle.

Check or fetch them from a fleet worker (`$KLT_ARTIFACT_BROKER` set):

```
klt artifact verify manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.manifest.json
klt artifact get manifests/artifacts/clk-pattern-20261224-145228-f0e4c5e5-probe.manifest.json#<name> -o <out>
```

| name | size (bytes) | sha256 |
|---|---:|---|
| `clk-pattern/20261224-145228-f0e4c5e5-probe/h06_l04/klt-sim-report.json` | 185140 | `2d8e7df701eef167f0b52541199ccb4d03984d7e2c850fe831992fa0cdaedd5a` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/h06_l04/request.json` | 28529 | `505236e9ac1d3efb1d0dde659af34a44d214e594ec3fdb566d9b790b8b4193c5` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/h08_l06/klt-sim-report.json` | 184384 | `141fdfd3d743f075481a9d0c7e35af635ab3fcb221d187fb428cf913937d5fea` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/h08_l06/request.json` | 28614 | `ce2aad17e72bd84d28d1f09df34f3a0e8db9d46bf60e56ed1d3a8e96fd1a7228` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/idle/klt-sim-report.json` | 172174 | `47029a43612e1026b6d631afccb0a7a214824dac4ec23e823a3b3beea7b1c466` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/idle/request.json` | 26327 | `8b629751cad394086978dd6eeafb2e0e4ed5a0da8687581b7949cba6d84c5ec8` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/phase/klt-sim-report.json` | 171920 | `adb939b8392637e28dddfd1fcdcbeb4185e9e9b46205a9bf7608ed2cc6722045` |
| `clk-pattern/20261224-145228-f0e4c5e5-probe/phase/request.json` | 26070 | `c69d430ece931d85b74c7f3e968ccc12c241f3be16626b10e6b0c79832f017a5` |
