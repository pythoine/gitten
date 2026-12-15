# gitten porting notes

## Universal source architecture

The canonical root remains `main.py`, `suite-pythoine-component.json`, `README.md`, `LICENSE`, one dependency declaration, and the `gitten/` program directory. Runtime resources remain package-owned.

## Appearance

The 0.0.8 application-owned Theme architecture remains authoritative: Dark/Light QSS is under `gitten/assets/styles/`, System clears application QSS, and no AppImage-only environment variable, wrapper option or `/usr/share/gitten/styles` dependency is required.

## Local Git execution

Network operations remain asynchronous `QProcess` work. The bounded local-worker path introduced in 0.0.9 remains authoritative for read-heavy local Git operations and restore/revert.

## Remote authentication

0.1.0 adds an optional GitHub CLI runtime integration. GitHub CLI is discovered on `PATH`; gitten invokes it directly with argument arrays and never via a shell. Browser authentication, status, logout and `auth setup-git` are graphical workflows. No password/token/private-key store is added to gitten. Other Git hosts continue to use normal system-Git credential mechanisms.

0.1.1 changes public documentation and release identity only; it adds no runtime, packaging, authentication or platform-porting requirement beyond the 0.1.0 architecture.
