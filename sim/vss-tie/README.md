# sim/vss-tie -- the bitcell VSS tie (issue #950)

Five testbenches that include `design/netlist/bitcell_6t.spice` flat, or
instantiate it behind a `.SUBCKT` wrapper, never drove the cell's `VSS` net:
`sim/write-margin/testbench/tb_write_margin.spice`, both
`sim/access-time/testbench/` benches and both `sim/pex/write-margin/testbench/`
legs. With no source on that net the cell's NMOS sources floated, and the
initial transient solution in the committed write-margin logs shows `vss`
between 0.21854 V and 0.952301 V at t = 0 across the 27 corners (highest at
-40 C, lowest at 125 C). During the access it moves further: the one-corner
probes below measured it at 1.55 V to 2.45 V on a 2.97 V supply during a
read. Since #950 each bench carries one `VVSS VSS 0 DC 0` source; circuit,
thresholds, stimuli and search are otherwise unchanged, and no spec value
moved.

This directory holds the evidence of that fixture correction and nothing
else. It is **not** a characterization family: `render_signoff_table.py` and
`mint_sim_envelope.py` do not read it, and the corrected 27-corner numbers
are the superseding records under `sim/write-margin/records/`,
`sim/access-time/records/` and `sim/pex/write-margin/records/`.

Use the [superseding comparison](records/20261222-143535-cf8844d0.md) for the
grid-wide WTV and read-time extrema. The [probe record](records/20261222-131644-5fd05e0a.md)
contains the original measurements and per-corner tables.

| Path | What it is |
|---|---|
| `records/<record-id>.md` | the original probe record and its append-only correction to the worst-case comparisons |
| `corners/<record-id>/<family>.<leg>.log` | the A/B units' engine streams (stdout, then stderr) -- the only place the untied `vss` values are printed |
| `<record-id>/<family>.<leg>/` | per A/B unit: `deck.spice` (the deck as run), `corner.inc`, `request.json`, `report.json` and the graded `reduced.json` |

## The A/B decks

Both legs of a family are the same deck plus the same probe cards, run by
`klt sim --backend local` (one unit per request) under the pinned run-directory
`.spiceinit` and the pinned PDK (`sim/lib/pdk_env.sh`):

- **untied** -- the committed composed deck of the record the correction
  supersedes (`sim/<experiment>/netlist-snapshots/20261117-12*.spice`) for
  the ratified write-margin, read-access or write-access bench;
- **tied** -- `sim/lib/deck_adapter.py build` of the same family at the same
  commit, which composes the committed testbench with its `VVSS` source;
- the probes are netlist-level `.meas tran` cards on `v(vss)`, inserted
  before `.control`: the write-margin bench reports the minimum over the
  preset write, the value at the end of the idle gap, and the minimum and
  end value over the trial window (one set per transient, so 16 sets); the
  access-time benches report the value just before the wordline rises, the
  minimum and maximum over the access, and the end value. They observe only:
  each leg's graded `RESULT:` line equals the same deck's value without the
  probes (untied: the superseded record's committed value; tied: the
  superseding fleet record's value at this corner).

## Re-run

From the repository root, choose a family (`write-margin`, `read-access` or
`write-access`) and a leg (`tied` or `untied`). Each committed probe request
names its deck relative to the request file. Build the support files for that
corner, then place the probe deck at that path and its request beside `units/`.
Use the same request to run and grade the probe.

```bash
set -e
family=read-access
leg=untied
probe="sim/vss-tie/20261222-131644-5fd05e0a/$family.$leg"
stage=$(mktemp -d)
source sim/lib/pdk_env.sh
export PDK_ROOT="$(dirname "$GF180_VARIANT_DIR")"

python3 sim/lib/deck_adapter.py build "$family" --corner ss:125:2.97 \
  --stage-dir "$stage" --request-out "$stage/uninstrumented.json"
cp "$probe/request.json" "$stage/request.json"
deck=$(jq -r '.decks[0].deck' "$stage/request.json")
cp "$probe/deck.spice" "$stage/$deck"

klt sim "$stage/request.json" --backend local -o "$stage/run" \
  --format json > "$stage/report.json"
python3 sim/lib/deck_adapter.py reduce "$family" "$stage/report.json" \
  --request "$stage/request.json" --outdir "$stage/run" --json-out "$stage/reduced.json"
cmp "$stage/reduced.json" "$probe/reduced.json"
```

## What the committed reports are

`report.json` is `klt sim`'s local report with host paths removed the way
`layout/reports/commit_report.py` removes them from layout reports (issue
#109's provenance-hygiene rule): the scratch run directory is replaced by the
helper's `{"path": null, "scope": "external"}` form and the engine's install
path by the engine name. Unit ids, statuses, exit codes, durations,
`deck_sha256` and the stream paths are as `klt sim` wrote them. `reduced.json`
is unmodified.
