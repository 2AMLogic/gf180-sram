# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-31

- **PR #296**: Bump Repo Skills 0.24.7 -> 0.25.1

### 2026-10-29

- **PR #289**: fix(sim): find repo root by .git marker instead of parents[2]
- **Issue #287** (closed): Signoff scripts default repo root to parents[2], wrong if relocated deeper than sim/lib/
- **PR #283**: ci: add drift check for tracked generated array schematics
- **Issue #274** (closed): Stop tracking generated array schematics (sram_256x32_array.sch, sram_64x128_array.sch): ~180k lines of regenerable output

### 2026-10-28

- **PR #286**: feat(signoff): bind array GDS to T1 item 2 via generic layout envelope
- **Issue #284** (closed): T1 item 2 (layout): replace the DRC-report placeholder with an artifact-anchored envelope binding sram_256x32_array.gds
- **PR #280**: signoff: cite artifact-anchored generic wrappers for T1 items 1, 9, 10
- **Issue #277** (closed): Signoff items 1, 9, 10 unmet (wrong_kind) under klt 0.8.0
- **Issue #278** (closed): Publish full-macro LEF/GDS (and Liberty) for the 1RW 256x32 pin list

### 2026-10-27

- **PR #276**: chore: bump pinned klayout-tools to 0.8.0 and re-grade signoff
- **Issue #275** (closed): Bump klayout-tools pin 0.6.0, 0.7.0 → 0.8.0
- **PR #174**: feat(sim): pin open_pdks f6eeac7 and reject mismatched PDK trees

### 2026-10-26

- **PR #270**: docs(sim): cite the tool-side tracker for the deck-mode executor blocker

### 2026-10-23

- **Issue #266** (closed): snm_extract.py over-reads SNM: vertical gap, not inscribed square
- **PR #259**: ci: pin Node to 22.23.4 (Node 20 is end-of-life)
- **Issue #258** (closed): security: pin CI Node to 22.23.4 (node-version 20 is end-of-life)

### 2026-10-21

- **PR #251**: Bump Repo Skills 0.24.3 -> 0.24.7
- **PR #249**: layout: draw sram_ctrl and col_decode, DRC clean and LVS-matched at block level
- **Issue #246** (closed): Layout the sram_ctrl and col_decode blocks (block-level DRC and LVS)
- **PR #244**: layout: draw the row decoder and wordline-driver strip
- **Issue #204** (closed): Draw row decoder and wordline driver layout, pitch-matched to the array
- **PR #228**: sim: wordline RC gate fails for the left-fed 4:1 row; propose superseding decision

### 2026-10-20

- **PR #241**: ci: pin setup-python to 3.12 so klayout installs from wheels
- **Issue #239** (closed): CI: signoff job fails installing klayout-tools==0.7.0 when setup-python '3.x' resolves to 3.15 (no klayout wheel)
- **PR #238**: feat(sim): add offline Monte Carlo deck-mode adapter
- **PR #233**: feat(sim): offline klt deck-mode adapter for the 27-corner grid
- **PR #236**: refactor(sim): inline PDK identity dict and remove env_provenance shim
- **Issue #235** (closed): Remove sim/lib/env_provenance.py: single-use shim for a klt subcommand that now exists

### 2026-10-18

- **PR #226**: refactor: drop local-only macro smoke flavor in favor of klt sim
- **Issue #224** (closed): Retire local-only macro-smoke testbench flavor; the klt twin supersedes it
- **PR #221**: feat: draw the column path (precharge and I/O slices) from the netlists
- **Issue #205** (closed): Draw column periphery layout (precharge, mux, sense amp, write driver)
- **PR #220**: feat: sweep control pulse and macro smoke over all 27 corners
- **Issue #217** (closed): Sweep macro-smoke and control-pulse testbenches across the 27-corner PVT set via klt sim
- **PR #219**: feat: add 64x128 bitcell array layout for the 4:1 organization
- **PR #216**: feat: add periphery netlists, 4:1 array and macro top with write/read smoke sim
- **Issue #203** (closed): Periphery schematics, netlists and macro top netlist for the 1RW macro
- **PR #214**: fix: measure SNM as inscribed-square side, not vertical curve gap
- **Issue #213** (closed): snm_extract.py reports the largest vertical gap, not the inscribed square (over-reads SNM)
- **PR #210**: docs(spec): add periphery architecture, floorplan, and pin placement record
- **Issue #202** (closed): Periphery architecture and floorplan record for the 1RW macro
- **PR #208**: docs(spec): fix macro interface details and Liberty corner names
- **Issue #198** (closed): Ratify 1RW macro interface details and Liberty corner naming (spec decision record)

### 2026-10-17

- **PR #195**: chore(signoff): re-grade T1 verdict on klayout-tools 0.7.0
- **Issue #194** (closed): Re-grade the T1 verdict of record on klayout-tools 0.7.0 (grader pin is still 0.6.0)
- **PR #192**: refactor: table-drive derived-file freshness checks in check_evidence_format
- **Issue #191** (closed): Simplify check_evidence_format.py: collapse three copy-pasted freshness checks into one
- **PR #186**: chore(layout): remove no-op LVS reference rewrite script
- **Issue #185** (closed): Remove layout/lvs_reference.py: documented no-op bulk-net rewrite
- **PR #183**: chore(views): drop LEF-abstract wrapper, regenerate with released klt 0.6.0
- **Issue #182** (closed): Remove views/run_lef_abstract.py: upstream klayout-tools#1613 is closed

### 2026-10-16

- **PR #176**: Bump Repo Skills 0.24.1 -> 0.24.3

### 2026-10-15

- **PR #170**: Bump Repo Skills 0.19.5 -> 0.24.1
- **PR #168**: loom: unpin curator.md and guard-loom-workflow.sh (2am#4345 Q7)

### 2026-10-13

- **PR #166**: chore(loom): drop onIdle [auditor] — follow the fleet idle-role setting
- **Issue #140** (closed): README: embed the fleet burndown chart (one line)

### 2026-10-09

- **PR #163**: T1 item 11: ties[] in the array supply spec, ERC re-mint, compound ERC + LVS citation
- **Issue #159** (closed): T1 item 11: declare ties[] in the array supply spec, re-run klt erc, and cite the ERC and LVS reports together

### 2026-10-08

- **Issue #158** (closed): T1 item 11: move the signoff grader pin from klt 0.5.0 to the released 0.6.0 so the power-delivery row is graded
- **PR #161**: chore(signoff): grade with released klt 0.6.0 and retire the vendored checklist
- **Issue #150** (closed): Guard-decision review: rm-scope-unresolved-var never got its own #3898 review, propose keep-flagged

### 2026-10-03

- **Issue #144** (closed): Guard telemetry review 2026-09-28: all four logged patterns confirmed correct denials (keep flagged)
- **Issue #126** (closed): OPERATOR: bronze (T1) grant decision — 10/10 read since 2026-08-22, all holes closed, item 11 now outstanding
- **PR #155**: Record bronze (T1) grant; re-cite items 1, 2, 9, 10 (#126)

