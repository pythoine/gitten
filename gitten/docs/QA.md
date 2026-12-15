# gitten 0.0.9 — QA

0.0.9 remains cumulative with all 0.0.5–0.0.8 source identity, Suite structure, GPL, dependency, manifest, clone/remote/branch/upstream, hunk, monitoring and application-owned Theme requirements. `python3 -S main.py --version` must report exactly `gitten 0.0.9`.

## 0.0.9 additions

Behavioral tests use disposable local repositories and, where necessary, disposable Git configuration or bare remotes; no network service is required.

- Batch Stage / Unstage / Discard over multiple selected paths.
- Effective Git identity inspection, local/global configuration, local override removal and missing-identity error recognition.
- Real merge-conflict base/ours/theirs inspection, merge abort, resolved staging and merge continue.
- Commit changed-file enumeration, historical file detail, restore-to-working-tree and history-preserving revert.
- Static GUI contracts for extended selection, identity UI, conflict inspector, history recovery controls and bounded background-worker use.
- All previous release checks remain active.

## Native qualification boundary

PyQt6 GUI interaction and native AppImage/Windows/Flatpak execution must be reported as executed only where those environments are genuinely available. Static source checks are not a substitute for native GUI qualification.
