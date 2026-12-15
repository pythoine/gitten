# gitten porting notes

## Universal source architecture

The canonical root remains `main.py`, `suite-pythoine-component.json`, `README.md`, `LICENSE`, one dependency declaration, and the `gitten/` program directory. Runtime resources remain package-owned.

## Appearance

The 0.0.8 application-owned Theme architecture remains authoritative: Dark/Light QSS is under `gitten/assets/styles/`, System clears application QSS, and no AppImage-only environment variable, wrapper option or `/usr/share/gitten/styles` dependency is required.

## 0.0.9 local Git execution

Network operations remain asynchronous `QProcess` work. 0.0.9 adds a bounded `QThreadPool` worker path for read-heavy local Git operations and restore/revert so slow status/diff/history work does not have to execute on the Qt GUI thread.

Git identity remains system-Git configuration. Porting must not invent an application-private author identity store.
