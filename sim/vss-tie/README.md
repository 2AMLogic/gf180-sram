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

| Path | What it is |
|---|---|
| `records/<record-id>.md` | append-only: the initial-`vss` readings from the 27 committed untied logs, the one-corner tied/untied A/B at `ss_125c_2.97v`, and each corrected 27-corner metric against its prior record |
| `corners/<record-id>/<family>.<leg>.log` | the A/B units' engine streams (stdout, then stderr) -- the only place the untied `vss` values are printed |
| `<record-id>/<family>.<leg>/` | per A/B unit: `deck.spice` (the deck as run), `corner.inc`, `request.json`, `report.json` and the graded `reduced.json` |

## The A/B decks

Both legs of a family are the same deck plus the same probe cards, run by
`klt sim --backend local` (one unit per request) under the pinned run-directory
`.spiceinit` and the pinned PDK (`sim/lib/pdk_env.sh`):

- **untied** -- the committed composed deck of the record the correction
  supersedes (`sim/<experiment>/netlist-snapshots/20261117-12*.spice`), i.e.
  the fixture every pre-#950 write-margin and access-time number was taken
  on;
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

The committed `request.json` files reference their `units/` stage tree, which
is not committed. Re-stage with `sim/lib/deck_adapter.py build <family>
--corner ss:125:2.97`, replace the staged deck by the committed `deck.spice`
and submit that request with `klt sim <request> --backend local`; the
report's `deck_sha256` must equal the committed request's
`x_gf180_sram_adapter.composed_deck_sha256`. Grade with
`deck_adapter.py reduce <family> <report> --request <request>`.

## What the committed reports are

`report.json` is `klt sim`'s local report with host paths removed the way
`layout/reports/commit_report.py` removes them from layout reports (issue
#109's provenance-hygiene rule): the scratch run directory is replaced by the
helper's `{"path": null, "scope": "external"}` form and the engine's install
path by the engine name. Unit ids, statuses, exit codes, durations,
`deck_sha256` and the stream paths are as `klt sim` wrote them. `reduced.json`
is unmodified.
