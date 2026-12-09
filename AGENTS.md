# PixEagle — Agent Guide

PixEagle is open-source computer-vision target tracking and following for PX4
drones: detector/tracker -> normalized target state -> follower command intent ->
readiness/safety gates -> guarded PX4 publication (MAVSDK / MAVLink2REST), plus a
FastAPI backend and a React dashboard.

## Safety invariants (non-negotiable)

- Control paths fail closed: Offboard command TTL, circuit-breaker default-block,
  altitude/velocity/rate envelopes, and target freshness/continuity gates.
- Stop/abort is idempotent and explicitly confirmed. No transitional state may
  stay latched: every stopping/cleanup/hold flag needs a completion-or-failure
  clear and a working recovery (re-stop or restart).
- Never claim SIH/SITL/HIL/field success without evidence artifacts (logs,
  exact commands, versions, configs).
- Safety-sensitive changes reach `main` only with SIH/HIL evidence plus one
  independent review.

## Before editing

- Check `git status`; don't revert changes you did not make.
- Read the domain doc for the area being touched (`docs/README.md` indexes it).

## Build / test / lint (run the same commands CI runs)

```
make phase0-check        # schema drift + API route inventory + shell syntax + guardrails
make test                # unit + integration (excludes sitl/px4/e2e/hardware/manual)
make follower-contract-test
PYTHONPATH=src pytest tests/<path>          # one test
make sitl-sih-dry-run | sitl-sih-probe | sitl-sih-execute-px4   # PX4 SIH, use per change risk
.flake8 --select=E9,F63,F7,F82 <files>
```

Use the narrowest useful verification first, then widen at phase checkpoints.
When changing config schema/defaults, run `make phase0-check` and commit
generated schema changes only when intentional.

## Docs & config

- `docs/README.md` — single documentation index.
- `docs/KNOWN_ISSUES.md` — single issue register.
- `CHANGELOG.md` — single release history.
- `docs/architecture/` and `docs/apis/` — architecture/API blueprints.

## Commits

One focused change per commit; imperative subject (`fix(...):`, `feat(...):`,
`chore(...):`).

Historical agent journals/checkpoints were removed on 2026-12-09; earlier
narrative is preserved in git history (tag `pre-governance-cleanup-20261209`),
see `docs/CLEANUP.md`.