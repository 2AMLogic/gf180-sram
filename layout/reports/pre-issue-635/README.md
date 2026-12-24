# layout/reports/pre-issue-635 -- frozen klt-0.6.0 array ERC baseline

Byte-for-byte snapshot of `layout/reports/erc-array-supply.json` as it stood
immediately before issue #635 regenerated it (`sha256:f0fd82f2...`, originally
minted in issue #159 under `klayout-tools==0.6.0` and `klayout==0.30.12`). It
follows the same archival convention as `sim/pex/pre-issue-498/` so the
original report and its `_note` remain preserved in-tree as historical evidence
after the live report path is replaced.

## Why it was replaced

When issue #159 minted this file under `klt 0.6.0`, `klt erc` did not yet carry
`--findings-only` or `--omit-antenna-tables`, so the raw report was ~30 MB
(16,640 `gates[]` rows plus 49,920 `coverage.skipped` and 16,640
`coverage.inapplicable` antenna entries). Step 5 of `layout/reports/generate.sh`
hand-abridged the file before committing it by truncating `gates[]` to its first
4 entries and replacing the antenna `coverage` arrays with placeholder strings:

- `coverage.checked`: `["<0 entries omitted as bulk -- see _note>"]`
- `coverage.skipped`: `["<49920 entries omitted as bulk -- see _note>"]`
- `coverage.inapplicable`: `["<16640 entries omitted as bulk -- see _note>"]`

The underlying array GDS (`sha256:c566b015...`) and supply spec
(`sha256:f4ff7786...`) did **not** change, and `erc_coverage` (connectivity)
was clean (`erc_finding_count: 0`, both `nwell_tie` and `substrate_tie`
checked). However, the placeholder strings violate the common v1 coverage
contract (`skipped`/`inapplicable` entries must be `{id, reason}` work records,
and a non-empty `checked` list contradicts `nothing_checked: true`). `klt
signoff` 0.8.0 lacked a per-part coverage gate on T1 item 11 and still graded
it `met`, whereas `klt signoff` 0.10.0 rejects item 11 as `unmet` /
`malformed_coverage` (`skipped: work records require id and reason and disallow
extra fields`).

The live [`../erc-array-supply.json`](../erc-array-supply.json) is now minted
verbatim by the pinned `klayout-tools==0.8.0` via `./layout/reports/generate.sh
--erc` (`--findings-only --omit-antenna-tables`) with no hand-editing and valid
machine-readable coverage records. The complete unabridged ~30 MB full report
from the non-`--findings-only` step-5 command (retaining all 16,640 `gates[]`
and all 49,920 + 16,640 per-gate-level antenna coverage records) is stored in
the fleet artifact store and pinned by
[`../erc-array-full.manifest.json`](../erc-array-full.manifest.json); see
[`../README.md`](../README.md) for retrieval and digest-verification commands.
