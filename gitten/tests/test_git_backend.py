from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gitten.git_backend import GitError, GitRepository


@unittest.skipUnless(shutil.which("git"), "git executable is required")
class GitBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.repo = GitRepository.init(self.root)
        self._git("config", "user.name", "gitten QA")
        self._git("config", "user.email", "gitten@example.invalid")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.repo.git_executable, "-C", str(self.root), *args],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def test_untracked_stage_commit_and_history(self) -> None:
        (self.root / "hello.txt").write_text("hello\n", encoding="utf-8")
        status = self.repo.status()
        self.assertEqual(len(status), 1)
        self.assertTrue(status[0].untracked)
        self.repo.stage("hello.txt")
        status = self.repo.status()
        self.assertTrue(status[0].staged)
        self.repo.commit("Initial commit")
        self.assertEqual(self.repo.status(), [])
        history = self.repo.history()
        self.assertEqual(history[0].subject, "Initial commit")

    def test_unstaged_diff_and_discard(self) -> None:
        path = self.root / "file.txt"
        path.write_text("one\n", encoding="utf-8")
        self.repo.stage("file.txt")
        self.repo.commit("Base")
        path.write_text("one\ntwo\n", encoding="utf-8")
        change = self.repo.status()[0]
        self.assertTrue(change.unstaged)
        self.assertIn("+two", self.repo.diff(change, "unstaged"))
        self.repo.discard(change)
        self.assertEqual(path.read_text(encoding="utf-8"), "one\n")

    def test_branch_creation_and_switch(self) -> None:
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.repo.stage("base.txt")
        self.repo.commit("Base")
        original = self.repo.branch()
        self.repo.create_branch("feature-test")
        self.assertEqual(self.repo.branch(), "feature-test")
        self.repo.switch_branch(original)
        self.assertEqual(self.repo.branch(), original)

    def test_repository_discovery_from_child(self) -> None:
        child = self.root / "a" / "b"
        child.mkdir(parents=True)
        discovered = GitRepository(child)
        self.assertEqual(discovered.root, self.root.resolve())

    def test_repository_discovery_from_file(self) -> None:
        child = self.root / "a" / "b"
        child.mkdir(parents=True)
        target = child / "inside.txt"
        target.write_text("inside\n", encoding="utf-8")
        discovered = GitRepository(target)
        self.assertEqual(discovered.root, self.root.resolve())

    def test_repository_discovery_rejects_missing_path(self) -> None:
        with self.assertRaises(GitError):
            GitRepository(self.root / "missing.txt")

    def test_discard_refuses_conflicted_path(self) -> None:
        path = self.root / "conflict.txt"
        path.write_text("base\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Base")
        base_branch = self.repo.branch()
        self.repo.create_branch("other")
        path.write_text("other\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Other")
        self.repo.switch_branch(base_branch)
        path.write_text("main\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Main")
        merge = subprocess.run(
            [self.repo.git_executable, "-C", str(self.root), "merge", "other"],
            check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.assertNotEqual(merge.returncode, 0)
        change = next(c for c in self.repo.status() if c.path == "conflict.txt")
        self.assertTrue(change.conflicted)
        with self.assertRaises(GitError):
            self.repo.discard(change)

    def test_clone_local_repository_with_spaces(self) -> None:
        source_file = self.root / "source.txt"
        source_file.write_text("source\n", encoding="utf-8")
        self.repo.stage("source.txt")
        self.repo.commit("Source commit")
        destination = Path(self.temp.name) / "clone with spaces"
        cloned = GitRepository.clone(str(self.root), destination)
        self.assertEqual((destination / "source.txt").read_text(encoding="utf-8"), "source\n")
        remotes = cloned.remotes()
        self.assertEqual(len(remotes), 1)
        self.assertEqual(remotes[0].name, "origin")
        self.assertEqual(Path(remotes[0].fetch_url).resolve(), self.root.resolve())

    def test_clone_failure_is_reported(self) -> None:
        destination = Path(self.temp.name) / "failed clone"
        with self.assertRaises(GitError):
            GitRepository.clone(str(Path(self.temp.name) / "missing-source"), destination)
        with self.assertRaises(GitError):
            GitRepository(destination)

    def test_remote_lifecycle_preserves_distinct_push_url(self) -> None:
        initial_fetch = str(Path(self.temp.name) / "fetch-one.git")
        updated_fetch = str(Path(self.temp.name) / "fetch-two.git")
        push_url = str(Path(self.temp.name) / "push.git")
        self.repo.add_remote("origin", initial_fetch)
        self._git("remote", "set-url", "--push", "origin", push_url)
        remote = self.repo.remotes()[0]
        self.assertEqual((remote.name, remote.fetch_url, remote.push_url), ("origin", initial_fetch, push_url))
        self.repo.set_remote_url("origin", updated_fetch)
        remote = self.repo.remotes()[0]
        self.assertEqual(remote.fetch_url, updated_fetch)
        self.assertEqual(remote.push_url, push_url)
        (self.root / "keep.txt").write_text("keep\n", encoding="utf-8")
        self.repo.stage("keep.txt")
        self.repo.commit("Keep history")
        oid = self.repo.history()[0].oid
        self.repo.remove_remote("origin")
        self.assertEqual(self.repo.remotes(), [])
        self.assertEqual(self.repo.history()[0].oid, oid)
        self.assertTrue((self.root / "keep.txt").is_file())

    def test_multiple_remotes_are_reported(self) -> None:
        self.repo.add_remote("origin", "https://example.invalid/origin.git")
        self.repo.add_remote("backup", "ssh://example.invalid/backup.git")
        self.assertEqual([remote.name for remote in self.repo.remotes()], ["backup", "origin"])

    def test_remote_validation_and_git_errors(self) -> None:
        with self.assertRaises(GitError):
            self.repo.add_remote("", "https://example.invalid/repo.git")
        with self.assertRaises(GitError):
            self.repo.add_remote("origin", "")
        with self.assertRaises(GitError):
            self.repo.remove_remote("missing")


    def _make_bare_remote(self, name: str = "remote.git") -> Path:
        remote = Path(self.temp.name) / name
        subprocess.run(
            [self.repo.git_executable, "init", "--bare", "--initial-branch=main", str(remote)],
            check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        return remote

    def _commit_file(self, name: str, content: str, message: str) -> None:
        (self.root / name).write_text(content, encoding="utf-8")
        self.repo.stage(name)
        self.repo.commit(message)

    def test_remote_branches_upstream_and_ahead_behind(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        branch = self.repo.branch()
        self._git("push", "--set-upstream", "origin", branch)
        remotes = [item.name for item in self.repo.remote_branches()]
        self.assertIn(f"origin/{branch}", remotes)
        self.assertEqual(self.repo.branch_upstream(branch), f"origin/{branch}")
        self.assertEqual(self.repo.branch_ahead_behind(branch), (0, 0))
        self._commit_file("ahead.txt", "ahead\n", "Ahead")
        self.assertEqual(self.repo.branch_ahead_behind(branch), (1, 0))
        info = next(item for item in self.repo.branch_infos() if item.name == branch)
        self.assertEqual(info.status_text, "1 ahead")

    def test_diverged_ahead_behind_after_fetch(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        branch = self.repo.branch()
        self._git("push", "--set-upstream", "origin", branch)
        other = Path(self.temp.name) / "other"
        subprocess.run([self.repo.git_executable, "clone", str(remote), str(other)], check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([self.repo.git_executable, "-C", str(other), "config", "user.name", "Other"], check=True)
        subprocess.run([self.repo.git_executable, "-C", str(other), "config", "user.email", "other@example.invalid"], check=True)
        (other / "remote.txt").write_text("remote\n", encoding="utf-8")
        subprocess.run([self.repo.git_executable, "-C", str(other), "add", "remote.txt"], check=True)
        subprocess.run([self.repo.git_executable, "-C", str(other), "commit", "-m", "Remote"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([self.repo.git_executable, "-C", str(other), "push"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._git("fetch", "--prune")
        self.assertEqual(self.repo.branch_ahead_behind(branch), (0, 1))
        self._commit_file("local.txt", "local\n", "Local")
        self.assertEqual(self.repo.branch_ahead_behind(branch), (1, 1))
        info = next(item for item in self.repo.branch_infos() if item.name == branch)
        self.assertEqual(info.status_text, "1 ahead, 1 behind")

    def test_set_and_unset_upstream(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        branch = self.repo.branch()
        self._git("push", "origin", f"{branch}:{branch}")
        self._git("fetch", "origin")
        self.assertIsNone(self.repo.branch_upstream(branch))
        self.repo.set_upstream(branch, f"origin/{branch}")
        self.assertEqual(self.repo.branch_upstream(branch), f"origin/{branch}")
        self.repo.unset_upstream(branch)
        self.assertIsNone(self.repo.branch_upstream(branch))
        with self.assertRaises(GitError):
            self.repo.unset_upstream(branch)

    def test_fetch_exposes_new_remote_branch(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        base = self.repo.branch()
        self._git("push", "origin", f"{base}:{base}")
        other = Path(self.temp.name) / "remote-worker"
        subprocess.run([self.repo.git_executable, "clone", str(remote), str(other)], check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([self.repo.git_executable, "-C", str(other), "config", "user.name", "Other"], check=True)
        subprocess.run([self.repo.git_executable, "-C", str(other), "config", "user.email", "other@example.invalid"], check=True)
        subprocess.run([self.repo.git_executable, "-C", str(other), "switch", "-c", "remote-new"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        (other / "remote-new.txt").write_text("new\n", encoding="utf-8")
        subprocess.run([self.repo.git_executable, "-C", str(other), "add", "remote-new.txt"], check=True)
        subprocess.run([self.repo.git_executable, "-C", str(other), "commit", "-m", "Remote branch"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([self.repo.git_executable, "-C", str(other), "push", "-u", "origin", "remote-new"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotIn("origin/remote-new", [item.name for item in self.repo.remote_branches()])
        self._git("fetch", "--prune")
        self.assertIn("origin/remote-new", [item.name for item in self.repo.remote_branches()])

    def test_create_branch_from_local_start_point(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        base = self.repo.branch()
        self.repo.create_branch("source-local")
        self._commit_file("source.txt", "source\n", "Source")
        self.repo.switch_branch(base)
        self.repo.create_branch("from-local", "source-local")
        self.assertEqual(self.repo.branch(), "from-local")
        self.assertTrue((self.root / "source.txt").is_file())

    def test_create_from_remote_branch(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        base = self.repo.branch()
        self._git("push", "origin", f"{base}:feature-source")
        self._git("fetch", "origin")
        self.repo.create_branch("feature-local", "origin/feature-source")
        self.assertEqual(self.repo.branch(), "feature-local")
        self.assertEqual(self.repo.branch_upstream("feature-local"), "origin/feature-source")

    def test_rename_branch_preserves_upstream(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        branch = self.repo.branch()
        self._git("push", "--set-upstream", "origin", branch)
        self.repo.rename_branch(branch, "renamed")
        self.assertEqual(self.repo.branch(), "renamed")
        self.assertEqual(self.repo.branch_upstream("renamed"), f"origin/{branch}")

    def test_safe_delete_merged_and_refuse_unmerged_or_current(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        base = self.repo.branch()
        self.repo.create_branch("merged-empty")
        self.repo.switch_branch(base)
        self.repo.delete_branch("merged-empty")
        self.assertNotIn("merged-empty", self.repo.branches())
        self.repo.create_branch("unmerged")
        self._commit_file("feature.txt", "feature\n", "Feature")
        with self.assertRaises(GitError):
            self.repo.delete_branch("unmerged")
        self.repo.switch_branch(base)
        with self.assertRaises(GitError):
            self.repo.delete_branch("unmerged")
        self.assertIn("unmerged", self.repo.branches())

    def test_first_push_sets_upstream_and_subsequent_push_works(self) -> None:
        self._commit_file("base.txt", "base\n", "Base")
        remote = self._make_bare_remote()
        self.repo.add_remote("origin", str(remote))
        branch = self.repo.branch()
        args = self.repo.first_push_args(branch, "origin", branch, set_upstream=True)
        self._git(*args)
        self.assertEqual(self.repo.branch_upstream(branch), f"origin/{branch}")
        self._commit_file("next.txt", "next\n", "Next")
        self._git("push")
        self.assertEqual(self.repo.branch_ahead_behind(branch), (0, 0))

    def test_first_push_arguments_respect_selected_remote_and_branch(self) -> None:
        self.assertEqual(
            self.repo.first_push_args("feature", "backup", "published-feature", set_upstream=True),
            ["push", "--set-upstream", "backup", "feature:published-feature"],
        )
        self.assertEqual(
            self.repo.first_push_args("feature", "backup", "published-feature", set_upstream=False),
            ["push", "backup", "feature:published-feature"],
        )
        with self.assertRaises(GitError):
            self.repo.first_push_args("", "origin", "main")


    def test_stage_and_unstage_single_hunk_preserves_worktree(self) -> None:
        path = self.root / "multi.txt"
        base = [f"line {i}\n" for i in range(1, 25)]
        path.write_text("".join(base), encoding="utf-8")
        self.repo.stage("multi.txt")
        self.repo.commit("Base multi")
        edited = base.copy()
        edited[1] = "line 2 changed\n"
        edited[20] = "line 21 changed\n"
        path.write_text("".join(edited), encoding="utf-8")
        before = path.read_bytes()
        change = next(c for c in self.repo.status() if c.path == "multi.txt")
        hunks = self.repo.diff_hunks(change, "unstaged")
        self.assertEqual(len(hunks), 2)
        self.repo.stage_hunk(hunks[0])
        self.assertEqual(path.read_bytes(), before)
        change = next(c for c in self.repo.status() if c.path == "multi.txt")
        staged = self.repo.diff(change, "staged")
        unstaged = self.repo.diff(change, "unstaged")
        self.assertIn("line 2 changed", staged)
        self.assertNotIn("line 21 changed", staged)
        self.assertIn("line 21 changed", unstaged)
        self.assertNotIn("line 2 changed", unstaged)
        staged_hunks = self.repo.diff_hunks(change, "staged")
        self.assertEqual(len(staged_hunks), 1)
        self.repo.unstage_hunk(staged_hunks[0])
        self.assertEqual(path.read_bytes(), before)
        change = next(c for c in self.repo.status() if c.path == "multi.txt")
        self.assertEqual(self.repo.diff_hunks(change, "staged"), [])
        self.assertEqual(len(self.repo.diff_hunks(change, "unstaged")), 2)

    def test_hunks_unavailable_for_untracked_file(self) -> None:
        (self.root / "new.txt").write_text("new\n", encoding="utf-8")
        change = next(c for c in self.repo.status() if c.path == "new.txt")
        self.assertTrue(change.untracked)
        self.assertEqual(self.repo.diff_hunks(change, "untracked"), [])

    def test_status_signature_changes_with_working_tree(self) -> None:
        self.assertEqual(self.repo.status_signature(), ())
        (self.root / "watch.txt").write_text("watch\n", encoding="utf-8")
        first = self.repo.status_signature()
        self.assertTrue(first)
        self.repo.stage("watch.txt")
        second = self.repo.status_signature()
        self.assertNotEqual(first, second)


    def test_multi_stage_unstage_and_discard(self) -> None:
        for name in ("a.txt", "b.txt"):
            (self.root / name).write_text(f"{name}\n", encoding="utf-8")
        self.repo.stage_many(["a.txt", "b.txt", "a.txt"])
        staged = {c.path for c in self.repo.status() if c.staged}
        self.assertEqual(staged, {"a.txt", "b.txt"})
        self.repo.unstage_many(["a.txt", "b.txt"])
        self.assertTrue(all(c.untracked for c in self.repo.status()))
        changes = self.repo.status()
        self.repo.discard_many(changes)
        self.assertFalse((self.root / "a.txt").exists())
        self.assertFalse((self.root / "b.txt").exists())
        self.assertEqual(self.repo.status(), [])

    def test_identity_local_global_and_clear_override(self) -> None:
        config = Path(self.temp.name) / "global.gitconfig"
        with patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}, clear=False):
            self.repo.clear_local_identity()
            identity = self.repo.identity()
            self.assertFalse(identity.configured)
            self.repo.set_identity("Global Person", "global@example.invalid", scope="global")
            identity = self.repo.identity()
            self.assertEqual((identity.name, identity.email), ("Global Person", "global@example.invalid"))
            self.repo.set_identity("Local Person", "local@example.invalid", scope="local")
            identity = self.repo.identity()
            self.assertEqual((identity.name, identity.email), ("Local Person", "local@example.invalid"))
            self.assertTrue(identity.name_source)
            self.repo.clear_local_identity()
            identity = self.repo.identity()
            self.assertEqual((identity.name, identity.email), ("Global Person", "global@example.invalid"))

    def test_identity_error_detection(self) -> None:
        self.assertTrue(GitRepository.is_identity_error("Author identity unknown"))
        self.assertTrue(GitRepository.is_identity_error("fatal: unable to auto-detect email address"))
        self.assertFalse(GitRepository.is_identity_error("nothing to commit"))

    def test_conflict_stages_and_merge_abort(self) -> None:
        path = self.root / "conflict.txt"
        path.write_text("base\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Base")
        base_branch = self.repo.branch()
        self.repo.create_branch("other")
        path.write_text("other\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Other")
        self.repo.switch_branch(base_branch)
        path.write_text("main\n", encoding="utf-8")
        self.repo.stage("conflict.txt")
        self.repo.commit("Main")
        merge = subprocess.run([self.repo.git_executable, "-C", str(self.root), "merge", "other"], check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotEqual(merge.returncode, 0)
        self.assertEqual(self.repo.operation_state(), "merge")
        stages = self.repo.conflict_stages("conflict.txt")
        self.assertEqual(stages.base, "base\n")
        self.assertEqual(stages.ours, "main\n")
        self.assertEqual(stages.theirs, "other\n")
        self.repo.abort_operation()
        self.assertIsNone(self.repo.operation_state())
        self.assertEqual(path.read_text(encoding="utf-8"), "main\n")

    def test_conflict_can_be_resolved_and_merge_continued(self) -> None:
        path = self.root / "merge.txt"
        path.write_text("base\n", encoding="utf-8")
        self.repo.stage("merge.txt")
        self.repo.commit("Base")
        base_branch = self.repo.branch()
        self.repo.create_branch("other")
        path.write_text("other\n", encoding="utf-8")
        self.repo.stage("merge.txt")
        self.repo.commit("Other")
        self.repo.switch_branch(base_branch)
        path.write_text("main\n", encoding="utf-8")
        self.repo.stage("merge.txt")
        self.repo.commit("Main")
        subprocess.run([self.repo.git_executable, "-C", str(self.root), "merge", "other"], check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        path.write_text("resolved\n", encoding="utf-8")
        self.repo.stage("merge.txt")
        self.repo.continue_operation()
        self.assertIsNone(self.repo.operation_state())
        self.assertEqual(self.repo.status(), [])
        self.assertEqual(path.read_text(encoding="utf-8"), "resolved\n")

    def test_history_changed_files_restore_and_revert(self) -> None:
        path = self.root / "history.txt"
        path.write_text("one\n", encoding="utf-8")
        self.repo.stage("history.txt")
        self.repo.commit("One")
        first = self.repo.history()[0].oid
        path.write_text("two\n", encoding="utf-8")
        self.repo.stage("history.txt")
        self.repo.commit("Two")
        second = self.repo.history()[0].oid
        files = self.repo.commit_files(second)
        self.assertEqual([(f.status, f.path) for f in files], [("M", "history.txt")])
        self.assertIn("+two", self.repo.show_commit_file(second, "history.txt"))
        self.repo.restore_path("history.txt", source=first)
        self.assertEqual(path.read_text(encoding="utf-8"), "one\n")
        self.repo.stage("history.txt")
        self.repo.commit("Restore one")
        before_revert = len(self.repo.history())
        self.repo.revert_commit(self.repo.history()[0].oid)
        self.assertEqual(len(self.repo.history()), before_revert + 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "two\n")


if __name__ == "__main__":
    unittest.main()
