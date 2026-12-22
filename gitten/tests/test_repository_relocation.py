"""Filesystem transaction regression tests using disposable repositories."""
from __future__ import annotations

import errno
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gitten.git_backend import GitRepository
from gitten import repository_relocation as relocation


@unittest.skipUnless(shutil.which("git"), "Git executable required")
class RelocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "source"
        self.repo = GitRepository.init(self.source)
        self.repo.set_identity("Relocation QA", "qa@example.invalid", scope="local")
        (self.source / "tracked").write_text("committed")
        self.repo.stage("tracked")
        self.repo.commit("Initial")
        (self.source / "tracked").write_text("staged")
        self.repo.stage("tracked")
        (self.source / "tracked").write_text("unstaged")
        (self.source / "untracked").write_bytes(b"\x00local\xff")
        (self.source / ".ignored").write_text("not in Git")
        self.parent = self.root / "new parent"
        self.parent.mkdir()
        self.destination = self.parent / self.source.name
        self.journal = self.root / "settings" / "repository-relocation.json"
        self.config = self.journal.parent / "gitten.json"

    def tx(self, destination=None):
        return relocation.RelocationTransaction(self.source, destination or self.destination, self.journal, "qa-id")

    def commit_registration(self, tx):
        self.config.write_text(json.dumps({"repositories": [{"id": "qa-id", "folder": str(tx.destination)}]}))
        return tx.finish(self.config)

    def assert_contents(self, path):
        self.assertEqual((path / "tracked").read_text(), "unstaged")
        self.assertEqual((path / "untracked").read_bytes(), b"\x00local\xff")
        self.assertEqual((path / ".ignored").read_text(), "not in Git")
        self.assertEqual(subprocess.check_output(["git", "-C", str(path), "show", ":tracked"]), b"staged")
        self.assertEqual(len(GitRepository(path).history()), 1)

    def cross_patch(self, tx):
        real = relocation._rename_exclusive
        def rename(src, dst):
            if src == tx.source and dst == tx.destination:
                raise OSError(errno.EXDEV, "simulated cross-device rename")
            return real(src, dst)
        return patch.object(relocation, "_rename_exclusive", side_effect=rename)

    def test_same_filesystem_move_exact_data_and_journal(self):
        original = (self.source / ".git/index").read_bytes()
        tx = self.tx()
        tx.move()
        self.assertFalse(self.source.exists())
        self.assertTrue(self.journal.is_file())
        self.assertEqual((self.destination / ".git/index").read_bytes(), original)
        self.assertIsNone(self.commit_registration(tx))
        self.assertFalse(self.journal.exists())
        self.assert_contents(self.destination)

    def test_cross_device_copy_preserves_bytes_links_permissions(self):
        if os.name == "posix":
            (self.source / "executable").write_text("script")
            (self.source / "executable").chmod(0o755)
            os.link(self.source / "executable", self.source / "hardlink")
            (self.source / "relative-link").symlink_to("tracked")
            if hasattr(os, "setxattr"):
                try:
                    os.setxattr(self.source / "executable", "user.gitten-qa", b"attribute")
                except OSError:
                    pass
        tx = self.tx()
        original_index = (self.source / ".git/index").read_bytes()
        with self.cross_patch(tx):
            tx.move()
        self.assertTrue(tx.backup.is_dir())
        self.assertFalse(self.source.exists())
        self.assertEqual((self.destination / ".git/index").read_bytes(), original_index)
        self.assertIsNone(self.commit_registration(tx))
        self.assertFalse(tx.backup.exists())
        self.assertFalse(self.journal.exists())
        self.assert_contents(self.destination)
        if os.name == "posix":
            self.assertEqual((self.destination / "executable").stat().st_mode & 0o777, 0o755)
            self.assertEqual((self.destination / "executable").stat().st_ino,
                             (self.destination / "hardlink").stat().st_ino)
            self.assertEqual(os.readlink(self.destination / "relative-link"), "tracked")

    def test_collision_refused_without_overwrite_including_race(self):
        self.destination.mkdir()
        marker = self.destination / "existing"
        marker.write_text("keep")
        with self.assertRaises(relocation.RelocationError):
            self.tx().move()
        self.assertEqual(marker.read_text(), "keep")
        self.assert_contents(self.source)
        marker.unlink()
        self.destination.rmdir()
        tx = self.tx()
        real = relocation._rename_exclusive
        def collision(src, dst):
            dst.mkdir()  # An empty directory must not be overwritten either.
            return real(src, dst)
        with patch.object(relocation, "_rename_exclusive", side_effect=collision):
            with self.assertRaises(relocation.RelocationError):
                tx.move()
        self.assertTrue(self.destination.is_dir())
        self.assertTrue(self.source.is_dir())
        self.assertFalse(self.journal.exists())

    def test_invalid_destination_and_git_lock_refused(self):
        with self.assertRaises(relocation.RelocationError):
            self.tx(self.source / "nested").move()
        lock = self.source / ".git/index.lock"
        lock.touch()
        with self.assertRaisesRegex(relocation.RelocationError, "lock"):
            self.tx().move()
        self.assertTrue(lock.exists())
        self.assertFalse(self.destination.exists())

    def test_linked_worktree_and_external_git_metadata_refused(self):
        worktree = self.root / "linked"
        subprocess.run(["git", "-C", str(self.source), "worktree", "add", "-b", "other", str(worktree)],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with self.assertRaisesRegex(relocation.RelocationError, "worktree"):
            self.tx().move()
        self.assertTrue(self.source.exists())
        linked = relocation.RelocationTransaction(worktree, self.parent / "linked", self.journal, "qa-id")
        with self.assertRaisesRegex(relocation.RelocationError, "self-contained"):
            linked.move()
        self.assertTrue(worktree.exists())

    def test_alternates_and_nested_repository_refused(self):
        alternates = self.source / ".git/objects/info/alternates"
        alternates.write_text(str(self.root / "external"))
        with self.assertRaisesRegex(relocation.RelocationError, "alternates"):
            self.tx().move()
        alternates.unlink()
        GitRepository.init(self.source / "nested")
        with self.assertRaisesRegex(relocation.RelocationError, "Nested Git"):
            self.tx().move()
        self.assertTrue(self.source.exists())

    def test_same_device_validation_failure_rolls_back(self):
        tx = self.tx()
        real = relocation._validate_git
        def validate(path):
            if path == self.destination:
                raise relocation.RelocationError("injected destination validation failure")
            return real(path)
        with patch.object(relocation, "_validate_git", side_effect=validate):
            with self.assertRaisesRegex(relocation.RelocationError, "injected"):
                tx.move()
        self.assert_contents(self.source)
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.journal.exists())

    def test_cross_device_copy_failure_preserves_original_and_recovery_copy(self):
        tx = self.tx()
        real = relocation._copy_tree
        def corrupt(src, dst):
            real(src, dst)
            (dst / "tracked").write_text("corrupted")
        with self.cross_patch(tx), patch.object(relocation, "_copy_tree", side_effect=corrupt):
            with self.assertRaisesRegex(relocation.RelocationError, "verification failed"):
                tx.move()
        self.assert_contents(self.source)
        self.assertFalse(self.destination.exists())
        self.assertTrue(tx.copy.exists())
        self.assertTrue(self.journal.exists())

    def test_cross_device_registry_failure_restores_original_retains_copy(self):
        tx = self.tx()
        with self.cross_patch(tx):
            tx.move()
        tx.rollback()
        self.assert_contents(self.source)
        self.assert_contents(self.destination)
        self.assertFalse(tx.backup.exists())
        self.assertTrue(self.journal.exists())

    def test_cross_device_external_change_after_copy_keeps_backup(self):
        tx = self.tx()
        with self.cross_patch(tx):
            tx.move()
        (tx.backup / "late-edit").write_text("external data")
        warning = self.commit_registration(tx)
        self.assertIn("cleanup needs attention", warning)
        self.assertEqual((tx.backup / "late-edit").read_text(), "external data")
        self.assert_contents(self.destination)
        self.assertTrue(self.journal.exists())

    def test_uncommitted_registration_never_deletes_original(self):
        tx = self.tx()
        with self.cross_patch(tx):
            tx.move()
        warning = tx.finish(self.config)  # No durable config was written.
        self.assertIn("cleanup needs attention", warning)
        self.assertTrue(tx.backup.exists())
        self.assertTrue(self.destination.exists())
        self.assertTrue(self.journal.exists())

    def test_existing_recovery_record_blocks_move(self):
        self.journal.parent.mkdir()
        self.journal.write_text("previous transaction")
        with self.assertRaises(relocation.RelocationError):
            self.tx().move()
        self.assertEqual(self.journal.read_text(), "previous transaction")
        self.assert_contents(self.source)
        self.assertFalse(self.destination.exists())

    def test_stale_registration_never_deletes_backup(self):
        tx = self.tx()
        with self.cross_patch(tx):
            tx.move()
        self.config.write_text(json.dumps({"repositories": [{"id": "qa-id", "folder": str(self.source)}]}))
        warning = tx.finish(self.config)
        self.assertIn("persisted registration does not point", warning)
        self.assertTrue(tx.backup.exists())
        self.assertTrue(tx.destination.exists())
        self.assertTrue(self.journal.exists())
