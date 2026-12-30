"""Offline staging checks for deck builders given a symlink as their PDK variant."""

import sys
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wordline-rc"))

import deck_adapter as da
import farcell
import threshold_campaign as tc
from checks import check, run


def test_symlinked_variant_in_requests_and_staged_includes():
    corners = ["tt:25:3.30", "ss:125:2.97"]
    draws = dict(corner_specs=corners, n=1, n_control=0, n_nc=0, seed=1194)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        installed = root / "installed" / da.PDK_VARIANT
        installed.mkdir(parents=True)
        link = root / "alias"
        link.symlink_to(installed, target_is_directory=True)
        threshold = partial(tc.build_request, "sa-offset", levels=tc.parse_levels(["0", "1"]), **draws)
        builders = (
            ("deterministic", partial(da.build_request, "write-margin", corner_specs=corners), link),
            ("mc", partial(da.build_mc_request, "write-margin", **draws), link),
            ("farcell", partial(farcell.build_request, "floor", corner_specs=corners), link),
            ("threshold", threshold, installed),
        )
        # A pin rename must reach both the portable and the explicit form.
        portable_prefix = f"$PDK_ROOT/{da.PDK_VARIANT}/".encode()
        with patch.multiple(da, MODEL_REL=f"{da.PDK_VARIANT}/new/model.lib",
                            DESIGN_INC_REL=f"{da.PDK_VARIANT}/new/design.inc"):
            for name, build, expected_variant in builders:
                portable = root / name / "portable"
                explicit = root / name / "explicit"
                build(portable)
                request = build(explicit, pdk_dir=link)
                check(f"{name} model root", request["models"]["pdk_root"] == str(expected_variant.parent))
                for deck in request["decks"]:
                    inc = Path(deck["deck"]).with_name("corner.inc")
                    portable_bytes = (portable / inc).read_bytes()
                    check(f"{name} model pin", portable_prefix + b"new/model.lib'" in portable_bytes)
                    has_design = portable_prefix + b"new/design.inc'" in portable_bytes
                    check(f"{name} design pin", has_design == (name in ("deterministic", "farcell")))
                    expected = portable_bytes.replace(portable_prefix, f"{expected_variant}/".encode())
                    check(f"{name} {inc} staged bytes", (explicit / inc).read_bytes() == expected)


if __name__ == "__main__":
    raise SystemExit(run(globals()))
