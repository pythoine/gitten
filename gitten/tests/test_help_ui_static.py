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
        self.assertIn('APP_VERSION = "0.1.1"', init_text)
        self.assertNotIn("RELEASE_LABEL", init_text)
        self.assertNotIn("RELEASE_LABEL", self.text)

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
        for label in ('("Python", platform.python_version())', '("PyQt6", PYQT_VERSION_STR)', '("Qt", QT_VERSION_STR)', '("Git executable", git_path)', '("Preferences", str(self.runtime_paths.config_path))'):
            self.assertIn(label, self.text)

    def test_about_family_geometry_and_content(self) -> None:
        for marker in ("dialog.setMinimumWidth(390)", "layout.setContentsMargins(24, 22, 24, 18)", "layout.setSpacing(10)", "112,", "QDialogButtonBox.StandardButton.Ok", "Built on Python"):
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
            'Use File → Clone Repository… to create and open a local copy.',
            'Use Repository → Remotes… to inspect or configure remotes.',
        ):
            self.assertIn(marker, self.text)

    def test_initialize_offers_remote_without_automatic_git_mutation(self) -> None:
        self.assertIn('prompt.setText("Repository initialized successfully.")', self.text)
        self.assertIn('prompt.addButton("Add Remote…", QMessageBox.ButtonRole.AcceptRole)', self.text)
        self.assertNotIn('"push", "--set-upstream"', self.text)


    def test_branch_upstream_ui_contract(self) -> None:
        for marker in (
            'class PublishBranchDialog(QDialog)',
            'class NewBranchDialog(QDialog)',
            '["Branch", "Upstream", "Status"]',
            'QPushButton("Set Upstream…", self)',
            'QPushButton("Remove Upstream", self)',
            'repo.branch_infos()',
            'repo.remote_branches()',
            'GitRepository.first_push_args',
            'self.push_action.triggered.connect(self.push_repository)',
        ):
            self.assertIn(marker, self.text)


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
