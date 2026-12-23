"""Regression tests for the 0.1.5 registration and repository-switch corrective."""
from __future__ import annotations

import ast
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from enum import IntFlag
from unittest.mock import Mock, patch

from gitten.git_backend import GitError, GitRepository, NotGitRepositoryError, Remote
from gitten.repository_registry import ProfileRegistry, RepositoryRegistry

APP_TREE = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text())


def source_method(class_name, method_name, **namespace):
    """Execute an actual UI method in isolation when a Qt runtime is unavailable."""
    body = APP_TREE.body if class_name is None else next(node for node in APP_TREE.body if isinstance(node, ast.ClassDef) and node.name == class_name).body
    method = next(node for node in body if isinstance(node, ast.FunctionDef) and node.name == method_name)
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), method], type_ignores=[])
    ns = dict(namespace)
    exec(compile(ast.fix_missing_locations(module), "<app.py regression extraction>", "exec"), ns)
    return ns[method_name]


class Answer(IntFlag):
    Yes = 1
    No = 2


def repository_resolver(response=Answer.No):
    message_box = SimpleNamespace(StandardButton=Answer, question=Mock(return_value=response), warning=Mock())
    resolve = source_method(None, "resolve_repository", Path=Path, os=os,
                            GitRepository=GitRepository, GitError=GitError,
                            NotGitRepositoryError=NotGitRepositoryError,
                            QMessageBox=message_box, app_dialog_title=str)
    return resolve, message_box


@unittest.skipUnless(shutil.which("git"), "Git executable required")
class RepositoryWorkflowTests(unittest.TestCase):
    def test_registration_folder_discovery_returns_real_root(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = GitRepository.init(Path(temp) / "project")
            sub = repo.root / "subdir"
            sub.mkdir()
            chooser = Mock()
            chooser.getExistingDirectory.return_value = str(sub)
            resolve, message_box = repository_resolver()
            choose = source_method("RepositoriesDialog", "_choose_git_repository",
                                   QFileDialog=chooser, resolve_repository=resolve, GitError=GitError,
                                   subprocess=subprocess, QMessageBox=message_box, app_dialog_title=str)
            self.assertEqual(choose(object(), "Register", Path(temp)), repo.root)
            message_box.warning.assert_not_called()
            message_box.question.assert_not_called()
            chooser.getExistingDirectory.return_value = temp
            self.assertIsNone(choose(object(), "Register", Path(temp)))
            message_box.question.assert_called_once()
            message_box.warning.assert_not_called()
            self.assertFalse((Path(temp) / ".git").exists())

    def test_offer_initialisation_declined_preserves_plain_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "keep.txt").write_text("existing content")
            resolve, box = repository_resolver(Answer.No)
            self.assertEqual(resolve(object(), root), (None, False))
            args = box.question.call_args.args
            self.assertIn("fatal: not a git repository", args[2])
            self.assertIn("Initialise a new Git repository", args[2])
            self.assertEqual(args[-1], Answer.No)
            self.assertFalse((root / ".git").exists())
            self.assertEqual((root / "keep.txt").read_text(), "existing content")

    def test_offer_initialisation_accept_creates_main_without_staging(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "keep.txt").write_text("existing content")
            resolve, box = repository_resolver(Answer.Yes)
            repo, initialised = resolve(object(), root)
            self.assertTrue(initialised)
            self.assertEqual(repo.root, root.resolve())
            self.assertEqual(repo.branch(), "main")
            self.assertTrue((root / ".git").is_dir())
            self.assertEqual((root / "keep.txt").read_text(), "existing content")
            self.assertEqual([(change.path, change.untracked) for change in repo.status()], [("keep.txt", True)])
            self.assertEqual(repo.history(), [])
            box.question.assert_called_once()

    def test_other_git_failures_or_quiet_open_never_offer_initialise(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resolve, box = repository_resolver(Answer.Yes)
            with self.assertRaises(GitError):
                resolve(object(), root, allow_initialise=False)
            with self.assertRaises(GitError):
                resolve(object(), root / "missing")
            broken = root / "broken"
            broken.mkdir()
            (broken / ".git").write_text("not valid git metadata")
            with self.assertRaises(GitError):
                resolve(object(), broken)
            self.assertEqual((broken / ".git").read_text(), "not valid git metadata")
            self.assertFalse((root / ".git").exists())
            box.question.assert_not_called()

    def test_register_accepts_confirmed_initialisation_and_uses_new_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resolve, box = repository_resolver(Answer.Yes)
            chooser = Mock()
            chooser.getExistingDirectory.return_value = str(root)
            choose = source_method("RepositoriesDialog", "_choose_git_repository", QFileDialog=chooser,
                                   resolve_repository=resolve, GitError=GitError, subprocess=subprocess,
                                   QMessageBox=box, app_dialog_title=str)
            self.assertEqual(choose(object(), "Register", root), root.resolve())
            self.assertEqual(GitRepository(root).branch(), "main")
            box.question.assert_called_once()

    def test_open_accept_initialises_then_activates_and_offers_remote(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resolve, box = repository_resolver(Answer.Yes)
            open_repo = source_method("GittenWindow", "open_repository", resolve_repository=resolve,
                                      GitError=GitError, subprocess=subprocess)
            state = SimpleNamespace(_git_busy=Mock(return_value=False), _activate_repository=Mock(),
                                    show_git_error=Mock(), _offer_initialised_repository_remote=Mock())
            open_repo(state, root)
            repo = state._activate_repository.call_args.args[0]
            self.assertEqual(repo.root, root.resolve())
            state._offer_initialised_repository_remote.assert_called_once_with(repo)
            state.show_git_error.assert_not_called()
            box.question.assert_called_once()

    def test_open_decline_or_quiet_never_activates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resolve, box = repository_resolver(Answer.No)
            open_repo = source_method("GittenWindow", "open_repository", resolve_repository=resolve,
                                      GitError=GitError, subprocess=subprocess)
            state = SimpleNamespace(_git_busy=Mock(return_value=False), _activate_repository=Mock(),
                                    show_git_error=Mock(), _offer_initialised_repository_remote=Mock())
            open_repo(state, root)
            open_repo(state, root, quiet=True)
            state._activate_repository.assert_not_called()
            state.show_git_error.assert_not_called()
            state._offer_initialised_repository_remote.assert_not_called()
            box.question.assert_called_once()
            self.assertFalse((root / ".git").exists())

    def test_open_activates_register_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            first = GitRepository.init(Path(temp) / "alpha")
            second = GitRepository.init(Path(temp) / "beta")
            state = SimpleNamespace(repository=None, repository_registry=RepositoryRegistry(),
                                    profile_registry=ProfileRegistry(),
                                    _remember_repository=Mock(), _update_repository_state=Mock(),
                                    refresh_repository=Mock(), _reset_repository_session=Mock())
            activate = source_method("GittenWindow", "_activate_repository", GitRepository=GitRepository)
            activate(state, first)
            original_id = state.repository_registry.active_repository_id
            state.repository_registry.rename(original_id, "My Alpha")
            activate(state, second)
            activate(state, GitRepository(first.root))
            activate(state, GitRepository(first.root))
            self.assertEqual(state._reset_repository_session.call_count, 3)
            self.assertEqual(len(state.repository_registry.repositories), 2)
            self.assertEqual(state.repository_registry.active_repository_id, original_id)
            self.assertEqual(state.repository_registry.get(original_id).name, "My Alpha")
            restored = RepositoryRegistry()
            restored.load(state.repository_registry.serialise(), original_id)
            self.assertEqual(restored.repositories, state.repository_registry.repositories)

    def test_new_repository_main_and_existing_branch_preserved(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "init.defaultBranch", "GIT_CONFIG_VALUE_0": "master"}):
            repo = GitRepository.init(Path(temp) / "new")
            self.assertEqual(repo.branch(), "main")
            subprocess.run([repo.git_executable, "-C", str(repo.root), "symbolic-ref", "HEAD", "refs/heads/custom"], check=True)
            self.assertEqual(GitRepository.init(repo.root).branch(), "custom")

    def test_switch_reset_clears_all_repository_bound_state(self):
        widgets = {name: Mock() for name in ("changes_tree", "history_list", "history_files", "branch_combo", "commit_message", "diff_title", "diff_view")}
        state = SimpleNamespace(repository=object(), repository_registry=RepositoryRegistry(),
                                default_commit_message="",
                                _repository_refresh_token=1, _working_refresh_token=1, _diff_token=1, _history_token=1,
                                branch_dialog=Mock(), remotes_dialog=Mock(), monitor_debounce=Mock(),
                                _configure_repository_monitor=Mock(), _update_hunk_controls=Mock(),
                                _set_repository_online_link=Mock(),
                                _update_history_buttons=Mock(), _update_change_buttons=Mock(),
                                _diff_context="history", _selected_history_oid="old", _selected_history_path="old.txt",
                                _current_changes=["old"], _diff_hunks=["old"], **widgets)
        reset = source_method("GittenWindow", "_reset_repository_session")
        reset(state)
        self.assertIsNone(state.repository)
        state._set_repository_online_link.assert_called_once_with(None)
        self.assertEqual(state._diff_context, "changes")
        self.assertEqual(state._current_changes, [])
        self.assertEqual(state._diff_hunks, [])
        self.assertIsNone(state._selected_history_oid)
        self.assertIsNone(state._selected_history_path)
        self.assertEqual((state._repository_refresh_token, state._working_refresh_token, state._diff_token, state._history_token), (2, 2, 2, 2))
        widgets["commit_message"].setText.assert_called_once_with(state.default_commit_message)
        for name in ("changes_tree", "history_list", "history_files", "branch_combo"):
            widgets[name].clear.assert_called_once()
        widgets["diff_title"].setText.assert_called_once_with("Diff")
        widgets["diff_view"].setPlainText.assert_called_once_with("Select one or more changed files.")

    def test_visit_online_uses_current_remote_and_never_a_stale_url(self):
        from gitten.remote_web import select_remote_web_url
        services, url, box = Mock(), Mock(), Mock()
        services.openUrl.return_value = True
        repo = Mock()
        state = SimpleNamespace(repository=repo, _set_repository_online_link=Mock())
        visit = source_method(
            "GittenWindow", "open_repository_online",
            select_remote_web_url=select_remote_web_url, QDesktopServices=services,
            QUrl=url, QMessageBox=box, GitError=GitError,
            subprocess=subprocess, app_dialog_title=str,
        )
        repo.remotes.return_value = [Remote("origin", "git@github.com:owner/current.git", "")]
        visit(state, "visit-online")
        url.assert_called_once_with("https://github.com/owner/current")
        services.openUrl.assert_called_once_with(url.return_value)
        state._set_repository_online_link.assert_called_with("https://github.com/owner/current")
        repo.remotes.return_value = [Remote("origin", "/tmp/local.git", "")]
        services.openUrl.reset_mock()
        visit(state)
        services.openUrl.assert_not_called()
        state._set_repository_online_link.assert_called_with(None)
        repo.remotes.side_effect = GitError("unavailable")
        visit(state)
        services.openUrl.assert_not_called()
        state._set_repository_online_link.assert_called_with(None)
        state.repository = None
        visit(state)
        services.openUrl.assert_not_called()
        state._set_repository_online_link.assert_called_with(None)

    def test_visit_online_visibility_has_no_persisted_or_raw_url(self):
        link = Mock()
        state = SimpleNamespace(repo_online_link=link)
        show = source_method("GittenWindow", "_set_repository_online_link")
        show(state, "https://github.com/owner/repo")
        link.setToolTip.assert_called_with("https://github.com/owner/repo")
        link.setVisible.assert_called_with(True)
        show(state, None)
        link.setToolTip.assert_called_with("")
        link.setVisible.assert_called_with(False)

    def test_default_commit_message_preserves_manual_edits(self):
        setter = source_method("GittenWindow", "_set_default_commit_message")
        state = SimpleNamespace(default_commit_message="", ask_commit_message_action=Mock(),
                                custom_commit_message_action=Mock(), commit_message=Mock(),
                                _save_preferences=Mock())
        state.commit_message.text.return_value = ""
        setter(state, "  Update project  ")
        self.assertEqual(state.default_commit_message, "Update project")
        state.commit_message.setText.assert_called_with("Update project")
        state.commit_message.setText.reset_mock()
        state.commit_message.text.return_value = "An in-progress message"
        setter(state, "Another default")
        state.commit_message.setText.assert_not_called()
        state.commit_message.text.return_value = "Another default"
        setter(state, "")
        state.commit_message.setText.assert_called_with("")
        state.ask_commit_message_action.setChecked.assert_called_with(True)
        self.assertEqual(state._save_preferences.call_count, 3)

    def test_stale_worker_result_and_error_ignored_after_switch(self):
        worker = Mock()
        state = SimpleNamespace(repository=object(), _workers=[], thread_pool=Mock(),
                                show_git_error=Mock(), _shutting_down=False)
        run = source_method("GittenWindow", "_run_background", GitWorker=lambda fn: worker)
        callback, error = Mock(), Mock()
        run(state, lambda: None, callback, on_error=error)
        result_slot = worker.signals.result.connect.call_args.args[0]
        error_slot = worker.signals.error.connect.call_args.args[0]
        state.repository = object()
        result_slot("old diff")
        error_slot(GitError("old error"))
        callback.assert_not_called()
        error.assert_not_called()
        self.assertEqual(state._workers, [])

    def test_shutdown_quiesces_qt_children_and_drains_workers(self):
        worker = Mock()
        state = SimpleNamespace(
            _shutting_down=False,
            monitor_debounce=Mock(), monitor_reconcile=Mock(), repository_watcher=Mock(),
            _working_refresh_token=1, _repository_refresh_token=2,
            _diff_token=3, _history_token=4,
            thread_pool=Mock(), _workers=[worker],
        )
        state.thread_pool.waitForDone.return_value = True
        prepare = source_method("GittenWindow", "_prepare_shutdown")
        self.assertTrue(prepare(state))
        self.assertTrue(state._shutting_down)
        state.monitor_debounce.stop.assert_called_once_with()
        state.monitor_reconcile.stop.assert_called_once_with()
        state.repository_watcher.blockSignals.assert_called_once_with(True)
        state.thread_pool.waitForDone.assert_called_once_with(5000)
        self.assertEqual(
            (state._working_refresh_token, state._repository_refresh_token,
             state._diff_token, state._history_token),
            (2, 3, 4, 5),
        )
        worker.signals.result.disconnect.assert_called_once_with()
        worker.signals.error.disconnect.assert_called_once_with()
        self.assertEqual(state._workers, [])

    def test_shutdown_blocks_new_background_workers(self):
        state = SimpleNamespace(
            _shutting_down=True, repository=object(), _workers=[], thread_pool=Mock(),
        )
        run = source_method("GittenWindow", "_run_background", GitWorker=Mock())
        run(state, Mock(), Mock())
        state.thread_pool.start.assert_not_called()
        self.assertEqual(state._workers, [])

    def test_shutdown_refuses_unsafe_teardown_while_worker_is_running(self):
        worker = Mock()
        state = SimpleNamespace(
            _shutting_down=False,
            monitor_debounce=Mock(), monitor_reconcile=Mock(), repository_watcher=Mock(),
            _working_refresh_token=0, _repository_refresh_token=0,
            _diff_token=0, _history_token=0,
            thread_pool=Mock(), _workers=[worker],
        )
        state.thread_pool.waitForDone.return_value = False
        prepare = source_method("GittenWindow", "_prepare_shutdown")
        self.assertFalse(prepare(state))
        self.assertFalse(state._shutting_down)
        self.assertEqual(
            [call.args for call in state.repository_watcher.blockSignals.call_args_list],
            [(True,), (False,)],
        )
        state.monitor_reconcile.start.assert_called_once_with()
        self.assertEqual(state._workers, [worker])

    def test_repository_navigation_follows_alphabetical_order_without_wrap(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = RepositoryRegistry()
            zeta, alpha, beta = (registry.add_folder(Path(temp) / name) for name in ("Zeta", "Alpha", "Beta"))
            profiles = ProfileRegistry()
            navigate = source_method("GittenWindow", "_navigate_repository")
            state = SimpleNamespace(repository_registry=registry, profile_registry=profiles,
                                    _git_busy=Mock(return_value=False),
                                    _open_registered_repository=Mock(side_effect=registry.set_active))
            profile_repositories = source_method("GittenWindow", "_profile_repositories")
            state._profile_repositories = lambda: profile_repositories(state)
            navigate(state, 1)
            self.assertEqual(registry.active_repository_id, alpha.repository_id)
            navigate(state, -1)
            self.assertEqual(state._open_registered_repository.call_count, 1)
            navigate(state, 1)
            self.assertEqual(registry.active_repository_id, beta.repository_id)
            navigate(state, 1)
            self.assertEqual(registry.active_repository_id, zeta.repository_id)
            navigate(state, 1)
            self.assertEqual(state._open_registered_repository.call_count, 3)
            navigate(state, -1)
            self.assertEqual(registry.active_repository_id, beta.repository_id)
            state._git_busy.return_value = True
            navigate(state, -1)
            self.assertEqual(registry.active_repository_id, beta.repository_id)
            registry.set_active("")
            state._git_busy.return_value = False
            navigate(state, -1)
            self.assertEqual(registry.active_repository_id, zeta.repository_id)
            profile = profiles.add("Scoped")
            profiles.set_membership(profile.profile_id, zeta.repository_id, True)
            profiles.set_membership(profile.profile_id, alpha.repository_id, True)
            profiles.set_active(profile.profile_id)
            registry.set_active("")
            navigate(state, 1)
            self.assertEqual(registry.active_repository_id, alpha.repository_id)
            navigate(state, 1)
            self.assertEqual(registry.active_repository_id, zeta.repository_id)
            navigate(state, -1)
            self.assertEqual(registry.active_repository_id, alpha.repository_id)

    def test_shortcut_filter_requires_a_key_event_and_always_returns_bool(self):
        class GenericEvent:
            def type(self):
                return "override"

        class KeyEvent(GenericEvent):
            def __init__(self, key, modifiers=1, kind="override"):
                self._key, self._modifiers, self._kind = key, modifiers, kind
                self.ignored = False

            def type(self):
                return self._kind

            def modifiers(self):
                return self._modifiers

            def key(self):
                return self._key

            def ignore(self):
                self.ignored = True

        qt = SimpleNamespace(
            KeyboardModifier=SimpleNamespace(ControlModifier=1, ShiftModifier=2),
            Key=SimpleNamespace(Key_Up="up", Key_Down="down", Key_Left="left", Key_Right="right",
                                Key_Tab="tab", Key_Backtab="backtab"),
        )
        filter_event = source_method(
            "RepositoryShortcutFilter", "eventFilter",
            QEvent=SimpleNamespace(Type=SimpleNamespace(ShortcutOverride="override")),
            QKeyEvent=KeyEvent, Qt=qt,
        )
        prev = Mock()
        next_action = Mock()
        prev.isEnabled.return_value = True
        next_action.isEnabled.return_value = True
        state = SimpleNamespace(_previous=prev, _next=next_action,
                                _previous_profile=Mock(), _next_profile=Mock())

        self.assertIs(filter_event(state, object(), GenericEvent()), False)
        for event in (KeyEvent("up", kind="press"), KeyEvent("down", modifiers=2),
                      KeyEvent("a"), KeyEvent("up", modifiers=3)):
            self.assertIs(filter_event(state, object(), event), False)
            self.assertFalse(event.ignored)
        prev.isEnabled.assert_not_called()
        next_action.isEnabled.assert_not_called()

        for key in ("up", "down", "left", "right"):
            event = KeyEvent(key)
            self.assertIs(filter_event(state, object(), event), True)
            self.assertTrue(event.ignored)
        prev.trigger.assert_not_called()
        next_action.trigger.assert_not_called()

        prev.isEnabled.return_value = False
        event = KeyEvent("up")
        self.assertIs(filter_event(state, object(), event), False)
        self.assertFalse(event.ignored)
        next_action.isEnabled.side_effect = RuntimeError("wrapped object deleted")
        self.assertIs(filter_event(state, object(), KeyEvent("down")), False)

    def test_repository_shortcut_filter_is_not_application_wide(self):
        window = next(node for node in APP_TREE.body
                      if isinstance(node, ast.ClassDef) and node.name == "GittenWindow")
        self.assertFalse(any(isinstance(node, ast.FunctionDef) and node.name == "eventFilter"
                             for node in window.body))
        for node in ast.walk(APP_TREE):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "installEventFilter"):
                self.assertNotIn("QApplication", ast.unparse(node.func.value))
                self.assertIn("_repository_shortcut_filter", ast.unparse(node.args[0]))

    def test_upstream_menu_retains_independent_action_guards(self):
        update = source_method("BranchDialog", "_update_buttons")
        widgets = {name: Mock() for name in ("switch_button", "rename_button", "delete_button", "upstream_button",
                                               "set_upstream_action", "unset_upstream_action")}
        state = SimpleNamespace(selected=Mock(), **widgets)
        cases = [
            (None, False, False),
            (("local", SimpleNamespace(current=True, upstream=None)), True, False),
            (("local", SimpleNamespace(current=False, upstream="origin/main")), True, True),
            (("remote", SimpleNamespace()), True, False),
        ]
        for selected, can_set, can_remove in cases:
            state.selected.return_value = selected
            update(state)
            state.upstream_button.setEnabled.assert_called_with(can_set or can_remove)
            state.set_upstream_action.setEnabled.assert_called_with(can_set)
            state.unset_upstream_action.setEnabled.assert_called_with(can_remove)

    def test_runtime_git_version_uses_shared_probe_and_refreshes_existing_dialog(self):
        state = SimpleNamespace(_git_version_text=Mock(return_value="git version 2.50.0"))
        git_rows = source_method("GittenWindow", "_runtime_git_rows", shutil=shutil)
        rows = dict(git_rows(state))
        self.assertEqual(rows["Git Version"], state._git_version_text.return_value)
        state._runtime_git_rows = lambda: git_rows(state)
        diagram = SimpleNamespace(git_labels={"Git Version": Mock(), "Git executable": Mock()},
                                  show=Mock(), raise_=Mock(), activateWindow=Mock())
        state.runtime_dialog = diagram
        state._git_version_text.return_value = "git version 2.51.0"
        show = source_method("GittenWindow", "show_runtime")
        show(state)
        diagram.git_labels["Git Version"].setText.assert_called_once_with("git version 2.51.0")

    def test_pull_without_upstream_routes_to_branches(self):
        prompt = Mock()
        open_branches = object()
        prompt.addButton.side_effect = [open_branches, None]
        prompt.clickedButton.return_value = open_branches
        message_box = Mock(return_value=prompt)
        message_box.Icon.Information = object()
        message_box.ButtonRole.AcceptRole = object()
        message_box.StandardButton.Cancel = object()
        repo = Mock()
        repo.branch.return_value = "main"
        repo.branches.return_value = ["main"]
        repo.branch_upstream.return_value = None
        state = SimpleNamespace(repository=repo, show_git_error=Mock(),
                                show_branches=Mock(), run_network_git=Mock())
        pull = source_method("GittenWindow", "pull_repository", GitError=GitError,
                             QMessageBox=message_box, app_dialog_title=str)
        pull(state)
        state.show_branches.assert_called_once_with()
        state.run_network_git.assert_not_called()
        prompt.setText.assert_called_once_with(
            'The current branch “main” does not have an upstream branch.'
        )

        repo.branch_upstream.return_value = "origin/main"
        state.show_branches.reset_mock()
        pull(state)
        state.show_branches.assert_not_called()
        state.run_network_git.assert_called_once_with("Pull", ["pull", "--ff-only"])

    def test_documentation_open_and_failure_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            readme = Path(tmp) / "README.md"
            readme.write_text("# gitten", encoding="utf-8")
            state = SimpleNamespace(runtime_paths=SimpleNamespace(documentation_path=readme))
            services = Mock()
            services.openUrl.return_value = True
            url = Mock()
            box = Mock()
            open_docs = source_method("GittenWindow", "open_documentation",
                                      QDesktopServices=services, QUrl=url,
                                      QMessageBox=box, app_dialog_title=str)
            open_docs(state)
            url.fromLocalFile.assert_called_once_with(str(readme))
            services.openUrl.assert_called_once_with(url.fromLocalFile.return_value)
            box.warning.assert_not_called()

            services.openUrl.reset_mock()
            services.openUrl.return_value = False
            open_docs(state)
            services.openUrl.assert_called_once()
            box.warning.assert_called_once()
            self.assertIn("could not be opened", box.warning.call_args.args[2])

            readme.unlink()
            services.openUrl.reset_mock()
            box.warning.reset_mock()
            open_docs(state)
            services.openUrl.assert_not_called()
            box.warning.assert_called_once()
            self.assertIn("could not be found", box.warning.call_args.args[2])

    def test_nuxpad_shortcut_token_matching(self):
        import re
        names = {"_SHORTCUT_TOKEN_RE", "_SHORTCUT_TOKEN_ALIASES", "shortcut_tokens", "shortcut_query_matches"}
        nodes = [node for node in APP_TREE.body if (isinstance(node, ast.FunctionDef) and node.name in names)
                 or (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets))]
        ns = {"re": re}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<shortcut filter>", "exec"), ns)
        tokens, matches = ns["shortcut_tokens"], ns["shortcut_query_matches"]
        self.assertTrue(matches("up control", tokens("Ctrl+Up")))
        self.assertTrue(matches("ctl down", tokens("Ctrl+Down")))
        self.assertTrue(matches("r shift ctrl", tokens("Ctrl+Shift+R")))
        self.assertFalse(matches("down alt", tokens("Ctrl+Down")))

    def test_requested_file_menu_order(self):
        cls = next(node for node in APP_TREE.body if isinstance(node, ast.ClassDef) and node.name == "GittenWindow")
        method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_build_menus")
        calls = []
        for node in method.body:
            call = node.value if isinstance(node, (ast.Assign, ast.Expr)) else None
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            if not isinstance(call.func.value, ast.Name) or call.func.value.id != "file_menu":
                continue
            calls.append(ast.unparse(call.args[0]) if call.args else "separator")
        self.assertEqual(calls, ["self.init_action", "separator", "self.open_action", "self.clone_action",
                                 "self.close_repository_action", "separator", "'Recent Repositories'", "self.manage_repositories_action",
                                 "separator", "self.open_folder_action", "self.refresh_action", "separator", "self.exit_action"])


if __name__ == "__main__":
    unittest.main()
