from __future__ import annotations
import tempfile
import os
import sys
from unittest.mock import patch
import unittest
from pathlib import Path
from gitten.runtime_paths import RuntimePaths

class RuntimePathTests(unittest.TestCase):
    def test_source_tree_detection_is_location_independent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gitten").mkdir()
            launcher = root / "main.py"
            launcher.write_text("", encoding="utf-8")
            paths = RuntimePaths.detect(launcher)
            self.assertEqual(paths.launcher_root, root.resolve())
            self.assertEqual(paths.package_root, (root / "gitten").resolve())
            self.assertTrue(str(paths.config_path).endswith("gitten.json"))
            self.assertTrue(str(paths.legacy_config_paths[0]).endswith("gitten-pad/gitten-pad.json"))
            self.assertTrue(str(paths.legacy_config_paths[1]).endswith("gittypad/gittypad.json"))

    def test_documentation_paths_for_source_frozen_and_appimage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / "gitten").mkdir()
            readme = source / "README.md"
            readme.write_text("# canonical source README", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True), patch.object(sys, "frozen", False, create=True):
                paths = RuntimePaths.detect(source / "main.py")
                self.assertEqual(paths.documentation_path, readme)
                readme.unlink()
                self.assertEqual(paths.documentation_path, readme)
                self.assertFalse(paths.documentation_path.exists())

            extraction = root / "frozen-data"
            extraction.mkdir()
            bundled_readme = extraction / "README.md"
            bundled_readme.write_text("# canonical source README", encoding="utf-8")
            executable = root / "portable" / "gitten"
            executable.parent.mkdir()
            beside_exe = executable.parent / "README.md"
            beside_exe.write_text("# canonical source README", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True), patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "_MEIPASS", str(extraction), create=True), \
                 patch.object(sys, "executable", str(executable)):
                paths = RuntimePaths.detect(source / "main.py")
                self.assertEqual(paths.documentation_path, bundled_readme)
                bundled_readme.unlink()
                self.assertEqual(paths.documentation_path, beside_exe)
                beside_exe.unlink()

                appdir = root / "AppDir"
                installed = appdir / "usr/share/doc/gitten/README.md"
                installed.parent.mkdir(parents=True)
                installed.write_text("# canonical source README", encoding="utf-8")
                with patch.dict(os.environ, {"APPDIR": str(appdir)}, clear=True):
                    paths = RuntimePaths.detect(source / "main.py")
                    self.assertEqual(paths.documentation_path, installed)

    def test_theme_paths_are_package_owned_and_runtime_independent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            styles = root / "gitten" / "assets" / "styles"
            styles.mkdir(parents=True)
            for name in ("breeze-dark.qss", "breeze-light.qss"):
                (styles / name).write_text("QWidget {}\n", encoding="utf-8")
            launcher = root / "main.py"
            launcher.write_text("", encoding="utf-8")
            paths = RuntimePaths.detect(launcher)
            self.assertEqual(paths.theme_paths["dark"], styles / "breeze-dark.qss")
            self.assertEqual(paths.theme_paths["light"], styles / "breeze-light.qss")

if __name__ == "__main__":
    unittest.main()
