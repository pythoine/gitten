"""Real Qt workflow tests. Run with QT_QPA_PLATFORM=offscreen if no desktop."""
from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

HAS_QT = importlib.util.find_spec("PyQt6") is not None

@unittest.skipUnless(HAS_QT and shutil.which("git"), "PyQt6 and Git required for native workflow")
class RepositoryWorkflowQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName("gitten")
        from gitten import APP_VERSION
        cls.app.setApplicationDisplayName(f"gitten {APP_VERSION}")

    def setUp(self):
        from gitten.app import GittenWindow
        from gitten.git_backend import GitRepository
        from gitten.runtime_paths import RuntimePaths
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.a = GitRepository.init(self.root / "Alpha")
        self.b = GitRepository.init(self.root / "Beta")
        self.runtime = replace(RuntimePaths.detect(Path(__file__).resolve().parents[2] / "main.py"),
                               config_root=self.root / "settings")
        self.patch = patch.object(RuntimePaths, "detect", return_value=self.runtime)
        self.patch.start()
        self.window = GittenWindow()

    def drain(self):
        self.assertTrue(self.window.thread_pool.waitForDone(10000))
        self.app.processEvents()

    def tearDown(self):
        self.window.monitor_reconcile.stop()
        self.window.monitor_debounce.stop()
        self.drain()
        self.window.close()
        self.app.processEvents()
        self.patch.stop()
        self.temp.cleanup()

    def test_register_button_saves_without_opening(self):
        from gitten.app import RepositoriesDialog
        dialog = RepositoriesDialog(self.window.repository_registry, self.window)
        dialog.registry_changed.connect(self.window._persist_repository_registry)
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(self.a.root)), \
             patch("gitten.app.QInputDialog.getText", return_value=("My Alpha", True)):
            dialog.add_button.click()
        self.assertIsNone(self.window.repository)
        self.assertEqual(dialog.repository_list.count(), 1)
        self.assertIn("My Alpha", self.runtime.config_path.read_text())
        dialog.search_edit.setText("missing")
        self.assertEqual(dialog.repository_list.count(), 0)
        dialog.search_edit.setText("alpha")
        self.assertEqual(dialog.repository_list.count(), 1)
        dialog.repository_list.setCurrentRow(0)
        dialog._accept_selected()
        self.window._open_registered_repository(dialog.selected_repository_id)
        self.drain()
        self.assertEqual(self.window.repository.root, self.a.root)
        self.assertTrue(self.window.repository_registry.active_repository_id)
        self.window.close_repository()
        self.assertEqual(len(self.window.repository_registry.repositories), 1)

    def test_open_auto_register_and_switch_from_history(self):
        from gitten import APP_VERSION
        self.window.open_repository(self.a.root)
        self.drain()
        self.window._diff_context = "history"
        self.window._selected_history_oid = "old"
        self.window.diff_view.setPlainText("OLD REPOSITORY PATCH")
        self.window.diff_title.setText("OLD REPOSITORY TITLE")
        self.window.commit_message.setText("OLD COMMIT")
        self.window.open_repository(self.b.root)
        self.assertNotIn("OLD", self.window.diff_view.toPlainText())
        self.assertEqual(self.window.diff_title.text(), "Diff")
        self.assertEqual(self.window.commit_message.text(), "")
        self.assertEqual(self.window.windowTitle(), f"{self.b.name} — gitten {APP_VERSION}")
        self.drain()
        self.assertEqual(self.window.diff_view.toPlainText(), "Working tree clean.")
        self.assertEqual(len(self.window.repository_registry.repositories), 2)
        self.window.open_repository(self.b.root)
        self.drain()
        self.assertEqual(len(self.window.repository_registry.repositories), 2)

    def test_menu_and_toolbar_layout(self):
        from PyQt6.QtWidgets import QToolBar
        self.window.resize(1000, 700)
        self.window.show()
        self.app.processEvents()
        file_menu = self.window.menuBar().actions()[0].menu()
        self.assertEqual([a.text() if not a.isSeparator() else "|" for a in file_menu.actions()],
                         ["Initialise Repository…", "|", "Open Repository…", "Clone Repository…",
                          "Close Repository", "|", "Recent Repositories", "Manage Repositories…", "|",
                          "Open Repository Folder", "Refresh", "|", "Exit"])
        toolbar = self.window.findChild(QToolBar)
        push = toolbar.widgetForAction(self.window.push_action)
        self.assertLess(toolbar.width() - push.geometry().right(), 35)
        fetch = toolbar.widgetForAction(self.window.fetch_action)
        self.assertGreater(fetch.geometry().left(), toolbar.width() // 2)

    def test_commit_message_default_menu_and_persistence(self):
        self.window.open_repository(self.a.root)
        self.drain()
        menu = self.window.commit_message_menu
        self.assertEqual([a.text() for a in menu.actions()], ["Ask every time", "Custom…"])
        with patch("gitten.app.QInputDialog.getText", return_value=("Update project", True)):
            self.window.custom_commit_message_action.trigger()
        self.assertEqual(self.window.commit_message.text(), "Update project")
        self.assertTrue(self.window.custom_commit_message_action.isChecked())
        self.window.commit_message.setText("Work in progress")
        with patch("gitten.app.QInputDialog.getText", return_value=("Other default", True)):
            self.window.custom_commit_message_action.trigger()
        self.assertEqual(self.window.commit_message.text(), "Work in progress")
        with patch("gitten.app.QInputDialog.getText", return_value=("", False)):
            self.window.custom_commit_message_action.trigger()
        self.assertEqual(self.window.default_commit_message, "Other default")
        self.window._load_preferences()
        self.assertEqual(self.window.default_commit_message, "Other default")
        self.window.ask_commit_message_action.trigger()
        self.assertEqual(self.window.default_commit_message, "")
        self.assertEqual(self.window.commit_message.text(), "Work in progress")
        self.assertTrue(self.window.ask_commit_message_action.isChecked())

    def test_visit_online_link_tracks_active_repository_and_remote_changes(self):
        self.a.add_remote("origin", "git@github.com:owner/Alpha.git")
        self.b.add_remote("origin", "https://github.com/owner/Beta.git")
        self.window.open_repository(self.a.root)
        self.drain()
        link = self.window.repo_online_link
        self.assertFalse(link.isHidden())
        self.assertEqual(link.toolTip(), "https://github.com/owner/Alpha")
        with patch("gitten.app.QDesktopServices") as services:
            services.openUrl.return_value = True
            link.linkActivated.emit("visit-online")
            self.assertEqual(services.openUrl.call_args.args[0].toString(),
                             "https://github.com/owner/Alpha")
            self.window.open_repository(self.b.root)
            self.drain()
            self.assertEqual(link.toolTip(), "https://github.com/owner/Beta")
            # Changed outside the UI: click re-resolves instead of using stale tooltip.
            self.b.set_remote_url("origin", "git@github.com:owner/Beta-renamed.git")
            link.linkActivated.emit("visit-online")
            self.assertEqual(services.openUrl.call_args.args[0].toString(),
                             "https://github.com/owner/Beta-renamed")
            self.assertEqual(link.toolTip(), "https://github.com/owner/Beta-renamed")
            self.b.remove_remote("origin")
            self.window._update_repository_state()
            self.assertTrue(link.isHidden())
            services.openUrl.reset_mock()
            link.linkActivated.emit("visit-online")
            services.openUrl.assert_not_called()
        self.window.close_repository()
        self.assertTrue(link.isHidden())
        self.assertEqual(link.toolTip(), "")

    def test_registry_navigation_and_manage_shortcut_without_submenu(self):
        from PyQt6.QtGui import QKeySequence
        self.window.open_repository(self.a.root)
        self.drain()
        self.window.open_repository(self.b.root)
        self.drain()
        self.assertFalse(hasattr(self.window, "repositories_menu"))
        self.assertFalse(hasattr(self.window, "repository_action_group"))
        self.window.previous_repository_action.trigger()
        self.drain()
        self.assertEqual(self.window.repository.root, self.a.root)
        self.window.next_repository_action.trigger()
        self.drain()
        self.assertEqual(self.window.repository.root, self.b.root)
        self.assertEqual(self.window.manage_repositories_action.shortcut(), QKeySequence("F9"))

    def test_remote_and_repository_dialogs_use_single_button_rows(self):
        from PyQt6.QtWidgets import QDialogButtonBox
        from gitten.app import RemoteEditDialog, RepositoriesDialog
        add_remote = RemoteEditDialog(self.window)
        self.assertEqual(add_remote.name_edit.text(), "")
        self.assertEqual(add_remote.url_edit.text(), "https://github.com/")
        add_remote.reject()

        manager = RepositoriesDialog(self.window.repository_registry, self.window)
        manager_row = manager.layout().itemAt(manager.layout().count() - 1).layout()
        self.assertIsInstance(manager_row.itemAt(manager_row.count() - 1).widget(), QDialogButtonBox)
        self.assertEqual(manager.manage_button.text(), "Manage Repository")
        self.assertEqual([action.text() if not action.isSeparator() else "|" for action in manager.manage_menu.actions()],
                         ["Rename Label…", "Relink Folder…", "|", "Relocate Folder…", "|", "Remove from gitten"])
        manager.reject()

        self.window.open_repository(self.a.root)
        self.drain()
        self.window.show_remotes()
        remotes = self.window.remotes_dialog
        self.assertEqual(remotes.layout().count(), 2)
        remote_row = remotes.layout().itemAt(1).layout()
        self.assertIsInstance(remote_row.itemAt(remote_row.count() - 1).widget(), QDialogButtonBox)
        remotes.close()

    def test_register_plain_folder_initialise_yes_and_no(self):
        from PyQt6.QtWidgets import QMessageBox
        from gitten.app import RepositoriesDialog
        from gitten.git_backend import GitRepository
        plain = self.root / "Plain"
        plain.mkdir()
        dialog = RepositoriesDialog(self.window.repository_registry, self.window)
        dialog.registry_changed.connect(self.window._persist_repository_registry)
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(plain)), \
             patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            dialog.add_button.click()
        self.assertFalse((plain / ".git").exists())
        self.assertEqual(len(self.window.repository_registry.repositories), 0)
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(plain)), \
             patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
             patch("gitten.app.QInputDialog.getText", return_value=("Plain", True)):
            dialog.add_button.click()
        self.assertIsNone(self.window.repository)
        self.assertEqual(GitRepository(plain).branch(), "main")
        self.assertEqual(len(self.window.repository_registry.repositories), 1)
        self.assertIn("Plain", self.runtime.config_path.read_text())
        dialog.reject()

    def test_ctrl_arrow_switches_repositories_from_diff_widget(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.window.open_repository(self.a.root)
        self.drain()
        self.window.open_repository(self.b.root)
        self.drain()
        self.window.show()
        self.window.activateWindow()
        self.window.diff_view.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.window.diff_view, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(self.window.repository.root, self.a.root)
        QTest.keyClick(self.window.diff_view, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(self.window.repository.root, self.b.root)
        QTest.keyClick(self.window.diff_view, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(self.window.repository.root, self.b.root)

    def test_shortcut_override_with_generic_qevent_is_safe(self):
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QKeyEvent
        self.window.open_repository(self.a.root)
        self.drain()
        handler = self.window._repository_shortcut_filter
        generic = QEvent(QEvent.Type.ShortcutOverride)
        # Direct invocation deliberately tests a non-QKeyEvent wrapper without
        # sending a malformed native event through Qt's own event dispatcher.
        self.assertIs(handler.eventFilter(self.window.diff_view, generic), False)
        event = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Down,
                          Qt.KeyboardModifier.ControlModifier)
        event.accept()
        self.assertIs(handler.eventFilter(self.window.diff_view, event), True)
        self.assertFalse(event.isAccepted())
        self.window.next_repository_action.setEnabled(False)
        event.accept()
        self.assertIs(handler.eventFilter(self.window.diff_view, event), False)
        self.assertTrue(event.isAccepted())

    def test_repository_shortcuts_are_local_to_workspace(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.window.open_repository(self.a.root)
        self.drain()
        self.window.open_repository(self.b.root)
        self.drain()
        self.window.show()
        self.window.activateWindow()
        for control in (self.window.commit_message, self.window.changes_tree,
                        self.window.history_list, self.window.history_files):
            control.setFocus()
            self.app.processEvents()
            QTest.keyClick(control, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
            self.drain()
            self.assertEqual(self.window.repository.root, self.a.root)
            QTest.keyClick(control, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
            self.drain()
            self.assertEqual(self.window.repository.root, self.b.root)
        self.window.show_shortcuts()
        dialog = self.window.shortcuts_dialog
        from PyQt6.QtWidgets import QLineEdit
        search = dialog.findChild(QLineEdit)
        search.setFocus()
        self.app.processEvents()
        QTest.keyClick(search, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(self.window.repository.root, self.b.root)
        dialog.close()

    def test_help_order_and_live_shortcuts(self):
        from PyQt6.QtGui import QKeySequence
        from PyQt6.QtWidgets import QDialogButtonBox
        help_menu = next(action.menu() for action in self.window.menuBar().actions()
                         if action.text().replace("&", "") == "Help")
        self.assertEqual([a.text() if not a.isSeparator() else "|" for a in help_menu.actions()],
                         ["Documentation", "|", "Git Terminology…", "Keyboard Shortcuts", "|",
                          "GitHub Repository", "Raise an Issue", "|", "Runtime…", "About gitten"])
        self.assertEqual(self.window.documentation_action.shortcut(), QKeySequence("F1"))
        self.assertEqual(self.window.terminology_action.shortcut(), QKeySequence("Shift+F1"))
        self.assertEqual(self.window.clone_action.shortcut(), QKeySequence("Ctrl+Shift+D"))
        self.assertEqual(self.window.open_folder_action.shortcut(), QKeySequence("Ctrl+Shift+O"))
        self.assertEqual(self.window.manage_repositories_action.shortcut(), QKeySequence("F9"))
        self.assertEqual(self.window.remotes_action.shortcut(), QKeySequence("Ctrl+R"))
        self.assertEqual(self.window.commit_action.shortcuts(),
                         [QKeySequence("Ctrl+Enter"), QKeySequence("Ctrl+Return")])
        self.assertEqual(self.window.fetch_action.shortcut(), QKeySequence("Ctrl+F"))
        self.assertEqual(self.window.push_action.shortcut(), QKeySequence("Ctrl+P"))
        self.assertEqual(self.window.pull_action.shortcut(), QKeySequence("Ctrl+Shift+P"))
        self.assertEqual(self.window.stage_action.shortcut(), QKeySequence("Ctrl+S"))
        self.assertEqual(self.window.stage_all_action.shortcut(), QKeySequence("Ctrl+Shift+S"))
        self.window.show_shortcuts()
        dialog = self.window.shortcuts_dialog
        rows = {dialog.table.item(i, 0).text(): dialog.table.item(i, 1).text()
                for i in range(dialog.table.rowCount())}
        self.assertEqual(rows["Clone Repository"], QKeySequence("Ctrl+Shift+D").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Open Repository Folder"], QKeySequence("Ctrl+Shift+O").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Manage Repositories"], QKeySequence("F9").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Remotes"], QKeySequence("Ctrl+R").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Commit Staged"], " / ".join(
            sequence.toString(QKeySequence.SequenceFormat.NativeText)
            for sequence in self.window.commit_action.shortcuts()))
        for command, shortcut in (("Fetch", "Ctrl+F"), ("Push", "Ctrl+P"),
                                  ("Pull", "Ctrl+Shift+P"), ("Stage", "Ctrl+S"),
                                  ("Stage All", "Ctrl+Shift+S")):
            self.assertEqual(rows[command], QKeySequence(shortcut).toString(
                QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Documentation"], QKeySequence("F1").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertEqual(rows["Git Terminology"], QKeySequence("Shift+F1").toString(
            QKeySequence.SequenceFormat.NativeText))
        self.assertNotIn("Git Version", rows)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()

    def test_help_documentation_and_github_actions(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        with patch("gitten.app.QDesktopServices") as services:
            services.openUrl.return_value = True
            QTest.keyClick(self.window, Qt.Key.Key_F1)
            self.app.processEvents()
            readme = services.openUrl.call_args.args[0]
            self.assertTrue(readme.isLocalFile())
            self.assertEqual(Path(readme.toLocalFile()), self.runtime.documentation_path)
            self.window.github_action.trigger()
            self.window.issue_action.trigger()
            self.assertEqual([call.args[0].toString() for call in services.openUrl.call_args_list[1:]],
                             ["https://github.com/pythoine/gitten",
                              "https://github.com/pythoine/gitten/issues/new"])
        QTest.keyClick(self.window, Qt.Key.Key_F1, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertIsNotNone(self.window.terminology_dialog)
        self.window.terminology_dialog.close()

    def test_nuxpad_shortcut_dialog_filters_live_commands(self):
        from PyQt6.QtWidgets import QLineEdit, QComboBox, QDialogButtonBox
        self.window.show_shortcuts()
        dialog = self.window.shortcuts_dialog
        self.assertFalse(dialog.isModal())
        self.assertEqual(dialog.objectName(), "keyboardShortcutsDialog")
        self.assertEqual(dialog.table.columnCount(), 2)
        self.assertTrue(dialog.table.alternatingRowColors())
        self.assertEqual(dialog.table.horizontalHeaderItem(0).text(), "Command")
        self.assertEqual(dialog.table.horizontalHeaderItem(1).text(), "Shortcut")
        search = dialog.findChild(QLineEdit)
        category = dialog.findChild(QComboBox, "keyboardShortcutsMenu")
        self.assertEqual([category.itemText(i) for i in range(category.count())],
                         ["All", "File", "Repository", "Changes", "View", "Help"])
        search.setText("down control")
        visible = [dialog.table.item(i, 0).text() for i in range(dialog.table.rowCount()) if not dialog.table.isRowHidden(i)]
        self.assertEqual(visible, ["Next Repository"])
        category.setCurrentText("Repository")
        self.assertTrue(dialog.table.isHidden())
        category.setCurrentText("All")
        self.window.show_shortcuts()
        self.assertIs(self.window.shortcuts_dialog, dialog)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        self.app.processEvents()
        self.assertIsNone(self.window.shortcuts_dialog)

    def test_branches_single_row_upstream_menu(self):
        from PyQt6.QtWidgets import QDialogButtonBox, QPushButton
        self.window.open_repository(self.a.root)
        self.drain()
        self.window.show_branches()
        dialog = self.window.branch_dialog
        self.assertEqual(dialog.layout().count(), 3)
        row = dialog.layout().itemAt(2).layout()
        self.assertIsInstance(row.itemAt(row.count()-1).widget(), QDialogButtonBox)
        self.assertNotIn("Refresh", [button.text() for button in dialog.findChildren(QPushButton)])
        self.assertEqual(dialog.upstream_button.text(), "Upstream…")
        self.assertEqual([action.text() for action in dialog.upstream_button.menu().actions()],
                         ["Set Upstream…", "Remove Upstream"])
        dialog.close()

    def test_runtime_git_version_is_explicit(self):
        from PyQt6.QtWidgets import QFormLayout
        self.window.show_runtime()
        dialog = self.window.runtime_dialog
        self.assertEqual(dialog.git_labels["Git Version"].text(), self.window._git_version_text())
        form = dialog.layout().itemAt(1).layout()
        labels = [form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget()
                  for row in range(form.rowCount())]
        values = [form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget()
                  for row in range(form.rowCount())]
        self.assertIn("Configuration:", [label.text() for label in labels])
        self.assertTrue(all(label.font().bold() for label in labels))
        self.assertTrue(all(not value.font().bold() for value in values))
        with patch.object(self.window, "_git_version_text", return_value="git version test"):
            self.window.show_runtime()
            self.assertEqual(dialog.git_labels["Git Version"].text(), "git version test")
        dialog.close()
    def test_profile_manager_scopes_search_register_add_and_remove(self):
        from gitten.app import RepositoriesDialog
        from PyQt6.QtWidgets import QMessageBox
        from gitten.git_backend import GitRepository
        w = self.window
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        b = w.repository_registry.active_repository_id
        p = w.profile_registry.add("Pythoine").profile_id
        q = w.profile_registry.add("LinSpectacles").profile_id
        w.profile_registry.set_membership(p, a, True)
        w.profile_registry.set_membership(q, b, True)
        w._select_profile(p)
        self.assertIsNone(w.repository)
        # Exercise the production manager entry point, including its signal wiring.
        def exercise(dialog):
            self.assertEqual(dialog.repository_list.count(), 1)
            self.assertEqual(dialog._selected_id(), a)
            self.assertEqual(dialog.remove_action.text(), "Remove from Profile")
            dialog.search_edit.setText("Beta")
            self.assertEqual(dialog.repository_list.count(), 0)
            dialog.search_edit.clear()
            with patch("gitten.app.QInputDialog.getItem",
                       return_value=(f"Beta — {self.b.root}", True)):
                dialog.add_to_profile_action.trigger()
            self.assertEqual(dialog.repository_list.count(), 2)
            self.assertEqual(dialog._selected_id(), b)
            self.assertTrue(w.profile_registry.contains(b, p))
            self.assertTrue(w.profile_registry.contains(b, q))
            # A registered-but-unopened repository must become a profile member.
            c = GitRepository.init(self.root / "Gamma")
            with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(c.root)), \
                 patch("gitten.app.QInputDialog.getText", return_value=("Gamma", True)):
                dialog.add_button.click()
            c_record = w.repository_registry.find_folder(c.root)
            self.assertTrue(w.profile_registry.contains(c_record.repository_id, p))
            self.assertIsNone(w.repository)
            self.assertEqual(dialog.repository_list.count(), 3)
            dialog._populate(b)
            with patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
                dialog.remove_action.trigger()
            self.assertEqual(dialog.repository_list.count(), 2)
            self.assertFalse(w.profile_registry.contains(b, p))
            self.assertTrue(w.profile_registry.contains(b, q))
            self.assertIsNotNone(w.repository_registry.get(b))
            self.assertTrue((self.b.root / ".git").is_dir())
            return RepositoriesDialog.DialogCode.Rejected
        with patch.object(RepositoriesDialog, "exec", new=exercise):
            w.show_repositories()
        w._select_profile("")
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        self.assertEqual(dialog.repository_list.count(), 3)
        self.assertEqual(dialog.remove_action.text(), "Remove from gitten")
        self.assertFalse(hasattr(dialog, "add_registered_button"))
        dialog.reject()

    def test_profile_switch_restores_sessions_and_filters_both_recents(self):
        from PyQt6.QtCore import Qt
        w = self.window
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        b = w.repository_registry.active_repository_id
        p = w.profile_registry.add("Pythoine").profile_id
        q = w.profile_registry.add("LinSpectacles").profile_id
        w.profile_registry.set_membership(p, a, True)
        w.profile_registry.set_membership(q, b, True)
        w._rebuild_profile_menu()
        def select(profile_id):
            action = next(action for action in w.profile_action_group.actions()
                          if action.data() == profile_id)
            action.trigger()
            self.drain()
            self.assertEqual(w.profile_registry.active_profile_id, profile_id)
            self.assertTrue(action.isChecked())
        select(p)
        self.assertIsNone(w.repository)
        self.assertEqual(w.central_stack.currentWidget(), w.start_page)
        self.assertEqual(w.start_repositories.count(), 1)
        self.assertEqual(w.start_repositories.item(0).data(Qt.ItemDataRole.UserRole), a)
        self.assertEqual(w.start_recent.count(), 1)
        self.assertEqual(w.start_recent.item(0).data(Qt.ItemDataRole.UserRole), str(self.a.root))
        self.assertEqual(w.recent_menu.actions()[0].text(), str(self.a.root))
        self.assertNotIn(str(self.b.root), [x.text() for x in w.recent_menu.actions()])
        self.assertFalse(w._open_registered_repository(b))
        w._open_recent_repository(str(self.b.root))
        self.assertIsNone(w.repository)
        w.next_repository_action.trigger(); self.drain()
        self.assertEqual(w.repository.root, self.a.root)
        w.diff_view.setPlainText("OLD ALPHA DIFF")
        select(q)
        self.assertIsNone(w.repository)
        self.assertNotIn("OLD ALPHA", w.diff_view.toPlainText())
        self.assertEqual(w.history_list.count(), 0)
        w.start_recent.itemDoubleClicked.emit(w.start_recent.item(0)); self.drain()
        self.assertEqual(w.repository.root, self.b.root)
        select(p)
        self.assertEqual(w.repository.root, self.a.root)
        select("")
        self.assertEqual(w.repository.root, self.b.root)
        self.assertEqual(w.start_repositories.count(), 2)
        self.assertEqual(w.start_recent.count(), 2)
        select(q)
        w.close_repository()
        select(p)
        self.assertEqual(w.repository.root, self.a.root)
        select(q)
        self.assertIsNone(w.repository)
        self.assertEqual(w.profile_registry.remembered_repository(q), "")
        self.assertEqual(w.profile_registry.remembered_repository(p), a)

    def test_profile_open_init_and_clone_auto_register(self):
        from gitten.app import CloneRepositoryDialog
        from gitten.git_backend import GitRepository
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        p = w.profile_registry.add("Profile").profile_id
        w._select_profile(p)
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        self.assertTrue(w.profile_registry.contains(a, p))
        folder = self.root / "Initialised"
        folder.mkdir()
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(folder)), \
             patch.object(w, "_offer_initialised_repository_remote"):
            w.initialize_repository()
        self.drain()
        self.assertEqual(GitRepository(folder).branch(), "main")
        self.assertTrue(w.profile_registry.contains(w.repository_registry.active_repository_id, p))
        clone = self.root / "Cloned"
        with patch.object(CloneRepositoryDialog, "exec", return_value=CloneRepositoryDialog.DialogCode.Accepted), \
             patch.object(CloneRepositoryDialog, "values", return_value=(str(self.b.root), clone)), \
             patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            w.clone_repository()
            self.assertFalse(w.profile_menu.isEnabled())
            self.assertTrue(w.git_process.waitForFinished(10000))
            self.drain()
        self.assertEqual(w.repository.root, clone)
        self.assertTrue(w.profile_registry.contains(w.repository_registry.active_repository_id, p))
        self.assertEqual(len(w.repository_registry.repositories), 3)
        self.assertTrue(w.profile_menu.isEnabled())

    def test_profile_membership_removal_and_deletion_reconcile_active_session(self):
        from gitten.app import ProfilesDialog
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        w.open_repository(self.b.root); self.drain()
        b = w.repository_registry.active_repository_id
        p = w.profile_registry.add("Pythoine").profile_id
        w._select_profile(p)
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        dialog = ProfilesDialog(w.profile_registry, w.repository_registry, w)
        dialog.profiles_changed.connect(w._persist_profiles)
        self.assertEqual(dialog.profile_list.item(0).text(), "All Repositories")
        dialog.profile_list.setCurrentRow(0)
        self.assertFalse(dialog.remove_button.isEnabled())
        self.assertFalse(dialog.rename_button.isEnabled())
        dialog.profile_list.setCurrentRow(1)
        row = next(dialog.repository_list.item(i) for i in range(dialog.repository_list.count())
                   if dialog.repository_list.item(i).data(Qt.ItemDataRole.UserRole) == a)
        row.setCheckState(Qt.CheckState.Unchecked)
        self.assertIsNone(w.repository)
        self.assertEqual(w.profile_registry.remembered_repository(p), "")
        self.assertIsNotNone(w.repository_registry.get(a))
        with patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            dialog.remove_button.click()
        self.drain()
        self.assertEqual(w.profile_registry.active_profile_id, "")
        self.assertEqual(w.repository_registry.active_repository_id, b)
        self.assertEqual(w.repository.root, self.b.root)
        self.assertTrue((self.a.root / ".git").is_dir())
        dialog.reject()

    def test_profile_preferences_migration_reload_and_unavailable_restore(self):
        import json
        from gitten.app import GittenWindow
        w = self.window
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        b = w.repository_registry.active_repository_id
        p = w.profile_registry.add("Pythoine").profile_id
        w.profile_registry.set_membership(p, a, True)
        w._save_preferences()
        data = json.loads(self.runtime.config_path.read_text())
        data.pop("profile_last_repository_ids")
        data["profile_registry_version"] = 1
        data["active_profile_id"] = p
        # Simulate 0.2.6 leaving unrelated Beta open while Pythoine is selected.
        w.close(); self.app.processEvents()
        self.runtime.config_path.write_text(json.dumps(data))
        self.window = w = GittenWindow()
        self.assertIsNone(w.repository)
        self.assertEqual(w.profile_registry.remembered_repository(""), b)
        self.assertEqual(w.profile_registry.remembered_repository(p), "")
        w.open_repository(self.a.root); self.drain()
        w.close(); self.app.processEvents()
        self.window = w = GittenWindow(); self.drain()
        self.assertEqual(w.repository.root, self.a.root)
        self.assertEqual(w.profile_registry.active_profile_id, p)
        self.assertEqual(w.profile_registry.remembered_repository(p), a)
        w._select_profile(""); self.drain()
        self.assertEqual(w.repository.root, self.b.root)
        self.a.root.rename(self.root / "Moved Alpha")
        w._select_profile(p)
        self.assertIsNone(w.repository)
        self.assertEqual(w.profile_registry.remembered_repository(p), "")
        self.assertIsNotNone(w.repository_registry.get(a))
        self.assertFalse(self.a.root.exists())

    def test_profile_busy_guard_and_shared_recent_clear(self):
        w = self.window
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        p = w.profile_registry.add("Profile").profile_id
        w.profile_registry.set_membership(p, a, True)
        w._rebuild_profile_menu()
        w._local_mutation_busy = True
        w._update_repository_state()
        self.assertFalse(w.profile_menu.isEnabled())
        self.assertFalse(w.brand_logo.isEnabled())
        w._select_profile(p)
        self.assertEqual(w.profile_registry.active_profile_id, "")
        self.assertEqual(w.repository.root, self.b.root)
        w._local_mutation_busy = False
        w._update_repository_state()
        w._select_profile(p)
        w.clear_recent_repositories()
        self.assertEqual(w.recent_repositories, [str(self.b.root)])
        self.assertEqual(len(w.repository_registry.repositories), 2)
        self.assertEqual(w._profile_recent_paths(), [])


    def test_profile_navigation_and_active_manager_removal(self):
        from gitten.app import RepositoriesDialog
        from gitten.git_backend import GitRepository
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        c = GitRepository.init(self.root / "Gamma")
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        w.open_repository(c.root); self.drain()
        c_id = w.repository_registry.active_repository_id
        p = w.profile_registry.add("Profile").profile_id
        w.profile_registry.set_membership(p, a, True)
        w.profile_registry.set_membership(p, c_id, True)
        w._select_profile(p)
        w.next_repository_action.trigger(); self.drain()
        self.assertEqual(w.repository.root, self.a.root)
        w.show(); w.activateWindow(); w.diff_view.setFocus(); self.app.processEvents()
        QTest.keyClick(w.diff_view, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(w.repository.root, c.root)
        QTest.keyClick(w.diff_view, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(w.repository.root, self.a.root)
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        dialog.registry_changed.connect(w._persist_repository_registry)
        self.assertTrue(dialog.remove_action.isEnabled())
        with patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            dialog.remove_action.trigger()
        self.assertIsNone(w.repository)
        self.assertEqual(dialog.repository_list.count(), 1)
        self.assertEqual(dialog._selected_id(), c_id)
        self.assertIsNotNone(w.repository_registry.get(a))
        self.assertEqual(w.profile_registry.remembered_repository(), "")
        dialog.reject()

    def test_both_commit_key_variants_still_commit_in_named_profile(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        w = self.window
        p = w.profile_registry.add("Profile").profile_id
        w._select_profile(p)
        self.a.set_identity("Gitten QA", "qa@example.invalid", scope="local")
        w.open_repository(self.a.root); self.drain()
        w.show(); w.activateWindow()
        for i, key, modifiers in (
            (1, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier),
            (2, Qt.Key.Key_Enter, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier),
        ):
            (self.a.root / "change.txt").write_text(str(i))
            self.a.stage("change.txt")
            w.refresh_repository(); self.drain()
            w.commit_message.setText(f"Profile commit {i}")
            w.diff_view.setFocus(); self.app.processEvents()
            self.assertTrue(w.commit_action.isEnabled())
            QTest.keyClick(w.diff_view, key, modifiers)
            self.drain()
            self.assertEqual(len(self.a.history()), i)
            self.assertEqual(w.profile_registry.active_profile_id, p)

    def test_028_profile_order_menu_dialog_and_actual_cycling(self):
        from gitten import APP_VERSION
        from gitten.app import ProfilesDialog
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        w = self.window
        z = w.profile_registry.add("zeta").profile_id
        a = w.profile_registry.add("Alpha").profile_id
        m = w.profile_registry.add("middle").profile_id
        w._persist_profiles()
        self.assertEqual([x.name for x in w.profile_registry.profiles], ["zeta", "Alpha", "middle"])
        self.assertEqual([x.text() for x in w.profile_action_group.actions()],
                         ["All Repositories", "Alpha", "middle", "zeta"])
        self.assertTrue(w.profile_registry.rename(m, "beta"))
        w._persist_profiles()
        self.assertEqual([x.text() for x in w.profile_action_group.actions()],
                         ["All Repositories", "Alpha", "beta", "zeta"])
        dialog = ProfilesDialog(w.profile_registry, w.repository_registry, w)
        self.assertEqual([dialog.profile_list.item(i).text() for i in range(dialog.profile_list.count())],
                         ["All Repositories", "Alpha", "beta", "zeta"])
        dialog.reject()
        w.open_repository(self.a.root); self.drain()
        w._select_profile(a)
        w.open_repository(self.b.root); self.drain()
        w._select_profile("")
        self.drain()
        w.show(); w.activateWindow(); self.app.processEvents()
        ctrl = Qt.KeyboardModifier.ControlModifier
        shift = Qt.KeyboardModifier.ShiftModifier
        def cycle(key, mods, expected):
            control = w.diff_view if w.repository else w.start_repositories
            control.setFocus(); self.app.processEvents()
            QTest.keyClick(control, key, mods)
            self.drain()
            self.assertEqual(w.profile_registry.active_profile_id, expected)
        cycle(Qt.Key.Key_Tab, ctrl, a)
        self.assertEqual(w.repository.root, self.b.root)
        self.assertEqual(w.windowTitle(), f"{self.b.name} — gitten {APP_VERSION}")
        cycle(Qt.Key.Key_Tab, ctrl, m)
        self.assertIsNone(w.repository)
        self.assertEqual(w.windowTitle(), f"gitten {APP_VERSION}")
        cycle(Qt.Key.Key_Tab, ctrl, z)
        cycle(Qt.Key.Key_Tab, ctrl, "")
        self.assertEqual(w.repository.root, self.a.root)
        cycle(Qt.Key.Key_Tab, ctrl | shift, z)
        cycle(Qt.Key.Key_Backtab, ctrl | shift, m)
        cycle(Qt.Key.Key_Tab, ctrl | shift, a)
        self.assertEqual(w.repository.root, self.b.root)
        self.assertTrue(w.profile_registry.rename(a, "Zulu"))
        w._persist_profiles()
        self.assertEqual(w.profile_registry.active_profile_id, a)
        self.assertEqual(w.repository.root, self.b.root)
        self.assertEqual([x.text() for x in w.profile_action_group.actions()],
                         ["All Repositories", "beta", "zeta", "Zulu"])
        self.assertEqual(w.profile_action_group.checkedAction().data(), a)
        w.close_repository()
        self.assertEqual(w.windowTitle(), f"gitten {APP_VERSION}")

    def test_028_arrow_alternatives_and_dialog_isolation(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QLineEdit
        w = self.window
        w.open_repository(self.a.root); self.drain()
        w.open_repository(self.b.root); self.drain()
        w.show(); w.activateWindow(); self.app.processEvents()
        for control in (w.diff_view, w.commit_message, w.changes_tree, w.history_list, w.branch_combo):
            control.setFocus(); self.app.processEvents()
            QTest.keyClick(control, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier); self.drain()
            self.assertEqual(w.repository.root, self.a.root)
            QTest.keyClick(control, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier); self.drain()
            self.assertEqual(w.repository.root, self.a.root)
            QTest.keyClick(control, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier); self.drain()
            self.assertEqual(w.repository.root, self.b.root)
        p = w.profile_registry.add("Profile").profile_id
        w._persist_profiles()
        w.show_shortcuts()
        dialog = w.shortcuts_dialog
        search = dialog.findChild(QLineEdit)
        search.setText("alpha beta")
        search.setFocus()
        search.setCursorPosition(len(search.text()))
        self.app.processEvents()
        QTest.keyClick(search, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
        self.assertLess(search.cursorPosition(), len(search.text()))
        QTest.keyClick(search, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        self.drain()
        self.assertEqual(w.profile_registry.active_profile_id, "")
        self.assertEqual(w.repository.root, self.b.root)
        dialog.close()
        w._select_profile(p)
        w._local_mutation_busy = True
        w._update_repository_state()
        self.assertFalse(w.previous_profile_action.isEnabled())
        self.assertFalse(w.next_profile_action.isEnabled())
        w._local_mutation_busy = False
        w._update_repository_state()

    def test_028_add_to_profile_menu_available_even_when_empty(self):
        from gitten.app import RepositoriesDialog
        w = self.window
        w.open_repository(self.a.root); self.drain()
        w.open_repository(self.b.root); self.drain()
        p = w.profile_registry.add("Empty").profile_id
        w._select_profile(p)
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        self.assertEqual(dialog.repository_list.count(), 0)
        self.assertTrue(dialog.manage_button.isEnabled())
        self.assertFalse(dialog.rename_action.isEnabled())
        self.assertFalse(dialog.relink_action.isEnabled())
        self.assertFalse(dialog.remove_action.isEnabled())
        self.assertTrue(dialog.add_to_profile_action.isEnabled())
        self.assertFalse(hasattr(dialog, "add_registered_button"))
        self.assertEqual([a.text() if not a.isSeparator() else "|" for a in dialog.manage_menu.actions()],
                         ["Rename Label…", "Relink Folder…", "|", "Relocate Folder…", "|", "Add to Profile…", "Remove from Profile"])
        with patch("gitten.app.QInputDialog.getItem", return_value=(f"Alpha — {self.a.root}", True)):
            dialog.add_to_profile_action.trigger()
        self.assertEqual(dialog.repository_list.count(), 1)
        self.assertTrue(dialog.rename_action.isEnabled())
        dialog.reject()

    def test_028_view_order_and_dynamic_every_binding(self):
        from PyQt6.QtGui import QAction, QKeySequence
        from PyQt6.QtWidgets import QLineEdit, QComboBox
        w = self.window
        view = next(action.menu() for action in w.menuBar().actions()
                    if action.text().replace("&", "") == "View")
        self.assertEqual([a.text() if not a.isSeparator() else "|" for a in view.actions()],
                         ["Focus Changes", "Focus Diff", "Focus History", "|",
                          "Word Wrap", "Display Font…", "|", "Theme"])
        dynamic = QAction("Dynamic QA", w)
        dynamic.setShortcuts([QKeySequence("F6"), QKeySequence("Ctrl+Alt+J")])
        view.addAction(dynamic)
        hidden = QAction("Registered QA", w)
        hidden.setShortcut(QKeySequence("F7"))
        hidden.setProperty("shortcutMenu", "Repository")
        w.addAction(hidden)
        w.show_shortcuts()
        dialog = w.shortcuts_dialog
        table = dialog.table
        search = dialog.findChild(QLineEdit)
        category = dialog.findChild(QComboBox, "keyboardShortcutsMenu")
        def binding(command):
            return next(table.item(i, 1).text() for i in range(table.rowCount())
                        if table.item(i, 0).text() == command)
        def visible():
            return [table.item(i, 0).text() for i in range(table.rowCount())
                    if not table.isRowHidden(i)]
        def native(keys):
            return " / ".join(QKeySequence(k).toString(QKeySequence.SequenceFormat.NativeText) for k in keys)
        self.assertEqual(binding("Previous Repository"), native(["Ctrl+Up", "Ctrl+Left"]))
        self.assertEqual(binding("Next Repository"), native(["Ctrl+Down", "Ctrl+Right"]))
        self.assertEqual(binding("Previous Profile"), native(["Ctrl+Shift+Tab"]))
        self.assertEqual(binding("Next Profile"), native(["Ctrl+Tab"]))
        self.assertEqual(binding("Commit Staged"), native(["Ctrl+Enter", "Ctrl+Return"]))
        self.assertEqual(binding("Dynamic QA"), native(["F6", "Ctrl+Alt+J"]))
        # Independently enumerate actual menu and registered window actions,
        # so a missing primary or alternative in the discovery implementation fails.
        actions = set(w.actions())
        def walk(menu):
            for action in menu.actions():
                if action.menu() is not None:
                    walk(action.menu())
                elif not action.isSeparator():
                    actions.add(action)
        for menu_action in w.menuBar().actions():
            walk(menu_action.menu())
        expected = {}
        for action in actions:
            keys = [sequence.toString(QKeySequence.SequenceFormat.NativeText)
                    for sequence in action.shortcuts() if not sequence.isEmpty()]
            label = action.text().replace("&", "").replace("…", "").strip()
            if keys and label:
                expected[label] = " / ".join(dict.fromkeys(keys))
        self.assertEqual({table.item(i, 0).text(): table.item(i, 1).text()
                          for i in range(table.rowCount())}, expected)
        search.setText("left ctrl")
        self.assertEqual(visible(), ["Previous Repository"])
        search.setText("up left")
        self.assertEqual(visible(), [])
        search.setText("return ctrl")
        self.assertEqual(visible(), ["Commit Staged"])
        search.setText("alt j")
        self.assertEqual(visible(), ["Dynamic QA"])
        dynamic.setShortcuts([QKeySequence("F6"), QKeySequence("Ctrl+Alt+K")])
        self.app.processEvents()
        self.assertEqual(binding("Dynamic QA"), native(["F6", "Ctrl+Alt+K"]))
        self.assertEqual(visible(), [])
        search.setText("alt k")
        self.assertEqual(visible(), ["Dynamic QA"])
        search.clear()
        category.setCurrentText("Repository")
        self.assertIn("Registered QA", visible())
        self.assertIn("Next Profile", visible())
        self.assertNotIn("Next Repository", visible())
        dialog.close()

    def test_029_active_relocation_preserves_registry_profiles_recents_and_geometry(self):
        import json
        from gitten.app import RepositoriesDialog
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        w.open_repository(self.a.root); self.drain()
        record_id = w.repository_registry.active_repository_id
        w.repository_registry.rename(record_id, "My Alpha")
        p = w.profile_registry.add("Pythoine").profile_id
        q = w.profile_registry.add("Other").profile_id
        w.profile_registry.set_membership(p, record_id, True)
        w.profile_registry.set_membership(q, record_id, True)
        w._select_profile(p)
        w.open_repository(self.a.root); self.drain()
        self.a.set_identity("Relocation QA", "qa@example.invalid", scope="local")
        (self.a.root / "tracked").write_text("first")
        self.a.stage("tracked")
        self.a.commit("First")
        (self.a.root / "tracked").write_text("staged")
        self.a.stage("tracked")
        (self.a.root / "tracked").write_text("unstaged")
        (self.a.root / "untracked").write_text("local")
        w.refresh_repository(); self.drain()
        w.commit_message.setText("Unsent draft")
        parent = self.root / "new parent"
        parent.mkdir()
        destination = parent / self.a.root.name
        original_geometry = w.geometry()
        original_commit_parent = w.commit_message.parentWidget()
        remembered = w.profile_registry.serialise_last_repositories()
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        self.assertTrue(dialog.relocate_action.isEnabled())
        self.assertFalse(dialog.relink_action.isEnabled())
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(parent)), \
             patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
             patch("gitten.app.QMessageBox.warning") as warning:
            dialog.relocate_action.trigger()
            warning.assert_not_called()
        self.drain()
        self.assertEqual(w.repository.root, destination)
        self.assertEqual(w.repository_registry.active_repository_id, record_id)
        self.assertEqual(w.repository_registry.get(record_id).name, "My Alpha")
        self.assertEqual(w.repository_registry.get(record_id).folder, destination)
        self.assertEqual(w.profile_registry.serialise_last_repositories(), remembered)
        self.assertTrue(w.profile_registry.contains(record_id, p))
        self.assertTrue(w.profile_registry.contains(record_id, q))
        self.assertIn(str(destination), w.recent_repositories)
        self.assertNotIn(str(self.a.root), w.recent_repositories)
        self.assertEqual(w.commit_message.text(), "Unsent draft")
        self.assertEqual(w.commit_message.parentWidget(), original_commit_parent)
        self.assertEqual(w.geometry(), original_geometry)
        self.assertFalse(self.a.root.exists())
        self.assertEqual((destination / "tracked").read_text(), "unstaged")
        self.assertEqual((destination / "untracked").read_text(), "local")
        self.assertEqual(len(w.repository.history()), 1)
        self.assertEqual(w._watched_root, destination)
        data = json.loads(self.runtime.config_path.read_text())
        self.assertEqual(data["last_repository"], str(destination))
        self.assertEqual(data["active_repository_id"], record_id)
        self.assertEqual(data["profile_last_repository_ids"], remembered)
        self.assertFalse(w._relocation_journal().exists())
        self.assertIn(str(destination), dialog.repository_list.currentItem().text())
        dialog.reject()
        w._select_profile(""); self.drain()
        self.assertEqual(w.repository.root, destination)

    def test_029_inactive_relocation_and_cancel_keep_active_session(self):
        from gitten.app import RepositoriesDialog
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        w.open_repository(self.a.root); self.drain()
        a = w.repository_registry.active_repository_id
        w.open_repository(self.b.root); self.drain()
        b = w.repository_registry.active_repository_id
        parent = self.root / "destination"
        parent.mkdir()
        destination = parent / self.a.root.name
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        dialog._populate(a)
        self.assertTrue(dialog.relocate_action.isEnabled())
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(parent)), \
             patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            dialog.relocate_action.trigger()
        self.assertTrue(self.a.root.exists())
        self.assertFalse(destination.exists())
        w.commit_message.setText("Beta draft")
        with patch("gitten.app.QFileDialog.getExistingDirectory", return_value=str(parent)), \
             patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
             patch("gitten.app.QMessageBox.warning") as warning:
            dialog.relocate_action.trigger()
            warning.assert_not_called()
        self.drain()
        self.assertEqual(w.repository.root, self.b.root)
        self.assertEqual(w.repository_registry.active_repository_id, b)
        self.assertEqual(w.commit_message.text(), "Beta draft")
        self.assertEqual(w.repository_registry.get(a).folder, destination)
        self.assertFalse(self.a.root.exists())
        self.assertIn(str(destination), w.recent_repositories)
        w._local_mutation_busy = True
        dialog._update_buttons()
        self.assertFalse(dialog.relocate_action.isEnabled())
        w._local_mutation_busy = False
        dialog.reject()

    def test_029_failed_settings_save_rolls_back_active_move(self):
        from gitten.app import RepositoriesDialog
        w = self.window
        w.open_repository(self.a.root); self.drain()
        record_id = w.repository_registry.active_repository_id
        record = w.repository_registry.get(record_id)
        old_config = self.runtime.config_path.read_bytes()
        old_recents = list(w.recent_repositories)
        parent = self.root / "destination"
        parent.mkdir()
        destination = parent / self.a.root.name
        w.commit_message.setText("Keep this draft")
        dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        with patch.object(w, "_save_preferences", side_effect=OSError("injected write failure")), \
             patch("gitten.app.QMessageBox.warning") as warning:
            self.assertFalse(w._relocate_repository(record, destination, dialog))
            self.assertIn("injected write failure", warning.call_args.args[2])
        self.drain()
        self.assertTrue(self.a.root.is_dir())
        self.assertFalse(destination.exists())
        self.assertEqual(w.repository.root, self.a.root)
        self.assertEqual(w.repository_registry.get(record_id), record)
        self.assertEqual(w.repository_registry.active_repository_id, record_id)
        self.assertEqual(w.recent_repositories, old_recents)
        self.assertEqual(w.commit_message.text(), "Keep this draft")
        self.assertEqual(self.runtime.config_path.read_bytes(), old_config)
        self.assertFalse(w._relocation_journal().exists())
        dialog.reject()

    def test_029_real_cross_device_move_and_persistence(self):
        import json
        import errno
        from gitten.app import RepositoriesDialog
        from gitten import repository_relocation as relocation
        from contextlib import nullcontext
        w = self.window
        w.open_repository(self.a.root); self.drain()
        record = w.repository_registry.get(w.repository_registry.active_repository_id)
        (self.a.root / "untracked").write_text("preserved")
        # Exercise a real EXDEV where a second writable filesystem exists.
        # Otherwise deliberately force only the first rename to take the copy path.
        second = Path("/dev/shm")
        real_cross = (second.is_dir() and os.access(second, os.W_OK)
                      and second.stat().st_dev != self.a.root.stat().st_dev)
        with tempfile.TemporaryDirectory(dir=str(second) if real_cross else str(self.root)) as parent:
            destination = Path(parent).resolve() / self.a.root.name
            original = relocation._rename_exclusive
            def force_cross(src, dst):
                if src == self.a.root and dst == destination:
                    raise OSError(errno.EXDEV, "forced cross-device path")
                return original(src, dst)
            dialog = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
            with (nullcontext() if real_cross else patch.object(relocation, "_rename_exclusive", side_effect=force_cross)), \
                 patch("gitten.app.QMessageBox.warning") as warning:
                self.assertTrue(w._relocate_repository(record, destination, dialog))
                warning.assert_not_called()
            self.drain()
            self.assertEqual(w.repository.root, destination)
            self.assertEqual((destination / "untracked").read_text(), "preserved")
            self.assertFalse(self.a.root.exists())
            saved = json.loads(self.runtime.config_path.read_text())
            self.assertEqual(saved["repositories"], [{"id": record.repository_id, "name": record.name,
                                                        "folder": str(destination)}])
            self.assertFalse(w._relocation_journal().exists())
            self.assertFalse(list(self.root.glob(".gitten-relocation-*")))
            self.assertFalse(list(Path(parent).glob(".gitten-relocation-*")))
            w.close_repository()
            dialog.reject()

    def test_029_recovery_record_does_not_delete_files_or_forget_profile(self):
        import json
        from gitten.app import GittenWindow
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        w.open_repository(self.a.root); self.drain()
        item = w.repository_registry.active_repository_id
        w.close(); self.app.processEvents()
        destination = self.root / "moved"
        self.a.root.rename(destination)
        journal = w._relocation_journal()
        journal.write_text(json.dumps({"source": str(self.a.root), "destination": str(destination),
                                       "copy": str(self.root / "copy"), "backup": str(self.root / "backup"),
                                       "pid": os.getpid()}))
        with patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            self.window = w = GittenWindow()
        self.assertIsNone(w.repository)
        self.assertEqual(w.profile_registry.remembered_repository(""), item)
        self.assertTrue(journal.exists())
        with patch("gitten.app.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(w._resolve_relocation_recovery(w))
        self.assertFalse(journal.exists())
        self.assertTrue(destination.is_dir())
        self.assertFalse(self.a.root.exists())
        self.assertEqual(w.repository_registry.get(item).folder, self.a.root)

    def test_030_all_repository_presentations_share_label_order_and_mru(self):
        from gitten.app import ProfilesDialog, RepositoriesDialog
        from gitten.git_backend import GitRepository
        from PyQt6.QtCore import Qt
        w = self.window
        c = GitRepository.init(self.root / "Gamma")
        d = GitRepository.init(self.root / "Delta")
        # Folder names and registration order deliberately disagree with display labels.
        z, a, b, delta = (w.repository_registry.add_folder(repo.root, label)
                         for repo, label in ((self.a, "Zulu"), (self.b, "alpha"),
                                             (c, "Bravo"), (d, "Delta")))
        p = w.profile_registry.add("Scoped").profile_id
        for record in (z, b):
            w.profile_registry.set_membership(p, record.repository_id, True)
        recent = [str(record.folder) for record in (z, a, b, delta)]
        w.recent_repositories = recent[:]
        w._persist_profiles()
        expected = [record.repository_id for record in (a, b, delta, z)]
        def ids(widget, role=Qt.ItemDataRole.UserRole):
            return [widget.item(i).data(role) for i in range(widget.count())]
        def verify_recents(paths):
            self.assertEqual(ids(w.start_recent), paths)
            self.assertEqual([action.text() for action in w.recent_menu.actions()
                              if not action.isSeparator() and action.text() != "Clear Recent Repositories"],
                             paths)
        self.assertEqual(ids(w.start_repositories), expected)
        verify_recents(recent)
        manager = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        self.assertEqual(ids(manager.repository_list, manager.REPOSITORY_ID_ROLE), expected)
        manager.reject()
        profile_manager = ProfilesDialog(w.profile_registry, w.repository_registry, w)
        self.assertEqual(ids(profile_manager.repository_list, profile_manager.REPOSITORY_ID_ROLE), expected)
        profile_manager.profile_list.setCurrentRow(1)
        self.assertEqual(ids(profile_manager.repository_list, profile_manager.REPOSITORY_ID_ROLE), expected)
        self.assertEqual([profile_manager.repository_list.item(i).checkState()
                          for i in range(4)], [Qt.CheckState.Unchecked, Qt.CheckState.Checked,
                                               Qt.CheckState.Unchecked, Qt.CheckState.Checked])
        profile_manager.reject()
        w._select_profile(p)
        self.assertEqual(ids(w.start_repositories), [b.repository_id, z.repository_id])
        verify_recents([recent[0], recent[2]])
        manager = RepositoriesDialog(w.repository_registry, w, profiles=w.profile_registry)
        manager.registry_changed.connect(w._persist_repository_registry)
        self.assertEqual(ids(manager.repository_list, manager.REPOSITORY_ID_ROLE),
                         [b.repository_id, z.repository_id])
        with patch("gitten.app.QInputDialog.getItem", return_value=("", False)) as chooser:
            manager.add_to_profile_action.trigger()
            self.assertEqual(chooser.call_args.args[3],
                             [f"alpha — {a.folder}", f"Delta — {delta.folder}"])
        manager.search_edit.setText("zulu")
        self.assertEqual(ids(manager.repository_list, manager.REPOSITORY_ID_ROLE), [z.repository_id])
        manager.search_edit.clear()
        manager._populate(z.repository_id)
        with patch("gitten.app.QInputDialog.getText", return_value=("aardvark", True)):
            manager.rename_action.trigger()
        self.assertEqual(ids(manager.repository_list, manager.REPOSITORY_ID_ROLE),
                         [z.repository_id, b.repository_id])
        self.assertEqual(manager._selected_id(), z.repository_id)
        self.assertEqual(ids(w.start_repositories), [z.repository_id, b.repository_id])
        verify_recents([recent[0], recent[2]])
        self.assertEqual([r.repository_id for r in w.repository_registry.repositories],
                         [r.repository_id for r in (z, a, b, delta)])
        manager.reject()

    def test_030_keyboard_navigation_follows_visible_sorted_order(self):
        from gitten.git_backend import GitRepository
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        w = self.window
        c = GitRepository.init(self.root / "Gamma")
        z, a, b = (w.repository_registry.add_folder(repo.root, label)
                   for repo, label in ((self.a, "Zulu"), (self.b, "alpha"), (c, "Bravo")))
        profile = w.profile_registry.add("Subset")
        for record in (z, a):
            w.profile_registry.set_membership(profile.profile_id, record.repository_id, True)
        w._persist_profiles()
        w.show(); w.activateWindow(); self.app.processEvents()
        def cycle(key, record):
            control = w.diff_view if w.repository else w.start_repositories
            control.setFocus(); self.app.processEvents()
            QTest.keyClick(control, key, Qt.KeyboardModifier.ControlModifier)
            self.drain()
            self.assertEqual(w.repository_registry.active_repository_id, record.repository_id)
            self.assertEqual(w.repository.root, record.folder)
        cycle(Qt.Key.Key_Down, a)
        cycle(Qt.Key.Key_Right, b)
        cycle(Qt.Key.Key_Down, z)
        cycle(Qt.Key.Key_Right, z)  # no wrap
        cycle(Qt.Key.Key_Left, b)
        cycle(Qt.Key.Key_Up, a)
        w._select_profile(profile.profile_id)
        self.drain()
        cycle(Qt.Key.Key_Right, a)
        cycle(Qt.Key.Key_Down, z)
        cycle(Qt.Key.Key_Left, a)
        cycle(Qt.Key.Key_Up, a)  # no wrap
        self.assertEqual(w.profile_registry.remembered_repository(), a.repository_id)
