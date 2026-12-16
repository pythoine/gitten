# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runtime paths for portable source, frozen bundles and AppImages."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RuntimePaths:
    launcher_root: Path
    package_root: Path
    resource_root: Path
    config_root: Path
    running_as_appimage: bool
    running_frozen: bool

    @classmethod
    def detect(cls, launcher_file: str | Path) -> "RuntimePaths":
        launcher_root = Path(launcher_file).resolve().parent
        running_as_appimage = bool(os.environ.get("APPIMAGE") or os.environ.get("APPDIR"))
        running_frozen = bool(getattr(sys, "frozen", False))
        frozen_root_value = getattr(sys, "_MEIPASS", None)
        frozen_root = Path(frozen_root_value).resolve() if frozen_root_value else launcher_root
        source_package_root = launcher_root / "gitten"
        bundled_package_root = frozen_root / "gitten"
        package_root = bundled_package_root if bundled_package_root.exists() else source_package_root
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
            config_root = Path(appdata) / "brunonlinespace" / "gitten"
        else:
            config_root = Path.home() / ".config" / "brunonlinespace" / "gitten"
        return cls(
            launcher_root=launcher_root,
            package_root=package_root,
            resource_root=package_root / "assets",
            config_root=config_root,
            running_as_appimage=running_as_appimage,
            running_frozen=running_frozen,
        )


    @property
    def legacy_config_paths(self) -> tuple[Path, ...]:
        base = self.config_root.parent
        return (
            base / "gitten-pad" / "gitten-pad.json",
            base / "gittypad" / "gittypad.json",
        )

    @property
    def documentation_path(self) -> Path:
        """Locate the exact source-root README in portable or bundled layouts."""
        candidates = [self.launcher_root / "README.md"]
        if self.running_frozen:
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass).resolve() / "README.md")
            candidates.append(Path(sys.executable).resolve().parent / "README.md")
        appdir = os.environ.get("APPDIR")
        if self.running_as_appimage and appdir:
            candidates.append(Path(appdir).resolve() / "usr/share/doc/gitten/README.md")
        return next((candidate for candidate in candidates if candidate.is_file()), candidates[0])

    @property
    def icon_path(self) -> Path:
        return self.resource_root / "icons" / "gitten.png"

    @property
    def config_path(self) -> Path:
        return self.config_root / "gitten.json"

    @property
    def theme_paths(self) -> dict[str, Path]:
        """Application-owned theme resources, independent of packaging format."""
        root = self.resource_root / "styles"
        paths = {"dark": root / "breeze-dark.qss", "light": root / "breeze-light.qss"}
        return paths if all(path.is_file() for path in paths.values()) else {}

    @property
    def runtime_label(self) -> str:
        if self.running_as_appimage:
            return "AppImage"
        if self.running_frozen:
            return "Frozen bundle"
        return "Portable source"
