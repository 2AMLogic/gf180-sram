# gf180-sram — agent instructions

Open-source canary block: an SRAM macro on the gf180mcu PDK, built and
verified by AI agents.

- **PDK**: gf180mcu (open PDK). Open-source flow: xschem + ngspice for
  design/sim, klayout-tools (`klt`) for layout, abstract, and view work.
- **The macro is the point.** This is the program's first memory block, chosen
  to exercise array generation, macro-level LVS, hierarchy handling, and
  LEF/Liberty view generation in the tools. Expect the tools to be weakest at
  the array and abstract stages, and file what you find.
- **The bitcell and array are custom-drawn.** gf180mcu ships a 6T bitcell only
  inside its four fixed-size `gf180mcu_fd_ip_sram` macros, so this repo draws
  its own ([decision](spec/bitcell-decision.md)). The target is ratified in
  [`spec/sram.md`](spec/sram.md).
- **This block is not competing with OpenRAM or the foundry macros.** For
  gf180mcu, compare with the foundry macros, because OpenRAM does not generate
  gf180mcu SRAM. Its sky130 generator is a reference for architecture only.
  Cite what you use and do not reimplement it. If the honest conclusion of
  some piece of work is "the foundry macro or OpenRAM already does this
  correctly," record that — it is a real result.
- **Friction protocol (the canary's job)**: every time klayout-tools is
  awkward, missing a capability, or wrong for what you need, file an issue at
  `2AMLogic/klayout-tools` describing the tool gap generically — that tracker
  is scoped to the tool, so keep design-specific detail out of it and describe
  the gap, not the design.
- **Verification is the product**: no claim without a testbench. PVT corners
  on every recorded result; `sim/` results are append-only evidence.
- Spec changes go through `spec/` with a decision record; agents do not relax
  the ratified spec to make results pass.

## Direction

Where this project is going, and what is next, is in [`ROADMAP.md`](ROADMAP.md).
Read it before proposing or planning work. `WORK_PLAN.md` is a generated
snapshot of the tracker, not direction.

<!-- BEGIN LOOM ORCHESTRATION -->
This repository uses [Loom](https://github.com/rjwalters/loom) for AI-powered development orchestration — see the Loom repository for the full guide (roles, labels, worktrees, configuration). When installed, Loom also writes a locally-substituted copy of that guide to `.loom/CLAUDE.md`.
<!-- END LOOM ORCHESTRATION -->

<!-- BEGIN REPO-SKILLS -->
This repository has [Repo Skills](https://github.com/2AMLogic/repo) v0.29.29 installed —
general repository hygiene and environment commands invoked as `/repo:<command>`. Run
`/repo:help` for the command list, or see `.claude/skills/repo/SKILL.md` for the full
guide. Hygiene commands apply safe, reversible fixes by default and report each
change; run with `--ask` to review first, and `--prune` to allow irreversible
removals. Managed by `install.sh` — edit outside the markers only.
<!-- END REPO-SKILLS -->
