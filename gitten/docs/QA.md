# gitten 0.1.0 — QA

0.1.0 remains cumulative with all 0.0.5–0.0.9 source identity, Suite structure, GPL, dependency, manifest, clone/remote/branch/upstream, hunk, monitoring, Theme, identity, conflict, recovery and multi-select requirements. `python3 -S main.py --version` must report exactly `gitten 0.1.0`.

## 0.1.0 additions

- Remote URL classification for GitHub HTTPS and SSH forms, with local paths excluded.
- GitHub CLI browser-login, status, setup-git and logout argument construction without shell command strings.
- Authentication-error recognition for common HTTPS and SSH failures.
- Token-line sanitisation before authentication process output is shown in the GUI.
- Static GUI contracts for **Remote Authentication…**, **Sign in with Browser**, **Check Status**, **Sign Out…**, Clone authentication and authentication-aware network failure handling.
- Permanent negative guards against an exposed Git shell and password/token entry controls.
- Runtime reporting of GitHub CLI availability.

## Native qualification boundary

GitHub CLI is not installed in the build container, so a real GitHub OAuth browser login cannot be executed here. PyQt6 GUI interaction and native AppImage/Windows/Flatpak execution must likewise be reported as executed only where those environments are genuinely available. Static/source tests do not substitute for live OAuth or native GUI qualification.
