# Building gitten

The canonical application source root contains `main.py`; that launcher is the analysis entry for generic freezing and Portable Python. Application runtime requirements are declared once in `gitten/requirements.txt`.

The existing Fedora-oriented AppImage helper remains available as legacy/reference tooling and is intentionally non-privileged. It never calls `sudo`, `dnf`, `su` or `pkexec`:

```bash
./gitten/packaging/fedora/build-appimage.sh
```

The source must not require a Gitten-specific factory profile, alternate analysis entry, source rewrite or fabricated package alias. A generic factory should be able to analyse root `main.py` plus common metadata.

Generated helper build/dist data remain under `gitten/build/` and `gitten/dist/`.
