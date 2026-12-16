from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gitten.repository_registry import RepositoryRegistry


class RepositoryRegistryTests(unittest.TestCase):
    def test_add_rename_relink_remove_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "one"
            second = root / "two"
            first.mkdir(); second.mkdir()
            registry = RepositoryRegistry()
            item = registry.add_folder(first, "First")
            self.assertEqual(len(registry.repositories), 1)
            self.assertEqual(registry.add_folder(first).repository_id, item.repository_id)
            self.assertTrue(registry.rename(item.repository_id, "Renamed"))
            self.assertTrue(registry.relink(item.repository_id, second))
            self.assertEqual(registry.get(item.repository_id).name, "Renamed")
            self.assertEqual(registry.get(item.repository_id).folder, second.resolve())
            self.assertTrue(registry.set_active(item.repository_id))
            self.assertFalse(registry.remove(item.repository_id))
            self.assertTrue(registry.set_active(""))
            raw = registry.serialise()
            clone = RepositoryRegistry()
            clone.load(raw, "")
            self.assertEqual(clone.repositories[0].name, "Renamed")
            self.assertEqual(clone.repositories[0].folder, second.resolve())
            self.assertTrue(clone.remove(item.repository_id))
            self.assertEqual(clone.repositories, ())

    def test_load_rejects_duplicates_and_bad_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "repo"
            folder.mkdir()
            raw = [
                {"id": "a", "name": "A", "folder": str(folder)},
                {"id": "b", "name": "Duplicate", "folder": str(folder)},
                {"id": "", "name": "Bad", "folder": str(folder / "bad")},
            ]
            registry = RepositoryRegistry()
            registry.load(raw, "missing")
            self.assertEqual(len(registry.repositories), 1)
            self.assertEqual(registry.repositories[0].repository_id, "a")
            self.assertEqual(registry.active_repository_id, "")


if __name__ == "__main__":
    unittest.main()
