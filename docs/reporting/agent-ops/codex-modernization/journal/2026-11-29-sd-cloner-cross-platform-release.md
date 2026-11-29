# 29 November 2026 — auxiliary SD cloner desktop builds

Added a separate Tkinter desktop cloner under `tools/sd_cloner/` with native
Linux, macOS and Windows backends, exact confirmation, system/mounted-card
refusal, checksum and read-back verification, and an owner-scoped audit log.
It is auxiliary tooling, not a PixEagle runtime dependency or PX4 path.

A tag-gated GitHub Actions matrix now builds native portable bundles for Linux,
Windows, macOS Intel and macOS Apple Silicon under `sd-cloner-v*`, writes
checksums, refuses private image artifacts, and uploads assets only for that tag
namespace. Ordinary PixEagle releases remain unchanged.

Focused cloner and existing SD-tool tests pass (`40`), Phase 0 API/config
selection passes (`74`), Python modules compile, the workflow parses, fatal lint
reports no issues and schema check is current.
Cross-platform PyInstaller builds, clean-host GUI starts and real card writes
have not been run; see the
[checkpoint](../checkpoints/2026-11-29-sd-cloner-cross-platform-release.md).
