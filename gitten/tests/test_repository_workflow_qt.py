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
        self.assertEqual(self.window.windowTitle(), f"Beta — gitten {APP_VERSION}")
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
        self.assertEqual(self.window.manage_repositories_action.shortcut(), QKeySequence("Ctrl+R"))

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
        self.assertEqual([action.text() for action in manager.manage_menu.actions()],
                         ["Rename Label…", "Relink Folder…", "Remove from gitten"])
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
