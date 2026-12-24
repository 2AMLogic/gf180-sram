# Stored evidence: bitcell-leakage 20261224-092138-be1ab6ca

The bytes of this run are in the fleet artifact store, not in git ([manifests/README.md](../README.md)). This manifest and summary are the committed record.

- **Bench**: `bitcell-leakage`
- **Run**: `20261224-092138-be1ab6ca`
- **Stored by**: `klt` 0.10.11.dev1089+g2f405e20e83a at `2AMLogic/gf180-sram` commit `be1ab6ca9791feedf38be2d5c5fface30d60d1f9`
- **Objects**: 2 (7082 B)
- **Manifest**: [`bitcell-leakage-20261224-092138-be1ab6ca.manifest.json`](bitcell-leakage-20261224-092138-be1ab6ca.manifest.json)
- **Note**: First real run stored through `scripts/store_artifacts.py` (issue #262): a single-corner local probe, `klt sim --backend local`, of the committed request `sim/bitcell-leakage/requests/bitcell_leakage.json` with each corner axis bounded to one point (tt, 3.30 V, 25 C). The 27-corner batch re-run of the same request was refused twice by the fleet (`batch_no_capacity` after the 600 s capacity wait each time) and host policy allows no local grid.
- **Note**: Result: corner `tt/3.300V/25C` pass, `i_leak_vdd` 1.035885e-11 A, which is the committed record's 10.36 pA for `tt_25c_3.30v` (`sim/bitcell-leakage/records/20261106-181600-e891f1c.md`) at that record's printed precision. Not a record: one corner, nominal only.
- **Note**: Not stored: `klt-sim-stdout.json` (byte-identical to `klt-sim-report.json`), the empty `klt-sim-stderr.log` (listed below), and the `out/` tree (empty: the request sets no `options.keep_artifacts`).

Check or fetch them from a fleet worker (`$KLT_ARTIFACT_BROKER` set):

```
klt artifact verify manifests/artifacts/bitcell-leakage-20261224-092138-be1ab6ca.manifest.json
klt artifact get manifests/artifacts/bitcell-leakage-20261224-092138-be1ab6ca.manifest.json#<name> -o <out>
```

| name | size (bytes) | sha256 |
|---|---:|---|
| `bitcell-leakage/20261224-092138-be1ab6ca/klt-sim-report.json` | 6268 | `e4949bb9fec9d6d2f88e9058f7dc43cf88cad2a0bac16e0a25f00df2cadf8266` |
| `bitcell-leakage/20261224-092138-be1ab6ca/request.json` | 814 | `78e2abdb515b4e402a2a3a3b6325636ae321d3d37a6e0b2ac9cad791ce4a17fc` |
| `klt-sim-stderr.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty, not stored) |
