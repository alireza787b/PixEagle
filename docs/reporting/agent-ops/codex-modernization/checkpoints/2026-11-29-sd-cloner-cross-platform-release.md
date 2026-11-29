# Auxiliary SD cloner desktop builds — 2026-11-29

## Phase and slice

Phase 5 auxiliary tooling. The cloner remains an optional desktop utility beside
PixEagle; no core runtime, configuration, API, follower, PX4 or flight path was
changed.

## Files changed

- `tools/sd_cloner/core.py`: platform-neutral device safety model, image
  verification, typed plans, exact confirmation and owner-scoped audit records.
- `tools/sd_cloner/backends.py`: Linux, macOS and Windows inventory, backup,
  restore and read-back backends with native privilege boundaries.
- `tools/sd_cloner/gui.py`: Tkinter desktop UI with read-only inventory, plan,
  confirmation, progress and audit views.
- `tools/sd_cloner/__main__.py`, `tools/sd_cloner/__init__.py`,
  `tools/sd_cloner/requirements-build.txt`: standalone entry point and pinned
  packaging dependency.
- `tools/sd_cloner/release.py`: release-tree private-artifact guard and checksum
  generation/combination helper.
- `tests/unit/tools/test_sd_cloner.py`: 20 focused software checks.
- `.github/workflows/sd-cloner-release.yml`: tag-gated native build matrix and
  auxiliary release asset publication.
- `README.md`, `docs/README.md`, `docs/setup/sd-card-backup.md`: public boundary
  and usage documentation.
- this modernization journal/checkpoint and the issue register.

## Design boundary

The release is triggered only by `sd-cloner-v*`. Ordinary PixEagle `v*` tags do
not publish these assets. Artifact names use the `pixeagle-sd-cloner-` prefix,
and the release helper refuses private image, snapshot, manifest, log or
credential artifacts before upload. The GUI refuses internal, system,
write-protected and mounted cards, requires a typed operation string, verifies
the image checksum and decompressed digest before writing, rechecks device
identity, re-verifies the image after confirmation, and verifies bytes read back
after writing. Windows inventory considers drive letters, access paths and mount
points, not only drive letters. PiShrink compression stays in the existing Linux
CLI; the portable GUI does not claim that capability on macOS or Windows.

## Validations run

- `origin/main` fetched: already current at `7470e5e8c` (`v7.6.1`).
- `PYTHONPATH=. python3 -m pytest --noconftest tests/unit/tools/test_sd_cloner.py
  tests/unit/tools/test_sd_card.py -ra --tb=short --strict-config`: **40 passed**.
  `--noconftest` keeps this auxiliary slice independent of the main repository
  test dependencies; CI uses the same focused invocation.
- `python3 -m compileall -q tools/sd_cloner`: passed.
- `python3 -m tools.sd_cloner.release --help`: passed.
- Workflow YAML parsed with PyYAML: jobs `verify`, `build`, `release`.
- Fatal flake8 selection `E9,F63,F7,F82` on new code and tests: `0`.
- Docs, test-hygiene and binary-download policy selection: **50 passed**.
- Minimum Phase 0 tests with the isolated environment's minimal dependency set:
  `PYTHONPATH=src python -m pytest --noconftest
  tests/test_api_route_inventory.py tests/unit/core_app/test_parameters_reload.py`:
  **74 passed**, one existing Starlette deprecation warning.
- `bash scripts/check_schema.sh`: 45 sections, 617 parameters, up to date.

Cross-platform PyInstaller builds, release publication and clean-host GUI starts
were not run in this worktree. The local system Python also lacks Tkinter, so
the GUI was compile-checked rather than launched here.

## Evidence paths

- `tools/sd_cloner/`
- `tests/unit/tools/test_sd_cloner.py`
- `.github/workflows/sd-cloner-release.yml`
- `docs/setup/sd-card-backup.md#standalone-desktop-cloner`
- local validation output retained in this checkpoint; no hardware evidence was
  generated.

## Risks and open questions

- CI has not yet proven the four PyInstaller matrix legs; macOS runner labels,
  PyInstaller 6.22.3 and unsigned binary behavior must be observed on a real
  `sd-cloner-v*` tag run.
- No real SD card, USB reader, Windows admin token, macOS `osascript` privilege
  prompt or clean-host GUI launch was tested. Read-back success in code is not
  hardware qualification.
- Windows raw disk access relies on the admin manifest from `--uac-admin`;
  macOS raw disk access relies on an administrator shell prompt. Both need
  clean-host operator checks.
- macOS signed/notarized distribution and Windows code signing are out of scope;
  release notes state the SmartScreen/Gatekeeper boundary.
- Linux `dd`, `lsblk`, `findmnt` and `udevadm` remain host prerequisites.

## Next planned slice

Run a tagged `sd-cloner-v*` workflow, inspect all four build artifacts and
combined checksums, then perform separate clean-host smoke and removable-card
tests on Linux, Windows and both macOS architectures before any qualification or
promotion claim.
