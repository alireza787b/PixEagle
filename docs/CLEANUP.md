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
## Local branch cleanup (2026-12-09)

Deleted stale/merged local branches (SHAs recorded for revert):
- agent/s9-session-speed-observation-r1 f8cbd6a6161f2dd670d7dc30c4235253f1bc3367
- altitude-hold-protocol-regression-r1 8991e579fbeab3567d9ffb6a1105473b66be4597
- backup/main-before-7.6-20261124 40445e8214d053682cd9b37bcd659191d77c0463
- backup/pr30-head-before-merge-20261124 971b0671bdebd9f99fed6f2fa5587c82edd8d101
- codex/explicit-build-authority-20261112-r1 f6e6add0233bcc03224b3bfc1e22fb242e6e7739
- codex/functional-regression-descriptors-20261112-r1 e312400a0fb199741ce433d381e31a3883809a94
- codex/fw-hold-right-edge-20261113-r1 67811400c10f21fa03801173ce08e5e355945d4b
- codex/gazebo-build-only 0a09294c1ea2c45b6b22c853bbb477158ed0e0ae
- codex/gazebo-native-verifier-20261113-r1 69ef4e058fb4ab2f9200947b6a1795ccc65ccb68
- codex/gazebo-no-pitot-variant-20261113-r1 773b1005ee71e953b28caf8a0ad3393eb171a4a2
- codex/gazebo-no-pitot-variant-20261113-r2 773b1005ee71e953b28caf8a0ad3393eb171a4a2
- codex/live-image-guidance-read-r1 7691333b79225b7d52c4acb9ad8d1b7a23fd9131
- codex/mc-chase-session-speed-20261113-r1 b43ec662416b746ee4d2657993a4693bff2e09ea
- codex/native-altitude-hold-bounds-20261113-r1 a0e894dd6899cc2a0ae2469444f86de12bb12c05
- codex/native-altitude-hold-evidence-20261113-r1 8042c160de903a24f5897f0d20fd90a01bf79339
- codex/native-altitude-hold-python-20261113-r1 39a42a97b2d4c3981abcfa33ef3130d67af19360
- codex/native-baseline-startup-r2 fa695cfce5a792c48067304fac91a8832e4aa2dc
- codex/native-evidence-v5-20261113 30c298a61c76560469f66feb2dbd956e480b1d01
- codex/native-guidance-gazebo-20261113-r1 a476d64239988b7688e67b7e6de7505d271622dd
- codex/native-passive-observation-20261113-r1 94045d43d82de53d47784136d0a464e6fcbabd7f
- codex/native-sensorless-callers-20261113-r1 595eda97e2a257bc0d29c259c32aad1fa65dee98
- codex/native-slow-back-diagnostic-20261113 6a949f0fd52e3e3323ea64f17642dd0abfa8d1ac
- codex/native-start-phase-fence-r1 fe0e0d7fa1eec3f95701d597c38fe81e1aaa6c2d
- codex/native-transition-baseline-20261113-r1 299b5c43af1ed6793d529171befcc3aba78588c5
- codex/no-pitot-fixture-20261113-r1 c882318ab57171a3f33c931a36e9adbf995cd315
- codex/optional-altitude-ceiling-20261113-r1 0ec02b309cc45840acee5be0630e358112bdb976
- codex/optional-altitude-ceiling-20261113-r2 0ec02b309cc45840acee5be0630e358112bdb976
- codex/px4-version-metadata-r1 78d534afa86b692fc877911be5052f7b16c669c0
- codex/quadplane-training-launcher-20261113 ad171020a148ceddb782b2ef5cb4ecf12465d5cf
- codex/s9-profile-draft-20261113-r1 02b776b8895cdde84bca48960830b2bb7e8d5fa1
- codex/sparse-allocation-normalization-20261113-r1 926391dcc5212a491588efa880cef633564e57ec
- codex/telemetry-identity-progress-r1 6d142a9513f1cfb5d7b9850dffe9d4d3852b1e0f
- codex/training-mc-current-build ad69920f267c7aad8abd1ec20ca9f4ea760ec349
- codex/training-mount-identity 1be13d8f1d4ec60fce4c864a38e988eabc5fbf09
- codex/training-native-wire b5b26bcaf37b6e19de95503baf6d39bd7280e861
- codex/ubuntu-training-launcher-20261113-r1 a9c90866a784a200af12521d7247c5c8e7736b6c
- fix/follower-image-initialization-20261113 c0b1d26d5d431be0561a58d397d72b4c9b5b2016
- native-altitude-hold-contract-r1 26b6caf430838e45e3634c822fa33f9e1c36d59a
- test/native-transition-acceleration-20261112 a44dc2a32cb5c11b40fc1434bee64d37a6b0bea4
- test/native-transition-acceleration-20261112-r2 fd57059a68c4bbdcbeceb4a82bbd6f28add4a24a
- chore/governance-cleanup cdaba103a9bdd4495d71dd2cb58ee7ae46f78dc9
- fix/follow-stop-latch-recovery 3a04b5193db878ad90e0ff7440c0dd81c6e7fd52
- fix/gimbal-vector-approach-closure 64c20420141a3d557ad64753dce4f96db812018c
- fix/sd-cloner-windows-detection 05c6702d93745d7e2569ebafb98363051c327eae
