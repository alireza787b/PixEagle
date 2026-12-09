# Governance cleanup — 2026-12-09

PixEagle inherited a large AI-generated agent paper-trail that was stale, biased
toward dated "slice/checkpoint" narratives, and duplicated the maintained docs.
This record documents what was removed so it can be reviewed or reverted. The
previous tree is preserved at git tag `pre-governance-cleanup-20261209`.

## Removed

- `docs/reporting/**` (915 files: "codex-modernization" journals, checkpoints,
  audits, and evidence) — superseded by `README.md`, `docs/README.md`,
  `docs/KNOWN_ISSUES.md`, `CHANGELOG.md`, and the per-domain docs it linked into.
- `src/tools/interceptor_test/**` (7 legacy Offboard experiment scripts; unused).
- `src/classes/test_gimbal_transforms.py` (misplaced test script in `src/`, with
  bare `except:`).

## Kept / consolidated

- `docs/KNOWN_ISSUES.md` — single issue register from now on.
- `docs/README.md` — single documentation index.
- `CHANGELOG.md` — single release history.
- `docs/architecture/` and `docs/apis/` — architecture/API blueprints (kept; they
  describe current code — delete further if found stale).

## Doc links

References from maintained docs into `docs/reporting/**` were converted to
inline text (no dangling links); two code-path pointers were redirected to
`docs/KNOWN_ISSUES.md`.