from __future__ import annotations
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "gitten"

class PackagingTests(unittest.TestCase):
    def test_canonical_root_contract(self) -> None:
        dirs = sorted(p.name for p in ROOT.iterdir() if p.is_dir() and p.name != "__pycache__")
        self.assertEqual(dirs, ["gitten"])
        for name in ("main.py", "suite-pythoine-component.json", "README.md", "LICENSE"):
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertFalse((PROGRAM / "LICENSE").exists())
        self.assertTrue((PROGRAM / "requirements.txt").is_file())
        self.assertFalse((ROOT / "requirements.txt").exists())
        self.assertFalse((PROGRAM / "docs/README.md").exists())

    def test_component_identity(self) -> None:
        data = json.loads((ROOT / "suite-pythoine-component.json").read_text(encoding="utf-8"))
        self.assertEqual(data["id"], "gitten")
        self.assertEqual(data["name"], "gitten")
        self.assertEqual(data["version"], "0.2.7")
        self.assertEqual(data["publisher_id"], "brunonlinespace")
        self.assertEqual(data["component_kind"], "extension")
        self.assertEqual(data["portable_command"], ["main.py"])
        self.assertEqual(data["desktop_id"], "gitten")
        self.assertEqual(data["appstream_id"], "io.github.brunonlinespace.gitten")
        self.assertEqual(data["repository"], "https://github.com/pythoine/gitten")
        self.assertEqual(data["capabilities"], {"routing": False, "open": False, "create": False})
        self.assertEqual(data["extensions"], [])

    def test_desktop_identity_and_single_argument(self) -> None:
        text = (PROGRAM / "packaging/appimage/gitten.desktop").read_text(encoding="utf-8")
        self.assertIn("Name=gitten", text)
        self.assertIn("Exec=gitten %f", text)
        self.assertNotIn("%F", text)
        self.assertIn("Icon=gitten", text)
        self.assertIn("StartupWMClass=gitten", text)
        self.assertIn("X-AppImage-Version=0.2.7", text)
        meta = (PROGRAM / "packaging/appimage/io.github.brunonlinespace.gitten.metainfo.xml").read_text(encoding="utf-8")
        self.assertIn("<id>io.github.brunonlinespace.gitten</id>", meta)
        self.assertIn("<name>gitten</name>", meta)
        self.assertIn('<release version="0.2.7"', meta)

    def test_required_launchers_are_executable(self) -> None:
        for path in (ROOT / "main.py", PROGRAM / "tools/release_check.py", PROGRAM / "packaging/fedora/build-appimage.sh", PROGRAM / "packaging/fedora/test-appimage.sh", PROGRAM / "packaging/appimage/AppRun", PROGRAM / "portable/run-gitten.sh"):
            self.assertNotEqual(path.stat().st_mode & 0o111, 0, str(path))

    def test_documentation_is_bundled_from_canonical_readme(self) -> None:
        spec = (PROGRAM / "packaging/pyinstaller/gitten.spec").read_text(encoding="utf-8")
        builder = (PROGRAM / "packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")
        self.assertIn('(str(source_root / "README.md"), ".")', spec)
        self.assertIn('"$SOURCE_ROOT/README.md" "$APPDIR/usr/share/doc/gitten/README.md"', builder)
        self.assertIn('python -m pip install -r "$PROGRAM_ROOT/requirements.txt"', builder)
        self.assertIn('APP_VERSION="0.2.7"', builder)

    def test_builder_is_non_privileged(self) -> None:
        text = (PROGRAM / "packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")
        for forbidden in ("sudo ", "dnf install", "pkexec", "su -c"):
            self.assertNotIn(forbidden, text)

    def test_application_owned_theme_resources(self) -> None:
        dark = PROGRAM / "assets/styles/breeze-dark.qss"
        light = PROGRAM / "assets/styles/breeze-light.qss"
        self.assertTrue(dark.is_file())
        self.assertTrue(light.is_file())
        self.assertFalse((PROGRAM / "packaging/appimage/styles").exists())
        for path in (PROGRAM / "packaging/appimage/AppRun", PROGRAM / "packaging/fedora/build-appimage.sh"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("GITTEN_APPIMAGE_THEME", "GITTEN_PAD_APPIMAGE_THEME", "--appimage-theme", "/usr/share/gitten/styles"):
                self.assertNotIn(forbidden, text)

if __name__ == "__main__":
    unittest.main()
