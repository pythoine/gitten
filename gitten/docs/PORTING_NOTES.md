# gitten porting notes

## Universal source architecture

The canonical root remains `main.py`, `suite-pythoine-component.json`, `README.md`, `LICENSE`, one dependency declaration, and the `gitten/` program directory. Runtime resources remain package-owned.

## Appearance

The 0.0.8 application-owned Theme architecture remains authoritative: Dark/Light QSS is under `gitten/assets/styles/`, System clears application QSS, and no AppImage-only environment variable, wrapper option or `/usr/share/gitten/styles` dependency is required.

## Local Git execution

Network operations remain asynchronous `QProcess` work. The bounded local-worker path introduced in 0.0.9 remains authoritative for read-heavy local Git operations and restore/revert.

## Remote authentication

The 0.1.0 optional GitHub CLI integration remains authoritative. GitHub CLI is discovered on `PATH`; gitten invokes it directly with argument arrays and never via a shell. No password/token/private-key store is added to gitten.

## 0.1.4 repository UI

The registered **Repositories** inventory is lightweight configuration only. Inactive paths must never be scanned/watched as a consequence of registration. Platform packaging must not replace the application-owned three-pane layout, Nuxpad-derived Help dialogs, title/version identity, or Repository register with target-specific alternatives.
