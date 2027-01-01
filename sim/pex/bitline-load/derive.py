#!/usr/bin/env python3
"""Per-bit-line load of the macro layout, from `klt extract --parasitics` (issue #851).

    derive.py request <plain-report.json> --gds PATH --netlist-out PATH -o <request.json>
    derive.py slim    <raw-report.json> -o <report.json>
    derive.py load    <raw-report.json> --report <committed report path> -o <bitline-load.json> [--slim-out PATH | --compact-out PATH]

`generate.sh` runs `request` after the first extraction and `load --compact-out`
after the second. The load table and compact report come from one read of that
second extraction. See README.md for why there are two passes.

The macro's 256 bit lines carry no label, so the extractor names them `$N`.
`request` finds them in a parasitics-free extraction by what is attached: a
net is a bit line iff the source or drain of exactly ROWS bitcell access
devices lands on it (every other net an access device touches is a storage
node, with one). It writes the `klt extract` request that scopes the
parasitic pass to those nets and the two supply nets: a scoped pass couples
only nets it was given, and the Metal1 a bit line runs beside inside every
cell is `VDD` and `VSS`.

`load` reads the parasitic pass's own report -- the same rule applied to that
report's own `devices[]`, so the scoped net names are re-checked against the
run that measured them -- and writes `bitline-load.json`: per net, the wire
capacitance to substrate, to the other bit lines, to the supplies and their
sum; the diffusion the access devices put on the line; the one deck value
each part becomes; and whether any line couples to its own complement or to a
line of a column selected with it (`wire.neighbours`), which is what decides
how the bit-line coupling may be lumped.
`sim/macro-smoke/bl_load.py` reads that file, so the deck never holds a
hand-copied number.

`slim` drops what the committed report does not need from the raw one: the
series-resistance leg detail (`parasitics.nets[].terminals`,
`parasitics.leg_resistance_spread` and the per-net leg-spread warnings), about
4 MB that restates one resistance per access device. The capacitances, the
coupling pairs, the per-layer split and the totals are untouched;
`layout/reports/commit_report.py` then drops `devices[]` / `nets[]` and lints
the paths, as it does for every committed report. `load --compact-out` is the
same trim with those two top-level arrays already omitted: the publication
handoff, so they are not encoded only to be decoded and dropped.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROWS = 64  # wordlines per bit line (spec/periphery-architecture.md: 64 x 128, 4:1)
BITLINES = 256  # 128 column pairs
MUX = 4  # columns per I/O slice, one column select each
SUPPLIES = ("VDD", "VSS")  # the only labelled nets a bit line runs beside
SCHEMA = "gf180-sram.bitline-load/1"
REPO = Path(__file__).resolve().parents[3]

# The bitcell's access transistor as layout/bitcell/generate.py draws it. The
# pull-downs are 0.36 um wide and nothing in the periphery is 0.24 um, so the
# width alone separates the class; the cell name pins it to the array.
ACCESS = {"class": "nfet", "w_um": 0.24, "l_um": 0.28}
BITCELL = "sram_bitcell_6t"

LEG_SPREAD_WARNING = "--parasitics star leg resistances on net "


def is_access(dev: dict) -> bool:
    p = dev.get("params") or {}
    path = dev.get("instance_path") or []
    return (
        dev.get("class") == ACCESS["class"]
        and abs(p.get("w_um", 0.0) - ACCESS["w_um"]) < 1e-9
        and abs(p.get("l_um", 0.0) - ACCESS["l_um"]) < 1e-9
        and bool(path)
        and path[-1].get("cell") == BITCELL
    )


def bitline_nets_and_devices(report: dict) -> tuple[dict, list, list]:
    """Return the bit-line map, access devices and other devices from this report.

    Each bit line maps to its (source, drain) attachment counts.
    Raise SystemExit unless exactly BITLINES nets have ROWS access devices each
    and every other access-device net has one, or if a bit line carries a
    supply name.
    """
    devices = report.get("devices")
    if not devices:
        sys.exit("derive: the report carries no devices[] -- pass the raw `klt extract` output, not a committed one")
    attached = collections.Counter()  # net -> source and drain terminals on it
    sources = collections.Counter()  # net -> the source terminals among them
    access_devices = []
    other_devices = []
    for d in devices:
        if not is_access(d):
            other_devices.append(d)
            continue
        access_devices.append(d)
        p = d["params"]
        # All four diffusion fields are read, so a device missing one is
        # refused here; `load` is what tallies the values.
        source, _, _ = d["nets"]["s"], p["as_um2"], p["ps_um"]
        drain, _, _ = d["nets"]["d"], p["ad_um2"], p["pd_um"]
        attached[source] += 1
        attached[drain] += 1
        sources[source] += 1
    by_count = collections.Counter(attached.values())
    lines = {n: (sources[n], c - sources[n]) for n, c in attached.items() if c == ROWS}
    if len(lines) != BITLINES or set(by_count) != {1, ROWS}:
        sys.exit(
            f"derive: expected {BITLINES} nets with {ROWS} access devices each and every other "
            f"access-device net to be a storage node (1 device); got {dict(by_count)}"
        )
    mislabeled = [n for n in SUPPLIES if n in lines]
    if mislabeled:
        sys.exit(f"derive: supply names on bit lines: {', '.join(mislabeled)}")
    return lines, access_devices, other_devices


def neighbour_maps(lines: dict, line_of: dict, other_devices: list) -> tuple[dict, dict]:
    """Return the complement and column-select maps from one walk of the other devices.

    line_of: {storage node: the bit line it reaches through its access device}.

    complement: {bit line: the other line of its column pair}. A cell's two
    storage nodes gate each other's inverter, and each reaches one bit line
    through its access device.

    select: {bit line: the nets gating the column-periphery devices on it}.
    Lines with the same set are connected and precharged by the same column
    select; MUX sets of BITLINES / MUX lines each are expected.

    Raise SystemExit for lines that do not pair, then for lines that do not group.
    """
    pair = collections.defaultdict(set)
    gates = collections.defaultdict(set)
    for d in other_devices:
        nets = d.get("nets") or {}
        g = nets.get("g")
        for t in ("s", "d"):
            net = nets.get(t)
            if g in line_of and net in line_of and net != g:
                pair[line_of[g]].add(line_of[net])
            if g is not None and net in lines:
                gates[net].add(g)

    complement = {k: next(iter(v)) for k, v in pair.items() if len(v) == 1}
    if set(complement) != set(lines) or any(complement[v] != k or v == k for k, v in complement.items()):
        sys.exit(f"derive: the bit lines do not pair up through their cells ({len(complement)} of {len(lines)} paired)")
    select = {k: frozenset(v) for k, v in gates.items()}
    sets = collections.Counter(select.values())
    if set(select) != set(lines) or len(sets) != MUX or set(sets.values()) != {BITLINES // MUX}:
        sys.exit(
            f"derive: expected {MUX} column selects with {BITLINES // MUX} bit lines each; "
            f"got {sorted(sets.values())} over {len(select)} lines"
        )
    return complement, select


def cmd_request(a) -> int:
    nets, _, _ = bitline_nets_and_devices(json.loads(Path(a.report).read_text()))
    lines = sorted(nets)
    req = {
        "_comment": "generated by sim/pex/bitline-load/derive.py request; the nets are the macro's "
        f"{BITLINES} bit lines, named by this extraction",
        "schema": "klt.extract.request/1",
        "file": a.gds,
        "deck": "gf180mcu",
        "output": a.netlist_out,
        "parasitics": True,
        "parasitics_nets": lines + list(SUPPLIES),
        "critical_nets": lines,
    }
    Path(a.out).write_text(json.dumps(req, indent=2) + "\n")
    print(f"request: {len(lines)} bit-line nets -> {a.out}")
    return 0


def write_slim(rep: dict, out: str) -> None:
    """Trim the parsed report in place and write it for the provenance scrub."""
    par = rep["parasitics"]
    legs = sum(len(n.get("terminals") or []) for n in par["nets"])
    for n in par["nets"]:
        n.pop("terminals", None)
    par.pop("leg_resistance_spread", None)
    kept = [w for w in rep.get("warnings") or [] if not w.startswith(LEG_SPREAD_WARNING)]
    dropped = len(rep.get("warnings") or []) - len(kept)
    rep["warnings"] = kept
    rep["_slim"] = (
        f"series-resistance leg detail omitted from this committed report: parasitics.nets[].terminals "
        f"({legs} legs), parasitics.leg_resistance_spread and {dropped} per-net leg-spread warnings; "
        "every capacitance, coupling pair, per-layer split and total is as klt wrote it"
    )
    Path(out).write_text(json.dumps(rep, indent=2) + "\n")


def cmd_slim(a) -> int:
    write_slim(json.loads(Path(a.report).read_text()), a.out)
    return 0


def repo_relative(path: str) -> str:
    """The layout path as the committed report states it: relative to the
    repository, whatever directory the extraction was run from."""
    p = Path(path)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(REPO).as_posix()
    except ValueError:
        sys.exit(f"derive: the extracted layout {path} is outside this repository")


def span(values) -> dict:
    values = list(values)
    return {"min": min(values), "max": max(values), "mean": round(sum(values) / len(values), 6)}


def load_table(rep: dict, committed: str) -> dict:
    """Validate the parsed extraction and build its load table without modifying the report."""
    lines, access_devices, other_devices = bitline_nets_and_devices(rep)
    par = rep.get("parasitics") or {}
    measured = {n["net"]: n for n in par.get("nets") or []}
    if set(measured) != set(lines) | set(SUPPLIES):
        sys.exit(
            f"derive: the parasitic pass measured {len(measured)} nets, of which "
            f"{len(set(measured) & set(lines))} are bit lines of the same run; expected exactly the "
            f"{BITLINES} and {', '.join(SUPPLIES)}"
        )
    if par.get("lateral_coupling") != "computed":
        sys.exit(f"derive: lateral coupling is {par.get('lateral_coupling')!r}, expected 'computed'")

    # One decision per access device on which end is on the bit line: it maps
    # the storage node at the other end and tallies that end's diffusion. The
    # bit-line side is tallied per terminal, both of them if both are on a line.
    line_of = {}  # storage node -> its bit line
    storage = collections.Counter()
    geom = collections.Counter()  # bit-line side
    for d in access_devices:
        nodes, p = d["nets"], d["params"]
        if nodes["s"] in lines:
            geom[("S", p["as_um2"], p["ps_um"])] += 1
        if nodes["d"] in lines:
            geom[("D", p["ad_um2"], p["pd_um"])] += 1
        if nodes["s"] in lines:
            line_of[nodes["d"]] = nodes["s"]
            storage[("D", p["ad_um2"], p["pd_um"])] += 1
        else:
            line_of[nodes["s"]] = nodes["d"]
            storage[("S", p["as_um2"], p["ps_um"])] += 1

    # Which lines a line couples to decides how that coupling may enter a
    # deck: recorded here from the same run, not assumed.
    pair, select = neighbour_maps(lines, line_of, other_devices)
    to_pair = to_select = 0.0
    nets = []
    for name in sorted(lines, key=lambda n: measured[n]["net_id"]):
        m = measured[name]
        # Keep each sum's inputs in extraction order. A complement can also
        # share this line's column select.
        line_caps = []
        supply_caps = []
        pair_caps = []
        same_select_caps = []
        for coupling in m["coupled"]:
            partner = coupling["net"]
            if partner in lines:
                cap = coupling["capacitance_ff"]
                line_caps.append(cap)
                if partner == pair[name]:
                    pair_caps.append(cap)
                if select[partner] == select[name]:
                    same_select_caps.append(cap)
            elif partner in SUPPLIES:
                supply_caps.append(coupling["capacitance_ff"])
            else:
                sys.exit(f"derive: {name} couples to a net outside the scoped set: {partner}")
        to_pair = max(to_pair, sum(pair_caps))
        to_select = max(to_select, sum(same_select_caps))
        to_lines = round(sum(line_caps), 6)
        to_supply = round(sum(supply_caps), 6)
        nets.append(
            {
                "net": name,
                "ground_ff": m["capacitance_ff"],
                "bit_line_coupling_ff": to_lines,
                "supply_coupling_ff": to_supply,
                "total_ff": round(m["capacitance_ff"] + to_lines + to_supply, 6),
                "resistance_ohm": m["resistance_ohm"],
                "access_devices": sum(lines[name]),
            }
        )

    # The diffusion every access device puts on its bit line. The cell is
    # tiled by translation, so one geometry per side is expected; anything
    # else means the tally below does not describe "a bit line".
    by_side = {g[0]: g for g in geom}
    if len(geom) != 2 or set(by_side) != {"S", "D"}:
        sys.exit(f"derive: bit-line-side diffusion is not one geometry per terminal: {dict(geom)}")
    s_side, d_side = by_side["S"], by_side["D"]
    far_of = {t[0]: t for t in storage}
    if len(storage) != 2 or set(far_of) != {"S", "D"}:
        sys.exit(f"derive: storage-side diffusion is not one geometry per terminal: {dict(storage)}")

    def card(bit_side, far_side):
        g = {bit_side[0]: bit_side, far_side[0]: far_side}
        return {
            "model": "nfet_03v3",
            "l_um": ACCESS["l_um"],
            "w_um": ACCESS["w_um"],
            "bit_line_terminal": bit_side[0],
            "as_um2": g["S"][1],
            "ps_um": g["S"][2],
            "ad_um2": g["D"][1],
            "pd_um": g["D"][2],
            "devices": geom[bit_side],
        }

    wire = max(n["total_ff"] for n in nets)
    heaviest = next(n["net"] for n in nets if n["total_ff"] == wire)
    prov = rep["provenance"]
    return {
        "schema": SCHEMA,
        "_comment": "generated by sim/pex/bitline-load/generate.sh (derive.py load) -- do not hand-edit",
        "source": {
            "report": committed,
            "layout": repo_relative(rep["file"]["path"] if isinstance(rep["file"], dict) else rep["file"]),
            "input_content_hash": prov["input"]["content_hash"],
            "klt_version": prov["klt_version"],
            "klayout_version": prov["klayout_version"],
            "deck": prov["deck"]["name"],
            "deck_content_hash": prov["deck"]["content_hash"],
            "model_revision": par.get("model_revision"),
            "parasitic_corner": "nominal",
        },
        "rows_per_bit_line": ROWS,
        "bit_lines": len(nets),
        "wire": {
            "rule": "per net: capacitance_ff (to substrate) + the sum of coupled[].capacitance_ff (to "
            "the other bit lines and to VDD / VSS); the deck value is the largest of the per-net sums",
            "ground_ff": span(n["ground_ff"] for n in nets),
            "bit_line_coupling_ff": span(n["bit_line_coupling_ff"] for n in nets),
            "supply_coupling_ff": span(n["supply_coupling_ff"] for n in nets),
            "total_ff": span(n["total_ff"] for n in nets),
            "resistance_ohm": span(n["resistance_ohm"] for n in nets),
            "deck_ff": wire,
            "deck_net": heaviest,
            "neighbours": {
                "rule": "largest per-line coupling to the line's own complement (the other line of its "
                "column pair) and to lines of columns on the same column select (the nets gating the "
                "column-periphery devices on a line); classified from this run's own devices[]",
                "column_selects": MUX,
                "lines_per_column_select": BITLINES // MUX,
                "to_own_complement_ff_max": round(to_pair, 6),
                "to_same_column_select_ff_max": round(to_select, 6),
            },
        },
        "junction": {
            "rule": "one off access device per replaced row, as extracted: the card of the device whose "
            "source lands on its bit line and the card of the one whose drain does",
            "source_on_bit_line": card(s_side, far_of["D"]),
            "drain_on_bit_line": card(d_side, far_of["S"]),
        },
        "nets": nets,
    }


def cmd_load(a) -> int:
    rep = json.loads(Path(a.report).read_text())
    doc = load_table(rep, a.committed)
    Path(a.out).write_text(json.dumps(doc, indent=2) + "\n")
    w = doc["wire"]
    print(
        f"load: {doc['bit_lines']} bit lines; wire to substrate {w['ground_ff']['min']}..{w['ground_ff']['max']} fF, "
        f"to other bit lines {w['bit_line_coupling_ff']['min']}..{w['bit_line_coupling_ff']['max']} fF, "
        f"to VDD/VSS {w['supply_coupling_ff']['min']}..{w['supply_coupling_ff']['max']} fF, "
        f"sum {w['total_ff']['min']}..{w['total_ff']['max']} fF -> deck {w['deck_ff']} fF ({w['deck_net']})"
    )
    if a.slim_out is not None:
        write_slim(rep, a.slim_out)
    if a.compact_out is not None:
        # Every check above has read the arrays; the published report omits them.
        rep.pop("devices", None)
        rep.pop("nets", None)
        write_slim(rep, a.compact_out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("request")
    r.add_argument("report")
    r.add_argument("--gds", required=True)
    r.add_argument("--netlist-out", required=True)
    r.add_argument("-o", "--out", required=True)
    s = sub.add_parser("slim")
    s.add_argument("report")
    s.add_argument("-o", "--out", required=True)
    ld = sub.add_parser("load")
    ld.add_argument("report")
    ld.add_argument("--report", dest="committed", required=True, help="repo-relative path of the committed report")
    ld.add_argument("-o", "--out", required=True)
    handoff = ld.add_mutually_exclusive_group()
    handoff.add_argument("--slim-out", metavar="PATH", help="also write the slim report after successful load derivation")
    handoff.add_argument(
        "--compact-out", metavar="PATH", help="like --slim-out, without the top-level devices[] and nets[]"
    )
    a = ap.parse_args(argv)
    return {"request": cmd_request, "slim": cmd_slim, "load": cmd_load}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
