#!/usr/bin/env python3
"""Offline tests for sim/lib/mint_records.py, which writes the Monte Carlo records.

No ngspice, PDK, fleet or real `klt`. The draws are stubs, planned by the real
`mc-build` and graded by the real `mc-reduce`; no value here is a measurement.

Run: python3 sim/lib/test_mint_records.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import doctest
import io
import itertools
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_adapter as da  # noqa: E402
import mint_corner_records as mcr  # noqa: E402
import mint_records as mr  # noqa: E402

FAMILY, KEY, META = "write-margin", "write_trip_voltage_v", "x_gf180_sram_adapter"
SS, TT = "ss_125c_3.63v", "tt_25c_3.30v"
NOW = datetime(2027, 1, 2, 8, 4, 5, tzinfo=timezone(timedelta(hours=5)))  # 03:04:05 UTC
RID = "20270102-030405-abc1234"
PDK = {"variant": "gf180mcuD", "version": "f6eeac7", "design_inc_rel": "d.ngspice", "model_file_rel": "m.ngspice"}
GIT_SHORT_SHA = mcr.git_short_sha

# What each stub draw prints; any other draw prints 1.5 V.
DRAWS = {(SS, "mm", 1): "RESULT-ERROR: no trip", (SS, "mm", 3): "RESULT: other = 1.5",
         (SS, "ctrl", 0): f"RESULT: {KEY} = 1.25", (SS, "ctrl", 2): f"RESULT: {KEY} = 9\nRESULT-ERROR: late",
         (SS, "nc", 0): f"RESULT: {KEY} = -0.5", (TT, "nc", 0): ""}

STUB_KLT = """#!/usr/bin/env sh
if [ "$1" = --version ]; then echo "klt 0.0.0-stub"; exit 0; fi
[ "$1 $3 ${PWD##*/}" = "yield --format yield-reports" ] && cp "$2" "$0.graded-$4" || exit 9
case "$2" in ../samples/*) ;; *) exit 9 ;; esac
if [ -f "$0.$4" ]; then cat "$0.$4"; else echo "no $4 today" >&2; exit 3; fi
"""

# The record of campaign(). `...` stands for fixed prose; the rest is this run's data.
RECORD = f"""# MC/yield record `{RID}`

- **Record ID**: `{RID}`
- **Kind**: Monte Carlo mismatch campaign + `klt yield` report ...
- **Claim**: spec/sram.md Characterization -- write margin, as write trip voltage (Monte Carlo ...)
- **Testbench**: `sim/write-margin/testbench/tb_write_margin.spice`
- **Netlist provenance**: schematic...
- **Corner matrix run**: 2 corner points from ... (`{SS}`, `{TT}`) -- ... `sim/write-margin/records/`, ...
- **Statistical convention**: Monte Carlo, per-instance device mismatch only (`sw_stat_mismatch=1`; `delvto='mis_vth*sw_stat_mismatch' / mulu0='1-mis_k*sw_stat_mismatch' per nfet_03v3/pfet_03v3 instance`). ...
- **Seed**: `7` (base). Per-sample seed = sha256(base_seed:corner_id:kind:sample_index), truncated to a positive 31-bit integer; delivered to ngspice as `.options seed=<derived>, one independent ngspice invocation per sample`.
- **Sample count**: 4 mismatch samples per corner, 3 determinism-control samples per corner, 1 negative-control samples per corner.
- **Spec limits**: `min = 0.0` V -- spec/sram.md 'Characterization' -- read SNM / hold SNM / write margin must be strictly positive at every corner. ...
- **PDK**: `gf180mcuD`, open_pdks `f6eeac7` (issue #173 pin, `sim/lib/pdk_pin.txt`) -- **`klt`**: `klt 0.0.0-stub` -- **git**: `abc1234`
- **Engine environment**: pinned run-directory .spiceinit ...; `.spiceinit` sha256 `{da._sha256(da.SPICEINIT_TEXT.encode())}`
- **`klt yield` overall status**: `reported` (exit code 0)
- **Timestamp / author**: 2027-01-02T03:04:05Z / agent-builder
- **Supersedes**: 20260817-000000-0000000 (why)
- **Transport grading note**: 1 known-bad negative-control draw(s) aborted ... counted above. No mismatch or determinism-control draw is implicated.

## Per-corner result (verbatim from the `klt yield` JSON report)

| Corner | N | errored | mean (V) | stddev (V) | empirical yield, 95% lower bound | Cpk | sigma-to-spec | sample-size verdict | negative control |
|---|---|---|---|---|---|---|---|---|---|
| `{SS}` | 2 | 2 | 1.5 | 0.0123457 | 0.9 | 4.25 | 12 | sufficient | detected |
| `{TT}` | 4 | 0 | 2.5 | 0.0123457 | 0.9 | 4.25 | 12 | sufficient | detected |

`errored` counts draws that produced no usable measurement ...

## Determinism control (mismatch off)

...

| Corner | N | errored | distinct value(s) (V) | verdict |
|---|---|---|---|---|
| `{SS}` | 2 | 1 | 1.25, 1.5 | **NOT PINNED** |
| `{TT}` | 3 | 0 | 1.5 | PINNED |

## Negative control

Deliberate defect: **known-bad variant: sw_stat_mismatch=6 (6x the PDK's per-instance Vt/current-factor mismatch sigma), VDD=0.60 V (below spec/sram.md's ratified 2.97 V minimum)**, drawn ...

## `klt yield` run-level warnings

- first warning
- second warning

## Links

- Sample-set document: [`sim/write-margin/mc/samples/{RID}.json`](../samples/{RID}.json)
- `klt yield` JSON report: [`sim/write-margin/mc/yield-reports/{RID}.json`](../yield-reports/{RID}.json)
- `klt yield` text report: [`sim/write-margin/mc/yield-reports/{RID}.txt`](../yield-reports/{RID}.txt)
- Per-draw seeds and error reasons: ... `manifests/artifacts/{FAMILY}-mc-{RID}.manifest.json` (manifests/README.md)
- Deterministic 27-corner records for the same claim: `sim/write-margin/records/`

## Reproduce

```bash
# deck-mode path ...
python3 sim/lib/deck_adapter.py mc-build write-margin \\
  --corner ss:125:3.63 \\
  --corner tt:25:3.30 \\
  --n 4 --n-control 3 --n-nc 1 \\
  --nc-mismatch-scale 6 --nc-vdd 0.60 \\
  --seed 7 \\
  --stage-dir <scratch>/write-margin --request-out <scratch>/write-margin/write-margin.json
# then: klt sim --batch-set <scratch>/write-margin/write-margin.json --wait-for-capacity 600 ...
# and:  python3 sim/lib/deck_adapter.py mc-reduce <family> <request> <report> ...
```

Minted by `sim/lib/mint_records.py` ({RID} (sim/lib/mint_records.py)); grading by `deck_adapter.py mc-reduce` ...

## `klt yield` text report (verbatim)

```
stub text report
  second line
```
"""


def campaign(corners=("ss:125:3.63", "tt:25:3.30"), **options):
    """(request, grading) of a two-corner campaign whose draws print DRAWS."""
    options = {"n": 4, "n_control": 3, "n_nc": 1, "seed": 7, "nc_mismatch_scale": 6.0, "nc_vdd": "0.60", **options}
    with tempfile.TemporaryDirectory() as d:
        request = da.build_mc_request(FAMILY, Path(d, "stage"), list(corners), **options)
        units = []
        for unit in request[META]["units"]:
            text = DRAWS.get((unit["corner_id"], unit["kind"], unit["index"]), f"RESULT: {KEY} = 1.5")
            run = Path(d, unit["id"])
            run.mkdir()
            (run / "stdout.bin").write_text(text + "\n")
            (run / "stderr.bin").write_text("")
            units.append({"id": unit["id"], "status": "pass", "exit_code": 0, "timed_out": not text,
                          "stdout": f"{unit['id']}/stdout.bin", "stderr": f"{unit['id']}/stderr.bin",
                          "missing_outputs": [], "deck_sha256": request[META]["composed_deck_sha256"]})
        grading = da.reduce_mc_report(FAMILY, request, {"mode": "decks", "status": "pass", "units": units}, outdir=Path(d))
    return json.loads(json.dumps([request, grading]))


def yield_report(key=KEY):
    """`klt yield`'s JSON for campaign(), its corners in the other order."""
    return {"payload": {"status": "reported", "warnings": ["first warning", "second warning"], "measurements": [
        {"name": f"{key}@{cid}", "yield": {"empirical": {"confidence_interval": {"low": 0.9}}},
         "capability": {"cpk": 4.25, "sigma_to_spec": 12}, "distribution": {"mean": mean, "stddev": 0.0123456789},
         "sample_size": {"verdict": "sufficient"}, "negative_control": {"verdict": "detected"}}
        for cid, mean in ((TT, 2.5), (SS, 1.5))]}}


class Mint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.campaign = campaign()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.repo = Path(tmp.name), Path(tmp.name, "repo")
        self.mc = self.repo / "sim/write-margin/mc"
        self.request, self.grading = copy.deepcopy(self.campaign)
        self.klt = self.tmp / "klt"
        self.klt.write_text(STUB_KLT)
        self.klt.chmod(0o755)
        self.klt_prints(json.dumps(yield_report()))
        # Every Git lookup answers differently, so a mint that looks twice disagrees with itself.
        shas = (f"{n:07x}" for n in itertools.count(0xABC1234))
        for patcher in (patch.object(mr, "pdk_identity", lambda: dict(PDK)), patch.dict(os.environ, KLT=str(self.klt)),
                        patch.object(mcr, "git_short_sha", Mock(side_effect=shas)),
                        patch.object(mr, "datetime", SimpleNamespace(now=lambda tz=None: NOW.astimezone(tz) if tz else NOW))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def klt_prints(self, json_text, text="stub text report\n  second line\n"):
        """Set what the stub prints per format; None makes that format fail."""
        for fmt, output in (("json", json_text), ("text", text)):
            path = Path(f"{self.klt}.{fmt}")
            path.unlink(missing_ok=True)
            if output is not None:
                path.write_text(output)

    def mint(self, *argv, family=FAMILY):
        """Run `mint_records.py mc` on self.request and self.grading; its stdout."""
        paths = [self.tmp / "request.json", self.tmp / "reduced.json"]
        for path, doc in zip(paths, (self.request, self.grading)):
            path.write_text(json.dumps(doc))
        out = io.StringIO()
        with patch.object(mr, "mint_mc", partial(mr.mint_mc, repo_root=self.repo)), redirect_stdout(out):
            self.assertEqual(mr.main(["mc", family, "--request", str(paths[0]), "--reduced", str(paths[1]), *argv]), 0)
        return out.getvalue()

    def files(self):
        return {str(p.relative_to(self.repo)): p.read_bytes() if p.is_file() else None for p in self.repo.rglob("*")}

    def refused(self, message, *argv, error=SystemExit):
        """The mint stops with exactly `message` and changes no file."""
        before = self.files()
        with self.assertRaises(error) as caught:
            self.mint(*argv)
        if message is not None:
            self.assertEqual(str(caught.exception), message)
        self.assertEqual(self.files(), before)

    def assertRecord(self, want, got):
        checker, example = doctest.OutputChecker(), doctest.Example("", want)
        if not checker.check_output(want, got, doctest.ELLIPSIS):
            self.fail(checker.output_difference(example, got, doctest.REPORT_NDIFF))

    def test_a_campaign_becomes_four_files(self):
        with patch.dict(os.environ, KLT="/nonexistent"):
            out = self.mint("--klt", str(self.klt), "--supersedes", "20260817-000000-0000000 (why)")
        paths = [self.mc / p for p in (f"samples/{RID}.json", f"yield-reports/{RID}.json", f"yield-reports/{RID}.txt",
                                       f"records/{RID}.md")]
        self.assertEqual(out, "".join(f"wrote {p}\n" for p in paths) + f"record-id: {RID}\n")
        self.assertEqual({p for p in self.repo.rglob("*") if p.is_file()}, set(paths))
        samples, report, text, record = (p.read_text() for p in paths)
        self.assertRecord(RECORD, record)
        self.assertEqual((report, text), (json.dumps(yield_report()), "stub text report\n  second line\n"))
        for fmt in ("json", "text"):
            self.assertEqual(Path(f"{self.klt}.graded-{fmt}").read_text(), samples)
        self.assertEqual(json.loads(samples), {"measurements": self.grading["measurements"], "provenance": {
            "record_id": RID, "claim": mr.MC_CLAIMS[FAMILY], "key": KEY, "seed": 7, "corners": [SS, TT],
            "testbench": "sim/write-margin/testbench/tb_write_margin.spice",
            "n_mismatch": 4, "n_determinism_control": 3, "n_negative_control": 1,
            "negative_control_description": "known-bad variant: sw_stat_mismatch=6 (6x the PDK's per-instance "
            "Vt/current-factor mismatch sigma), VDD=0.60 V (below spec/sram.md's ratified 2.97 V minimum)",
            "spec_limits": {"min": 0.0, "source": mr.SPEC_LIMITS_SOURCE},
            "mismatch": {
                "switch": "sw_stat_mismatch", "model_file": "m.ngspice",
                "mechanism": "delvto='mis_vth*sw_stat_mismatch' / mulu0='1-mis_k*sw_stat_mismatch' per nfet_03v3/pfet_03v3 instance",
                "seeding": ".options seed=<derived>, one independent ngspice invocation per sample",
                "seed_derivation": "sha256(base_seed:corner_id:kind:sample_index), truncated to a positive 31-bit integer"},
            "pdk": {"variant": "gf180mcuD", "version": "f6eeac7",
                    "source": "sim/lib/pdk_env.sh resolution (GF180_PDK_PATH / PDK_ROOT+PDK / standard install prefix)"},
            "klt_version": "klt 0.0.0-stub", "git_sha": "abc1234",
            "engine_environment": "pinned run-directory .spiceinit staged per deck unit (issue #338; spec/environment-pin-decision.md)"}})

    def test_what_a_campaign_or_report_leaves_out_is_stated(self):
        self.request, self.grading = campaign(n_control=0, n_nc=0, nc_vdd=None)
        self.klt_prints(json.dumps({"measurements": [{"name": f"{KEY}@{cid}"} for cid in (SS, TT)]}))
        self.mint()
        record = (self.mc / f"records/{RID}.md").read_text()
        self.assertEqual(json.loads((self.mc / f"samples/{RID}.json").read_text())["provenance"]["negative_control_description"],
                         "known-bad variant: sw_stat_mismatch=6 (6x the PDK's per-instance Vt/current-factor mismatch sigma)")
        self.assertRecord(f"""...
- **`klt yield` overall status**: `n/a` (exit code 0)
- **Timestamp / author**: ...
- **Supersedes**: (none -- first record for this claim)

## Per-corner result ...
| `{SS}` | 2 | 2 | n/a | n/a | n/a | n/a | n/a | n/a | none declared |
| `{TT}` | 4 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | none declared |
...
| `{SS}` | 0 | 0 | (none) | **NOT PINNED** |
| `{TT}` | 0 | 0 | (none) | **NOT PINNED** |

## Negative control

None declared for this campaign -- ...

## `klt yield` run-level warnings

- (none)

## Links
...
  --nc-mismatch-scale 6 \\
...""", record)

    def test_a_control_with_only_errored_draws_is_not_pinned(self):
        with patch.dict(DRAWS, {(SS, "ctrl", i): "RESULT-ERROR: no trip" for i in range(4)}):
            self.request, self.grading = campaign(n_control=4, n_nc=0)
        self.assertEqual(self.grading["overall"], "recorded")
        self.mint()
        record = (self.mc / f"records/{RID}.md").read_text()
        self.assertIn(f"| `{SS}` | 0 | 4 | (none) | **NOT PINNED** |", record)
        self.assertIn(f"| `{TT}` | 4 | 0 | 1.5 | PINNED |", record)

    def test_corners_keep_the_order_they_were_requested_in(self):
        self.request, self.grading = campaign(corners=("tt:25:3.30", "ss:125:3.63"))
        self.mint()
        self.assertEqual(json.loads((self.mc / f"samples/{RID}.json").read_text())["provenance"]["corners"], [TT, SS])
        self.assertRecord(f"""...(`{TT}`, `{SS}`) ...
| `{TT}` | 4 | 0 | 2.5 |...
| `{SS}` | 2 | 2 | 1.5 |...
| `{TT}` | 3 | 0 | 1.5 | PINNED |
| `{SS}` | 2 | 1 | 1.25, 1.5 | **NOT PINNED** |
...
  --corner tt:25:3.30 \\
  --corner ss:125:3.63 \\
...""", (self.mc / f"records/{RID}.md").read_text())

    def test_a_long_klt_yield_text_report_is_kept_whole(self):
        text = "".join(f"line {n} of a text report as long as the committed ones\n" for n in range(200))
        self.klt_prints(json.dumps(yield_report()), text)
        self.mint()
        self.assertEqual((self.mc / f"yield-reports/{RID}.txt").read_text(), text)
        self.assertRecord(f"...\n## `klt yield` text report (verbatim)\n\n```\n{text}```\n", (self.mc / f"records/{RID}.md").read_text())

    def test_each_family_mints_under_the_adapters_directory_and_key(self):
        source = json.dumps([self.request, self.grading])
        for family, key in (("read-snm", "read_snm_v"), ("hold-snm", "hold_snm_v"), (FAMILY, KEY)):
            moved = f"moved-{family}"
            with self.subTest(family), patch.dict(da.FAMILIES, {family: (f"sim/{moved}", *da.FAMILIES[family][1:])}):
                self.request, self.grading = json.loads(source.replace(KEY, key).replace(FAMILY, family))
                del self.grading["key"]
                self.klt_prints(json.dumps(yield_report(key)))
                self.mint("--record-id", RID, family=family)
                mc = self.repo / f"sim/{moved}/mc"
                provenance = json.loads((mc / f"samples/{RID}.json").read_text())["provenance"]
                self.assertEqual((provenance["key"], provenance["claim"]), (key, mr.MC_CLAIMS[family]))
                self.assertIn(family.split("-")[0], provenance["claim"])
                self.assertRecord(f"""...`sim/{moved}/records/`, ...
| `{SS}` | 2 | 2 | 1.5 |...
| `{TT}` | 3 | 0 | 1.5 | PINNED |
...`manifests/artifacts/{family}-mc-{RID}.manifest.json`...
- Deterministic 27-corner records for the same claim: `sim/{moved}/records/`
...mc-build {family} \\
...<scratch>/{moved} --request-out <scratch>/{moved}/{moved}.json
...""", (mc / f"records/{RID}.md").read_text())
        self.assertEqual(len(list(self.repo.rglob("*.md"))), 3)

    def test_a_family_without_a_claim_is_not_offered(self):
        for family in sorted(set(da.MC_KEYS) - {"read-snm", "hold-snm", FAMILY}):
            with self.subTest(family), redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                self.mint(family=family)
            self.assertIn(f"invalid choice: '{family}'", err.getvalue())

    def test_a_request_or_grading_for_something_else_is_refused(self):
        other = f"request is not a Monte Carlo request for {FAMILY!r}"
        for message, edit in (
            (other, lambda r, g: r.pop(META)),
            (other, lambda r, g: r[META].update(campaign="corners")),
            (other, lambda r, g: r[META].update(family="read-snm")),
            ("reduced grading is for family 'read-snm', not 'write-margin'", lambda r, g: g.update(family="read-snm")),
            ("coverage errors in grading: ['seed drift']", lambda r, g: g.update(coverage_errors=["seed drift"])),
        ):
            with self.subTest(message):
                self.request, self.grading = copy.deepcopy(self.campaign)
                edit(self.request, self.grading)
                self.refused(message)

    def test_every_declared_draw_needs_its_result_and_seed(self):
        for kind, n in (("mm", 4), ("ctrl", 3), ("nc", 1)):
            def count(k, missing):
                return f"{SS} {kind}: {k} draw(s) where the request declares {n} (missing sample indices: {missing})"

            def seeds(k, draws=n):
                return f"{SS} {kind}: {k} seed(s) for {draws} draw(s)"

            for message, edit in (
                (count(n - 1, [0]), lambda b: (b["samples"].pop(0), b["seed_labels"].pop(0))),
                (count(n - 1, [n - 1]), lambda b: (b["samples"].pop(), b["seed_labels"].pop())),
                (count(n + 1, []), lambda b: (b["samples"].append(b["samples"][0]), b["seed_labels"].append("s"))),
                (count(n, [n - 1]), lambda b: b["samples"][-1].__setitem__(0, 7)),
                (count(n - 1, [0]) + "; " + seeds(n, n - 1), lambda b: b["samples"].pop(0)),
                (seeds(n - 1), lambda b: b["seed_labels"].pop()),
                (seeds(n - 1), lambda b: b["seed_labels"].__setitem__(0, None)),
                (count(0, list(range(n))), lambda b: self.grading["batches"][SS].pop(kind)),
            ):
                with self.subTest(message):
                    self.request, self.grading = copy.deepcopy(self.campaign)
                    self.grading["infra_failures"] = []
                    edit(self.grading["batches"][SS][kind])
                    self.refused("incomplete grading, nothing written: " + message)
        for batches, error in (({"mm": None}, TypeError), ([], AttributeError), ("malformed", AttributeError)):
            with self.subTest(batches):
                self.grading["batches"][SS] = batches
                self.refused(None, error=error)
        self.request[META]["n_mismatch"] = 9
        del self.grading["batches"][SS]
        with self.assertRaisesRegex(SystemExit, rf"{SS} mm: 0 .* \[0, 1, 2, 3, 4\]\); {SS} ctrl: 0 .*; {SS} nc: 0 .*; {TT} mm: 4 "):
            self.mint()

    def test_an_engine_failure_must_be_an_errored_negative_control_draw(self):
        units = self.request[META]["units"]
        timed_out, = self.grading["infra_failures"]
        self.assertEqual(timed_out, {"id": da.mc_unit_id(TT, "nc", 0), "reason": "engine timed out"})
        for kind in ("mm", "ctrl"):  # errored too, at the index of the errored nc draw
            self.grading["batches"][TT][kind]["samples"][0][2] = ["engine timed out"]
        for uid in (da.mc_unit_id(SS, "nc", 0), da.mc_unit_id(TT, "mm", 0), da.mc_unit_id(TT, "ctrl", 0), "not in the request"):
            with self.subTest(uid):
                failure = {"id": uid, "reason": "engine timed out"}
                self.grading["infra_failures"] = [timed_out, failure]
                self.refused(f"infra failures not accounted as counted negative-control errored draws: {[failure]}")
        self.grading["infra_failures"] = [{"reason": "engine timed out"}]
        self.refused("infra failures not accounted as counted negative-control errored draws: [{'reason': 'engine timed out'}]")
        # A unit is found by its ID in the request; the ID itself is never parsed.
        next(u for u in units if u["id"] == timed_out["id"])["id"] = "any id"
        self.grading["infra_failures"] = [{**timed_out, "id": "any id"}]
        self.mint()

    def test_an_snm_draw_that_loses_both_decks_counts_once(self):
        units = da.mc_plan("read-snm", ["tt:25:3.30"], n=0, n_control=0, n_nc=2, seed=7)
        failures = [{"id": u["id"], "reason": "no sweep"} for u in units[:3]]  # both decks of draw 0, one of draw 1
        batches = {TT: {"nc": {"samples": [[0, {}, ["no sweep"]], [1, {}, ["no sweep"]]]}}}
        self.assertEqual(mr._check_infra_accounted({META: {"units": units}}, {"batches": batches, "infra_failures": failures}), 2)

    def test_a_failed_or_unusable_klt_yield_report_is_refused(self):
        good = json.dumps(yield_report())
        unnamed = "klt yield JSON contains an unnamed measurement"
        for message, *printed in (
            ("klt yield --format json exited 3: no json today", None),
            ("klt yield --format text exited 3: no text today", good, None),
            ("invalid klt yield JSON: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)", "{"),
            ("klt yield JSON lacks a measurements list", "[]"),
            ("klt yield JSON lacks a measurements list", '{"payload": []}'),
            ("klt yield JSON lacks a measurements list", '{"payload": {}}'),
            (unnamed, '{"measurements": [1]}'),
            (unnamed, '{"measurements": [{"name": 1}]}'),
            (f"klt yield JSON lacks the requested measurement '{KEY}@{SS}'", good.replace(SS, "ff_25c_3.30v")),
        ):
            with self.subTest(message, printed=printed):
                self.klt_prints(*printed)
                self.refused(message)

    def test_an_unreadable_klt_version_or_git_sha_is_refused(self):
        broken = self.tmp / "broken"
        broken.write_text("#!/usr/bin/env sh\necho stub version failure >&2\nexit 3\n")
        broken.chmod(0o755)
        with self.assertRaisesRegex(SystemExit, "stub version failure"):
            self.mint("--klt", str(broken))
        with patch.object(mcr, "git_short_sha", GIT_SHORT_SHA), patch.dict(os.environ, GIT_DIR=str(self.tmp / "no-git")):
            with self.assertRaisesRegex(SystemExit, "not a git repository"):
                self.mint("--record-id", RID)
        self.assertFalse(self.repo.exists())

    def test_a_used_record_id_is_refused_before_klt_grades(self):
        for path in (f"{self.mc}/samples/{RID}.json", f"{self.mc}/yield-reports/{RID}.json", f"{self.mc}/yield-reports/{RID}.txt",
                     f"{self.mc}/records/{RID}.md", f"{self.mc}/raw-logs/{RID}/",
                     f"{self.repo}/manifests/artifacts/{FAMILY}-mc-{RID}.manifest.json",
                     f"{self.repo}/manifests/artifacts/{FAMILY}-mc-{RID}.summary.md"):
            with self.subTest(path):
                shutil.rmtree(self.repo, ignore_errors=True)
                Path(path).parent.mkdir(parents=True)
                Path(path).mkdir() if path.endswith("/") else Path(path).write_text("existing evidence")
                self.refused(self.occupied(Path(path)), "--record-id", RID)
                self.assertFalse(Path(f"{self.klt}.graded-json").exists())

    def test_a_samples_directory_outside_the_repo_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.mc.mkdir(parents=True)
        (self.mc / "samples").symlink_to(outside, target_is_directory=True)
        self.refused(None, error=ValueError)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_mint_that_loses_the_race_for_an_id_adds_nothing(self):
        taken, render = self.mc / f"samples/{RID}.json", mr.render_mc_record

        def another_writer_lands(*args):
            taken.parent.mkdir(parents=True)
            taken.write_text("another writer's evidence")
            return render(*args)

        with patch.object(mr, "render_mc_record", another_writer_lands), self.assertRaises(SystemExit) as caught:
            self.mint()
        self.assertEqual(str(caught.exception), self.occupied(taken))
        self.assertEqual({k: v for k, v in self.files().items() if v}, {str(taken.relative_to(self.repo)): b"another writer's evidence"})

    @staticmethod
    def occupied(path):
        return (f"record already exists: {path} -- record id {RID} is already used; record ids are <UTC-timestamp>-<sha>; "
                "re-run (or pass a fresh --record-id) so two records minted in the same second do not collide. "
                "Nothing was written.")


if __name__ == "__main__":
    unittest.main()
