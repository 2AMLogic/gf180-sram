#!/usr/bin/env python3
"""Single owner of the command-line spelling of the six Liberty
characterization record flags (#1883).

``views/gen_liberty.py`` and ``views/check_liberty.py`` take the same six
record paths, and the checker forwards the ones it selected to the generator
it runs. This module states the roles, their order, the flag each is given
under and how that flag is registered -- nothing about which record a role
with no flag is read from: each command decides that for itself, and the
checker reads the records with its own code.

Needs only the standard library.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path

# In the order the commands list their flags.
RECORD_ROLES = (
    "timing_record",
    "pulse_record",
    "slew_record",
    "d_zero_record",
    "cap_record",
    "pair_record",
)


def record_flag(role: str) -> str:
    """The flag of `role`: its own words, ``--timing-record`` for
    ``timing_record``."""
    return "--" + role.replace("_", "-")


def add_record_arguments(
    parser: argparse.ArgumentParser, helps: Mapping[str, str]
) -> None:
    """Add the six record flags to `parser`, each an optional path that is
    ``None`` when not given, under the attribute named for its role. `helps`
    is the calling command's own help text for every role."""
    for role in RECORD_ROLES:
        parser.add_argument(record_flag(role), type=Path, help=helps[role])


def record_kwargs(args: argparse.Namespace) -> dict[str, Path | None]:
    """The parsed record paths of `args` as keyword arguments, each named for
    its role without the ``_record`` suffix (``timing`` for
    ``timing_record``); ``None`` for a flag that was not given."""
    return {role.removesuffix("_record"): getattr(args, role) for role in RECORD_ROLES}
