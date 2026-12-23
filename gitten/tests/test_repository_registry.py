from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gitten.repository_registry import ProfileRegistry, RepositoryRegistry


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

    def test_alphabetical_projection_never_mutates_stored_records(self):
        registry = RepositoryRegistry()
        registry.load([
            {"id": "z", "name": "Zulu", "folder": "/repo/first"},
            {"id": "b", "name": "alpha", "folder": "/repo/second"},
            {"id": "a", "name": "ALPHA", "folder": "/repo/third"},
            {"id": "m", "name": "Beta", "folder": "/repo/fourth"},
        ], "z")
        saved = registry.serialise()
        self.assertEqual([r.repository_id for r in registry.ordered_repositories()],
                         ["a", "b", "m", "z"])
        self.assertEqual(registry.serialise(), saved)
        self.assertEqual(registry.active_repository_id, "z")
        self.assertTrue(registry.rename("z", "aardvark"))
        self.assertEqual([r.repository_id for r in registry.ordered_repositories()],
                         ["z", "a", "b", "m"])
        self.assertEqual([r["id"] for r in registry.serialise()], ["z", "b", "a", "m"])
        self.assertTrue(registry.relink("m", "/repo/relocated"))
        reopened = RepositoryRegistry()
        reopened.load(registry.serialise(), registry.active_repository_id)
        self.assertEqual(reopened.ordered_repositories(), registry.ordered_repositories())
        self.assertEqual(reopened.active_repository_id, "z")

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


class ProfileRegistryTests(unittest.TestCase):
    def test_profiles_roundtrip_membership_and_active_filter(self) -> None:
        profiles = ProfileRegistry()
        pythoine = profiles.add("Pythoine")
        linspectacles = profiles.add("LinSpectacles")
        self.assertIsNotNone(pythoine)
        self.assertIsNotNone(linspectacles)
        self.assertIsNone(profiles.add("pythoine"))
        self.assertTrue(profiles.set_membership(pythoine.profile_id, "repo-a", True))
        self.assertTrue(profiles.set_membership(pythoine.profile_id, "repo-b", True))
        self.assertTrue(profiles.set_membership(linspectacles.profile_id, "repo-c", True))
        self.assertTrue(profiles.set_active(pythoine.profile_id))
        self.assertEqual(profiles.active_repository_ids(), {"repo-a", "repo-b"})
        raw = profiles.serialise()
        clone = ProfileRegistry()
        clone.load(raw, pythoine.profile_id)
        self.assertEqual(clone.active_repository_ids(), {"repo-a", "repo-b"})
        self.assertTrue(clone.prune_repository_ids({"repo-b", "repo-c"}))
        self.assertEqual(clone.active_repository_ids(), {"repo-b"})
        self.assertTrue(clone.remove(pythoine.profile_id))
        self.assertEqual(clone.active_profile_id, "")
        self.assertIsNone(clone.active_repository_ids())

    def test_profile_names_are_unique_and_membership_is_explicit(self) -> None:
        profiles = ProfileRegistry()
        item = profiles.add("Pythoine")
        self.assertFalse(profiles.rename(item.profile_id, ""))
        other = profiles.add("Other")
        self.assertFalse(profiles.rename(other.profile_id, "PYTHOINE"))
        self.assertTrue(profiles.rename(other.profile_id, "LinSpectacles"))
        self.assertFalse(profiles.set_membership(item.profile_id, "repo-a", False))
        self.assertTrue(profiles.set_membership(item.profile_id, "repo-a", True))
        self.assertFalse(profiles.set_membership(item.profile_id, "repo-a", True))
        self.assertTrue(profiles.set_membership(item.profile_id, "repo-a", False))


    def test_shared_registry_scopes_and_independent_last_repository_roundtrip(self):
        registry = RepositoryRegistry()
        a = registry.add_folder("/repo/a")
        b = registry.add_folder("/repo/b")
        c = registry.add_folder("/repo/c")
        profiles = ProfileRegistry()
        p = profiles.add("Pythoine").profile_id
        q = profiles.add("LinSpectacles").profile_id
        self.assertIsNone(profiles.add("All Repositories"))
        self.assertFalse(profiles.rename(p, "all repositories"))
        profiles.set_membership(p, a.repository_id, True)
        profiles.set_membership(p, b.repository_id, True)
        profiles.set_membership(q, b.repository_id, True)
        profiles.set_membership(q, c.repository_id, True)
        paths = [str(c.folder), str(b.folder), str(a.folder), "/legacy/unregistered"]
        profiles.set_active(p)
        self.assertEqual(profiles.scoped_repositories(registry), (a, b))
        self.assertEqual(profiles.scoped_recent_paths(registry, paths), paths[1:3])
        self.assertTrue(profiles.remember_repository(p, a.repository_id))
        self.assertFalse(profiles.remember_repository(p, c.repository_id))
        self.assertTrue(profiles.remember_repository(q, b.repository_id))
        self.assertTrue(profiles.remember_repository("", c.repository_id))
        copy = ProfileRegistry()
        copy.load(profiles.serialise(), p, profiles.serialise_last_repositories())
        self.assertEqual(copy.remembered_repository(), a.repository_id)
        copy.set_active(q)
        self.assertEqual(copy.remembered_repository(), b.repository_id)
        self.assertEqual(copy.scoped_recent_paths(registry, paths), paths[:2])
        copy.set_active("")
        self.assertEqual(copy.scoped_repositories(registry), (a, b, c))
        self.assertEqual(copy.scoped_recent_paths(registry, paths), paths)
        self.assertEqual(copy.remembered_repository(), c.repository_id)
        copy.set_membership(q, b.repository_id, False)
        self.assertEqual(copy.remembered_repository(q), "")
        self.assertTrue(copy.contains(b.repository_id, p))
        copy.remove(p)
        self.assertIsNotNone(registry.get(a.repository_id))
        self.assertEqual(copy.remembered_repository(p), "")
        registry.remove(c.repository_id)
        copy.prune_repository_ids({a.repository_id, b.repository_id})
        self.assertEqual(copy.remembered_repository(""), "")
        self.assertFalse(copy.contains(c.repository_id, q))

    def test_scoped_alphabetical_projection_preserves_mru_and_profile_data(self):
        registry = RepositoryRegistry()
        z, a, b = (registry.add_folder("/repo/" + folder, label)
                   for folder, label in (("one", "Zulu"), ("two", "alpha"), ("three", "Beta")))
        profiles = ProfileRegistry()
        p = profiles.add("Scoped").profile_id
        for record in (z, b):
            profiles.set_membership(p, record.repository_id, True)
        profiles.remember_repository(p, z.repository_id)
        profiles.set_active(p)
        saved = profiles.serialise()
        recent = [str(z.folder), str(a.folder), str(b.folder)]
        self.assertEqual(profiles.scoped_repositories(registry), (b, z))
        self.assertEqual(profiles.scoped_recent_paths(registry, recent), [recent[0], recent[2]])
        self.assertEqual(profiles.serialise(), saved)
        self.assertEqual(profiles.remembered_repository(), z.repository_id)
        profiles.set_active("")
        self.assertEqual(profiles.scoped_repositories(registry), (a, b, z))
        self.assertEqual(profiles.scoped_recent_paths(registry, recent), recent)

    def test_saved_ids_ignore_unknown_profiles_nonmembers_and_removed_records(self):
        profiles = ProfileRegistry()
        profiles.load([{"id": "p", "name": "P", "repositories": ["a"]}], "p",
                      {"p": "b", "unknown": "a", "": "missing"})
        self.assertEqual(profiles.remembered_repository(), "")
        self.assertEqual(profiles.remembered_repository("unknown"), "")
        profiles.prune_repository_ids({"a"})
        self.assertEqual(profiles.serialise_last_repositories(), {})



if __name__ == "__main__":
    unittest.main()
