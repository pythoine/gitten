from __future__ import annotations
import tempfile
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
