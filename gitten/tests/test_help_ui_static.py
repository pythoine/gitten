from __future__ import annotations
import ast
import unittest
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1]
APP = PROGRAM / "app.py"
INIT = PROGRAM / "__init__.py"

class HelpUiStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = APP.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.text, filename=str(APP))

    def test_plain_numeric_version_identity(self) -> None:
        init_text = INIT.read_text(encoding="utf-8")
        self.assertIn('APP_VERSION = "0.2.8"', init_text)
        self.assertNotIn("RELEASE_LABEL", init_text)
        self.assertNotIn("RELEASE_LABEL", self.text)

    def test_orderly_qt_shutdown_contract(self) -> None:
        for marker in (
            "def _prepare_shutdown(self) -> bool:",
            "self.thread_pool.waitForDone(5000)",
            "window.deleteLater()",
            "QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)",
        ):
            self.assertIn(marker, self.text)
        self.assertLess(self.text.index("window.deleteLater()"),
                        self.text.index("QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)"))

    def test_terminology_is_floating_only(self) -> None:
        self.assertIn("class GitTerminologyDialog(QDialog)", self.text)
        self.assertIn('QAction("Git Terminology…", self)', self.text)
        self.assertIn('setWindowTitle(app_dialog_title("Git Terminology"))', self.text)
        self.assertIn("self.setModal(False)", self.text)
        self.assertNotIn("Terminology Sidebar", self.text)
        for term in ('"Commit"', '"Branch"', '"Push"', '".git"', '"Working tree"'):
            self.assertIn(term, self.text)

    def test_runtime_dialog_contract(self) -> None:
        self.assertIn('QAction("Runtime…", self)', self.text)
        for label in ('("Python", platform.python_version())', '("PyQt6", PYQT_VERSION_STR)', '("Qt", QT_VERSION_STR)', '("Git executable", git_path)', '("Configuration", str(self.runtime_paths.config_path))'):
            self.assertIn(label, self.text)
        self.assertIn('name_label = QLabel(f"{label_text}:", dialog)', self.text)
        self.assertIn('name_font.setBold(True)', self.text)
        self.assertIn('form.addRow(name_label, value_label)', self.text)

    def test_019_action_corrective(self) -> None:
        self.assertIn('self.clone_action.setShortcut(QKeySequence("Ctrl+Shift+D"))', self.text)
        self.assertIn('self.open_folder_action.setShortcut(QKeySequence("Ctrl+Shift+O"))', self.text)
        self.assertIn('self.clone_action.triggered.connect(self.clone_repository)', self.text)
        self.assertIn('self.open_folder_action.triggered.connect(self.open_repository_folder)', self.text)
        self.assertNotIn('git_version_action', self.text)
        self.assertNotIn('def show_git_version(', self.text)
        self.assertIn('help_menu.addAction(self.runtime_action)', self.text)
        self.assertIn('("Git Version", self._git_version_text())', self.text)
        self.assertEqual(self.text.count('QKeySequence("Ctrl+Shift+O")'), 1)
        self.assertEqual(self.text.count('QKeySequence("Ctrl+Shift+D")'), 1)

    def test_020_exact_help_menu_and_actions(self) -> None:
        expected = [
            "help_menu.addAction(self.documentation_action)",
            "help_menu.addSeparator()",
            "help_menu.addAction(self.terminology_action)",
            "help_menu.addAction(self.shortcuts_action)",
            "help_menu.addSeparator()",
            "help_menu.addAction(self.github_action)",
            "help_menu.addAction(self.issue_action)",
            "help_menu.addSeparator()",
            "help_menu.addAction(self.runtime_action)",
            "help_menu.addAction(self.about_action)",
        ]
        body = self.text.split('help_menu = self.menuBar().addMenu("&Help")', 1)[1].split(
            '    def _build_toolbar', 1)[0]
        self.assertEqual([line.strip() for line in body.splitlines() if line.strip()], expected)
        for marker in (
            'self.documentation_action = QAction("Documentation", self)',
            'self.documentation_action.setShortcut(QKeySequence("F1"))',
            'self.documentation_action.triggered.connect(self.open_documentation)',
            'self.terminology_action.setShortcut(QKeySequence("Shift+F1"))',
            'self.terminology_action.triggered.connect(self.show_terminology)',
            'self.shortcuts_action.setShortcut(QKeySequence("Ctrl+Shift+/"))',
            'self.github_action = QAction("GitHub Repository", self)',
            'QUrl("https://github.com/pythoine/gitten")',
            'self.issue_action = QAction("Raise an Issue", self)',
            'QUrl("https://github.com/pythoine/gitten/issues/new")',
            'readme = self.runtime_paths.documentation_path',
            'QDesktopServices.openUrl(QUrl.fromLocalFile(str(readme)))',
        ):
            self.assertIn(marker, self.text)
        self.assertEqual(self.text.count('QKeySequence("F1")'), 1)
        self.assertEqual(self.text.count('QKeySequence("Shift+F1")'), 1)

    def test_commit_message_menu_placement(self) -> None:
        menu = self.text.split('changes_menu = self.menuBar().addMenu("&Changes")', 1)[1].split(
            'view_menu = self.menuBar().addMenu("&View")', 1)[0]
        self.assertTrue(menu.rstrip().endswith(
            'changes_menu.addAction(self.unstage_all_action)\n'
            '        changes_menu.addSeparator()\n'
            '        self.commit_message_menu = changes_menu.addMenu("Commit Message")\n'
            '        self.commit_message_menu.addActions([self.ask_commit_message_action, self.custom_commit_message_action])\n'
            '        changes_menu.addAction(self.commit_action)'))
        self.assertIn('QAction("Ask every time", self, checkable=True)', self.text)
        self.assertIn('QAction("Custom…", self, checkable=True)', self.text)
        self.assertIn('"default_commit_message": self.default_commit_message', self.text)

    def test_about_family_geometry_and_content(self) -> None:
        for marker in ("dialog.setMinimumWidth(390)", "layout.setContentsMargins(24, 22, 24, 18)", "layout.setSpacing(10)", "112,", "QDialogButtonBox.StandardButton.Ok", "Built with Python and PyQt6.", "Friendly. Fast. Focused."):
            self.assertIn(marker, self.text)
        self.assertIn("https://github.com/pythoine/gitten", self.text)
        self.assertNotIn("https://github.com/brunonlinespace/gitten", self.text)
        self.assertNotIn("https://github.com/brunonlinespace/gitten-pad", self.text)
        self.assertIn('QLabel(f"Version {APP_VERSION}", dialog)', self.text)

    def test_conflict_discard_is_not_enabled(self) -> None:
        self.assertIn('all(mode in {"unstaged", "untracked"} for _change, mode in entries)', self.text)
        self.assertIn('QAction("Resolve Conflict…", self)', self.text)
    def test_clone_and_remote_ui_contract(self) -> None:
        for marker in (
            'QAction("Clone Repository…", self)',
            'QAction("Remotes…", self)',
            'class CloneRepositoryDialog(QDialog)',
            'class RemotesDialog(QDialog)',
            '["Name", "Fetch URL", "Push URL"]',
            'self.git_process.setArguments(["clone", repository, str(destination)])',
            'env.insert("GIT_TERMINAL_PROMPT", "0")',
            'self.name_edit.setText(remote.name if remote else "")',
            'self.url_edit.setText(remote.fetch_url if remote else "https://github.com/")',
            'Use File → Clone Repository… to create and open a local copy.',
            'Use Repository → Remotes… to inspect or configure remotes.',
        ):
            self.assertIn(marker, self.text)

    def test_initialize_offers_remote_without_automatic_git_mutation(self) -> None:
        self.assertIn('prompt.setText("Repository initialised successfully.")', self.text)
        self.assertIn('prompt.addButton("Add Remote…", QMessageBox.ButtonRole.AcceptRole)', self.text)
        self.assertNotIn('"push", "--set-upstream"', self.text)


    def test_branch_upstream_ui_contract(self) -> None:
        for marker in (
            'class PublishBranchDialog(QDialog)',
            'class NewBranchDialog(QDialog)',
            '["Branch", "Upstream", "Status"]',
            'QPushButton("Upstream…", self)',
            'self.upstream_menu.addAction("Set Upstream…")',
            'self.upstream_menu.addAction("Remove Upstream")',
            'repo.branch_infos()',
            'repo.remote_branches()',
            'GitRepository.first_push_args',
            'self.push_action.triggered.connect(self.push_repository)',
        ):
            self.assertIn(marker, self.text)


    def test_017_requested_interface_changes(self) -> None:
        branch = self.text.split('class BranchDialog(QDialog):', 1)[1].split('class GitTerminologyDialog', 1)[0]
        constructor = branch.split('    def selected(', 1)[0]
        self.assertNotIn('QPushButton("Refresh", self)', constructor)
        self.assertIn('row.addWidget(buttons)', constructor)
        self.assertNotIn('layout.addWidget(buttons)', constructor)
        self.assertIn('self.upstream_button.setMenu(self.upstream_menu)', constructor)
        self.assertIn('self.previous_repository_action.setShortcuts([QKeySequence("Ctrl+Up"), QKeySequence("Ctrl+Left")])', self.text)
        self.assertIn('self.next_repository_action.setShortcuts([QKeySequence("Ctrl+Down"), QKeySequence("Ctrl+Right")])', self.text)
        self.assertIn('("Git Version", self._git_version_text())', self.text)

    def test_working_changes_and_theme_contract(self) -> None:
        for marker in (
            'QFileSystemWatcher(self)',
            'self.monitor_debounce.setInterval(350)',
            'def refresh_working_tree(self)',
            'class DiffHighlighter(QSyntaxHighlighter)',
            'QAction("Stage Hunk", self)',
            'QAction("Unstage Hunk", self)',
            'self.repository.stage_hunk(',
            'self.repository.unstage_hunk(',
            'self.theme_menu = view_menu.addMenu("Theme")',
            'def set_theme(self, theme: str)',
            'self.theme = "system"',
            'data.get("appimage_theme")',
        ):
            self.assertIn(marker, self.text)
        for forbidden in ("GITTEN_APPIMAGE_THEME", "GITTEN_PAD_APPIMAGE_THEME", 'addMenu("AppImage Theme")'):
            self.assertNotIn(forbidden, self.text)


    def test_identity_conflict_history_and_multiselect_contract(self) -> None:
        for marker in (
            'class GitIdentityDialog(QDialog)',
            'QAction("Git Author Identity…", self)',
            'Git Author Identity Required',
            'self.repo.set_identity(',
            'self.repo.clear_local_identity()',
            'class ConflictDialog(QDialog)',
            'QAction("Resolve Conflict…", self)',
            'Stage as Resolved',
            'Abort Operation…',
            'QAbstractItemView.SelectionMode.ExtendedSelection',
            'self.repository.stage_many(paths)',
            'self.repository.unstage_many(paths)',
            'self.repository.discard_many(changes)',
            'self.history_files = QTreeWidget(history_page)',
            'QPushButton("Restore File…", history_page)',
            'QPushButton("Revert Commit…", history_page)',
            'repo.restore_path(',
            'repo.revert_commit(',
        ):
            self.assertIn(marker, self.text)

    def test_remote_authentication_gui_contract(self) -> None:
        for marker in (
            'class RemoteAuthenticationDialog(QDialog)',
            'QAction("Remote Authentication…", self)',
            'QPushButton("Sign in with Browser", self)',
            'QPushButton("Check Status", self)',
            'QPushButton("Sign Out…", self)',
            'github_login_args(',
            'github_setup_git_args(',
            'github_status_args(',
            'GH_PROMPT_DISABLED',
            'Remote Authentication Required',
            'Existing local commits and working files are unchanged',
            'QPushButton("Authenticate GitHub…", self)',
            '("GitHub CLI", self._github_cli_version_text())',
        ):
            self.assertIn(marker, self.text)
        for forbidden in ('Open Git Shell', 'gh auth login"', 'password_edit', 'token_edit'):
            self.assertNotIn(forbidden, self.text)


    def test_uiux_refinement_contract(self) -> None:
        for marker in (
            'self.central_stack = QStackedWidget(self)',
            'QPushButton("Open Repository…", self.start_page)',
            'self.start_recent = QListWidget(recent_panel)',
            'self.start_repositories = QListWidget(repositories_panel)',
            'start_outer.addLayout(inventories, 1)',
            'self.repo_path_label = QLabel("", repo_identity)',
            'self.brand_logo = ClickableLabel(brand_widget)',
            'self.commit_message.textChanged.connect(self._update_commit_state)',
            'self.hunk_controls.setVisible(bool(count))',
            'QPushButton("Remove Repository Override", self)',
            '1  Inspect versions   →   2  Edit the Working File   →   3  Stage as Resolved',
            'QAction("Keyboard Shortcuts", self)',
            'self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")',
            'splitter.addWidget(changes_page)',
            'splitter.addWidget(diff_page)',
            'splitter.addWidget(history_page)',
            'QLabel("History", history_page)',
            'QLabel("Changes", changes_page)',
            'QKeySequence("Ctrl+1")',
            'QKeySequence("Ctrl+2")',
            'QKeySequence("Ctrl+3")',
            'QKeySequence("Ctrl+Shift+/")',
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn('self.left_tabs = QTabWidget', self.text)
        start_page = self.text.split('self.start_page = QWidget(self.central_stack)', 1)[1].split(
            'self.central_stack.addWidget(self.start_page)', 1)[0]
        self.assertNotIn('start_outer.addStretch', start_page)
        toolbar = self.text.split('    def _build_toolbar(self) -> None:', 1)[1].split('    def _rebuild_recent_menu(self) -> None:', 1)[0]
        self.assertNotIn('addSeparator()', toolbar)
        self.assertIn('spring.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)', toolbar)

    def test_016_targeted_repository_ui_corrective(self) -> None:
        for marker in (
            'self.exit_action = QAction("Exit", self)',
            'self.manage_repositories_action.setShortcut(QKeySequence("F9"))',
            'file_menu.addAction(self.manage_repositories_action)',
            'brand_layout.addWidget(self.brand_logo)',
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn('Ctrl+Alt+O', self.text)
        self.assertNotIn('brand_name = QLabel("gitten", brand_widget)', self.text)
        self.assertIn('file_menu.addAction(self.refresh_action)\n        file_menu.addSeparator()\n        file_menu.addAction(self.exit_action)', self.text)

    def test_registered_repositories_are_separate_from_recents(self) -> None:
        for marker in (
            'self.repository_registry = RepositoryRegistry()',
            'class RepositoriesDialog(QDialog)',
            'QAction("Manage Repositories…", self)',
            'self.recent_menu = file_menu.addMenu("Recent Repositories")',
            'file_menu.addAction(self.manage_repositories_action)',
            'QPushButton("Register Repository…", self)',
            'QPushButton("Manage Repository", self)',
            'self.manage_menu.addAction("Rename Label…")',
            'self.manage_menu.addAction("Relink Folder…")',
            '"Remove from Profile" if self.profile_id else "Remove from gitten"',
            'actions.addWidget(self.buttons)',
            'self.search_edit.setPlaceholderText("Search repositories…")',
            'query not in f"{repository.name}\\n{repository.folder}".casefold()',
            '"The repository folder, Git history, and files will not be deleted."',
            '"repositories": self.repository_registry.serialise()',
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn('self.repositories_menu =', self.text)
        self.assertNotIn('self.repository_action_group =', self.text)

    def test_025_actionable_pull_and_single_row_dialogs(self) -> None:
        for marker in (
            'self.pull_action.triggered.connect(self.pull_repository)',
            'def pull_repository(self) -> None:',
            'prompt.addButton("Open Branches…", QMessageBox.ButtonRole.AcceptRole)',
            'self.show_branches()',
            'row.addWidget(buttons)\n        layout.addLayout(row)',
        ):
            self.assertIn(marker, self.text)
        remotes = self.text.split('class RemotesDialog(QDialog):', 1)[1].split(
            '    def selected_remote', 1)[0]
        self.assertNotIn('layout.addWidget(buttons)', remotes)
        manager = self.text.split('class RepositoriesDialog(QDialog):', 1)[1].split(
            '    def _project_text', 1)[0]
        self.assertNotIn('root.addWidget(self.buttons)', manager)

    def test_nuxpad_help_dialog_conventions(self) -> None:
        shortcuts = self.text.split('    def show_shortcuts(self) -> None:', 1)[1].split('    def show_terminology(self) -> None:', 1)[0]
        for marker in (
            'dialog.setObjectName("keyboardShortcutsDialog")',
            'dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)',
            'dialog.setModal(False)',
            'dialog.resize(700, 560)',
            'search.setPlaceholderText("Search commands or shortcuts")',
            'search.setClearButtonEnabled(True)',
            'category.setObjectName("keyboardShortcutsMenu")',
            'category.addItems(["All", *catalog.keys()])',
            'table = QTableWidget(0, 2, dialog)',
            'table.setAlternatingRowColors(True)',
            'table.setHorizontalHeaderLabels(["Command", "Shortcut"])',
            'shortcut_query_matches(query, tokens)',
            'updated_rows.sort(key=lambda row: row[1].casefold())',
            'QDialogButtonBox.StandardButton.Ok',
            'dialog.show()',
        ):
            self.assertIn(marker, shortcuts)
        self.assertNotIn('dialog.exec()', shortcuts)
        about = self.text.split('    def show_about(self) -> None:', 1)[1].split('    def show_git_error', 1)[0]
        for marker in (
            'dialog.setModal(False)',
            'dialog.setMinimumWidth(390)',
            'layout.setContentsMargins(24, 22, 24, 18)',
            '112,',
            'Friendly. Fast. Focused.',
            'Built with Python and PyQt6.',
            'Bruno Machado (<a href="https://github.com/brunonlinespace/">brunonlinespace</a>)',
        ):
            self.assertIn(marker, about)
        self.assertNotIn('Configuration:', about)
        self.assertNotIn('[<a href=', about)

    def test_026_profiles_display_toolbar_and_shortcuts(self) -> None:
        for marker in (
            'self.profile_registry = ProfileRegistry()',
            'class ProfilesDialog(QDialog)',
            'self.profile_menu = repo_menu.addMenu("Profile")',
            'self.profile_menu.addAction("Manage Profiles…")',
            'self.brand_logo = ClickableLabel(brand_widget)',
            'self.brand_logo.clicked.connect(self._show_profile_menu_from_logo)',
            '"profiles": self.profile_registry.serialise()',
            '"active_profile_id": self.profile_registry.active_profile_id',
            'QAction("Display Font…", self)',
            'QAction("Word Wrap", self, checkable=True)',
            'self.manage_repositories_action.setShortcut(QKeySequence("F9"))',
            'self.remotes_action.setShortcut(QKeySequence("Ctrl+R"))',
            'self.commit_action.setShortcuts([QKeySequence("Ctrl+Enter"), QKeySequence("Ctrl+Return")])',
            'self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")',
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn('self.remotes_action.setShortcut(QKeySequence("Ctrl+Shift+R"))', self.text)
        self.assertIn('self.setWindowTitle(f"{self.repository.name} — {APP_NAME} {APP_VERSION}")', self.text)

        repository_menu = self.text.split('repo_menu = self.menuBar().addMenu("&Repository")', 1)[1].split(
            'changes_menu = self.menuBar().addMenu("&Changes")', 1)[0]
        self.assertIn(
            'repo_menu.addAction(self.remotes_action)\n'
            '        repo_menu.addAction(self.branches_action)\n'
            '        repo_menu.addSeparator()\n'
            '        self.profile_menu = repo_menu.addMenu("Profile")\n'
            '        self._rebuild_profile_menu()\n'
            '        repo_menu.addSeparator()\n'
            '        repo_menu.addAction(self.identity_action)\n'
            '        repo_menu.addAction(self.authentication_action)',
            repository_menu,
        )

        toolbar = self.text.split('    def _build_toolbar(self) -> None:', 1)[1].split(
            '    def _rebuild_recent_menu(self) -> None:', 1)[0]
        ordered = [
            'toolbar.addAction(self.open_action)',
            'toolbar.addAction(self.manage_repositories_action)',
            'toolbar.addWidget(spring)',
            'toolbar.addAction(self.refresh_action)',
            'toolbar.addAction(self.fetch_action)',
            'toolbar.addAction(self.pull_action)',
            'toolbar.addAction(self.push_action)',
        ]
        positions = [toolbar.index(marker) for marker in ordered]
        self.assertEqual(positions, sorted(positions))

    def test_024_shortcut_remaps(self) -> None:
        for marker in (
            'self.fetch_action.setShortcut(QKeySequence("Ctrl+F"))',
            'self.push_action.setShortcut(QKeySequence("Ctrl+P"))',
            'self.pull_action.setShortcut(QKeySequence("Ctrl+Shift+P"))',
            'self.stage_action.setShortcut(QKeySequence("Ctrl+S"))',
            'self.stage_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))',
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn('self.fetch_action.setShortcut(QKeySequence("Ctrl+Shift+F"))', self.text)

    def test_close_repository_is_non_destructive_session_action(self) -> None:
        for marker in (
            'QAction("Close Repository", self)',
            'self.close_repository_action.triggered.connect(self.close_repository)',
            'file_menu.addAction(self.close_repository_action)',
            'def close_repository(self) -> None:',
            'self.repository = None',
            'self._rebuild_start_recent()',
            'self._save_preferences()',
        ):
            self.assertIn(marker, self.text)
        method = self.text.split('    def close_repository(self) -> None:', 1)[1].split('    def refresh_repository(self) -> None:', 1)[0]
        for forbidden in ('shutil.rmtree', '.unlink(', 'os.remove(', 'git reset', 'git clean'):
            self.assertNotIn(forbidden, method)

    def test_012_restores_branches_and_remote_authentication_layouts(self) -> None:
        for marker in (
            'row = QHBoxLayout()',
            'QPushButton("Check Status", self)',
            'QPushButton("GitHub CLI Information", self)',
        ):
            self.assertIn(marker, self.text)
        for forbidden in (
            'primary_row = QHBoxLayout()',
            'manage_row = QHBoxLayout()',
            'self.details_button = QPushButton("Details ▸", self)',
            'self.details_widget.setVisible(False)',
        ):
            self.assertNotIn(forbidden, self.text)

    def test_blocking_read_work_uses_background_worker(self) -> None:
        for marker in (
            'class GitWorker(QRunnable)',
            'self.thread_pool = QThreadPool(self)',
            'self._run_background(repo.status, apply)',
            'self._run_background(load_diff, apply_diff',
            'self._run_background(load, apply',
            'self._run_mutation_background("Restore File"',
            'self._run_mutation_background("Revert Commit"',
        ):
            self.assertIn(marker, self.text)

if __name__ == "__main__":
    unittest.main()
