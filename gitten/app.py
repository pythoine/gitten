# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, focused PyQt6 desktop client for everyday Git work."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import (
    PYQT_VERSION_STR, QT_VERSION_STR, QCoreApplication, QEvent, QFileSystemWatcher, QObject, QProcess,
    QProcessEnvironment, QRunnable, QThreadPool, QTimer, Qt, QUrl, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import (
    QAction, QActionGroup, QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QKeyEvent, QKeySequence, QPixmap,
    QSyntaxHighlighter, QTextCharFormat,
)
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFontDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gitten import APP_NAME, APP_VERSION
from gitten.git_backend import Change, DiffHunk, GitError, GitRepository, NotGitRepositoryError, Remote
from gitten.github_auth import (
    RemoteAuthTarget, github_cli_path, github_login_args, github_logout_args,
    github_setup_git_args, github_status_args, is_remote_authentication_error,
    parse_github_status, remote_auth_target, sanitize_auth_output,
)
from gitten.runtime_paths import RuntimePaths
from gitten.remote_web import select_remote_web_url
from gitten.repository_registry import ProfileRegistry, RepositoryRecord, RepositoryRegistry
from gitten.repository_relocation import RelocationError, RelocationTransaction

MAX_CONFIG_SIZE = 64 * 1024
MAX_RECENT_REPOSITORIES = 10


_SHORTCUT_TOKEN_RE = re.compile(r"[a-z0-9]+|[^\w\s+]", re.IGNORECASE)
_SHORTCUT_TOKEN_ALIASES = {
    "control": "ctrl",
    "ctrl": "ctrl",
    "ctl": "ctrl",
}


def shortcut_tokens(value):
    """Return comparable shortcut tokens without imposing modifier order."""
    return tuple(
        _SHORTCUT_TOKEN_ALIASES.get(token, token)
        for token in _SHORTCUT_TOKEN_RE.findall(value.casefold())
    )


def shortcut_query_matches(query, shortcut_tokens_value):
    """Match aliases, optional plus signs and reordered shortcut modifiers."""
    query_tokens = shortcut_tokens(query)
    return bool(query_tokens) and all(
        token in shortcut_tokens_value for token in query_tokens
    )


class GitWorkerSignals(QObject):
    result = pyqtSignal(object)
    error = pyqtSignal(object)


class GitWorker(QRunnable):
    """Run one blocking local Git/backend call away from the GUI thread."""
    def __init__(self, function) -> None:
        super().__init__()
        self.function = function
        self.signals = GitWorkerSignals()

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = self.function()
        except Exception as exc:  # GitError and OS/subprocess errors are surfaced on the GUI thread.
            self.signals.error.emit(exc)
        else:
            self.signals.result.emit(result)


class DiffHighlighter(QSyntaxHighlighter):
    """Small palette-aware highlighter for Git unified diff text."""
    def highlightBlock(self, text: str) -> None:  # noqa: N802 - Qt API
        fmt = QTextCharFormat()
        if text.startswith("@@"):
            fmt.setForeground(QColor("#6f42c1"))
            fmt.setFontWeight(600)
        elif text.startswith("+") and not text.startswith("+++"):
            fmt.setForeground(QColor("#22863a"))
        elif text.startswith("-") and not text.startswith("---"):
            fmt.setForeground(QColor("#b31d28"))
        elif text.startswith(("diff --git", "index ", "--- ", "+++ ")):
            fmt.setForeground(QColor("#57606a"))
            fmt.setFontWeight(600)
        else:
            return
        self.setFormat(0, len(text), fmt)


class ClickableLabel(QLabel):
    """A QLabel that exposes one ordinary left-click signal."""

    clicked = pyqtSignal()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


GIT_TERMINOLOGY = (
    ("Everyday", "Git", "The version-control program gitten talks to. Git records checkpoints of a project and can compare or restore them later.", "gitten uses the Git executable installed on your computer."),
    ("Everyday", "Repository (repo)", "A project folder that Git manages. A repository normally contains your ordinary files plus a hidden .git directory holding Git's history and control data.", "Open Repository opens one repo at a time."),
    ("Everyday", "Working tree", "The files and folders you can currently see and edit in the repository. They represent your present working version.", "The Changes view compares this working tree with Git's recorded state."),
    ("Everyday", ".git", "The hidden directory inside a repository where Git stores commits, branches, configuration and its compressed object database. Do not edit it manually.", "gitten never treats .git as an ordinary project file."),
    ("Everyday", "Tracked", "A file Git already knows about because it has been committed or staged before.", "Tracked files appear under Changes when their contents differ from the recorded version."),
    ("Everyday", "Untracked", "A new file that exists in the working tree but has never been added to Git history.", "gitten lists these under Untracked; stage them if they belong in the next commit."),
    ("Everyday", "Modified", "A tracked file whose current contents differ from the version in the latest commit.", "gitten normally lists these under Changes until they are staged."),
    ("Everyday", "Status", "Git's summary of what is staged, modified, untracked or conflicted in the current repository.", "Refresh updates gitten from Git status."),
    ("Changes", "Diff", "A comparison showing exactly what changed between two versions, usually as removed and added lines.", "Select a changed file to inspect its diff before staging or discarding it."),
    ("Changes", "Stage", "Mark a change to be included in the next commit. Staging does not publish anything and does not remove your working file.", "Use Stage or Stage All to prepare the next checkpoint."),
    ("Changes", "Staging area (index)", "Git's prepared list of changes for the next commit. It sits between your working files and committed history.", "The Staged group is the visible form of the staging area."),
    ("Changes", "Unstage", "Remove a change from the staging area while keeping the edited file exactly as it is in your working tree.", "Use Unstage when a file should not be part of the next commit."),
    ("Changes", "Discard / restore", "Replace an uncommitted working change with the version Git already has recorded. This can destroy uncommitted work.", "gitten confirmation-gates discard operations."),
    ("History", "Commit", "A named checkpoint in the repository's local history. A commit records the complete tracked project state through references to Git's stored objects.", "Type a meaningful message and choose Commit Staged."),
    ("History", "Commit message", "The short explanation attached to a commit describing what changed and why.", "Good messages make GitHub history useful to other people and to your future self."),
    ("History", "History", "The ordered chain of commits that led to the current project state.", "The History tab lets you inspect earlier commits and their patches."),
    ("History", "HEAD", "Git's name for the commit or branch you currently have checked out. Think of it as 'where I am now' in history.", "Normally HEAD points to your current branch."),
    ("Branches", "Branch", "A movable name pointing to a line of commits. Branches let you experiment without replacing the stable line of development.", "Repository → Branches… shows local and remote-tracking branches and lets you manage local branches."),
    ("Branches", "main", "A common name for the primary branch of a repository. It is only a convention; repositories can use other names.", "gitten shows whichever branch Git reports as current."),
    ("Branches", "Switch / checkout", "Move the working tree to another branch or commit. Modern Git usually uses 'switch' for branch changes; older documentation often says 'checkout'.", "gitten uses Git's switch command for branch changes."),
    ("Branches", "Merge", "Combine changes from different branches into one history. If Git cannot reconcile overlapping edits automatically, it creates conflicts.", "gitten detects merge state and can inspect conflicts; it does not attempt automatic merge resolution."),
    ("Branches", "Conflict", "A situation where Git cannot safely decide how two competing changes should be combined.", "Conflicted paths appear in Conflicts; Resolve Conflict… can inspect base/ours/theirs while you edit the working file and stage it when resolved."),
    ("Remote", "Remote", "A named connection to another copy of the repository, often hosted on GitHub. A repository can have more than one remote.", "Use Repository → Remotes… to inspect or configure remotes."),
    ("Remote", "origin", "The conventional default name for the remote a repository was cloned from. It is not a special server and can be renamed.", "gitten does not assume origin when Git can resolve the configured upstream itself."),
    ("Remote", "Remote branch", "A branch reference learned from a remote repository, such as origin/main. It represents the last fetched state of that remote branch.", "Repository → Branches… lists remote-tracking branches separately from local branches."),
    ("Remote", "Upstream", "The remote-tracking branch a local branch follows for ordinary pull and push operations.", "Branches… lets you set or remove an upstream explicitly, and Publish Branch can establish one on first push."),
    ("Remote", "Ahead", "Your local branch has commits that its upstream does not yet have.", "Branches… reports the ahead count for tracked local branches."),
    ("Remote", "Behind", "The upstream has commits that your local branch does not yet have.", "Fetch updates this information; Branches… reports the behind count."),
    ("Remote", "Tracking branch", "A local branch with an upstream relationship to a remote-tracking branch.", "gitten shows the upstream and ahead/behind state in Repository → Branches…."),
    ("Remote", "Fetch", "Download information and commits from a remote without changing your current working files.", "Fetch is the safest way to see whether the remote has moved."),
    ("Remote", "Pull", "Bring remote commits into the current branch. It combines a fetch with an integration step.", "gitten currently uses pull --ff-only so it refuses to invent an unexpected merge commit."),
    ("Remote", "Push", "Send your local commits to a remote repository such as GitHub.", "If the current branch has no upstream, Push opens Publish Branch so you can choose the remote and optionally establish tracking."),
    ("Remote", "Clone", "Create a new local repository by copying an existing remote repository and its Git history.", "Use File → Clone Repository… to create and open a local copy."),
    ("Remote", "Fast-forward", "A simple update where your branch can move directly to a newer commit without creating a merge commit.", "gitten's --ff-only pull accepts this simple case and stops on divergent history."),
    ("Everyday", "Git author identity", "The author name and email Git records on commits. This identifies the author of a commit; it does not sign you in to a remote hosting service.", "Repository → Git Author Identity… shows effective values, their sources and lets you manage either scope."),
    ("Everyday", "Remote authentication", "The separate credentials used by a remote host such as GitHub when Git fetches, pulls or pushes. Author name/email is not a remote login.", "Repository → Remote Authentication… provides the supported graphical GitHub sign-in workflow without exposing a shell."),
    ("Everyday", "Global configuration", "Git settings that apply to repositories for the current user unless a repository overrides them.", "Git Author Identity… can save user.name and user.email globally through system Git."),
    ("Everyday", "Repository configuration", "Git settings stored for one repository and taking precedence over matching global values.", "Git Author Identity… can create or remove a repository-local identity override."),
    ("Recovery", "Restore", "Copy a historical file version into the working tree without automatically creating a commit.", "Select a changed file from History and choose Restore File…; review and commit it normally afterward."),
    ("Recovery", "Revert", "Create a new commit that undoes the effect of an older commit while preserving the original history.", "History provides Revert Commit…; this is intentionally different from restoring one file."),
    ("Recovery", "Reset", "Move a branch pointer to another commit. Some reset modes can also rewrite the staging area or working tree and can be destructive.", "gitten deliberately does not expose casual hard-reset controls in the lightweight core."),
    ("Recovery", "Stash", "Temporarily store uncommitted changes so the working tree can be cleaned without committing them.", "Stash support is a planned rather than current gitten feature."),
    ("Recovery", "Tag", "A stable name attached to a specific commit, commonly used to mark releases such as v0.2.0.", "Tags are useful for matching Git history to published source ZIPs and AppImages."),
)


def app_dialog_title(subject: str) -> str:
    return f"{subject} — {APP_NAME} {APP_VERSION}"


def resolve_repository(parent: QWidget, path: str | Path, *, allow_initialise: bool = True) -> tuple[GitRepository | None, bool]:
    """Open an existing repository or offer explicit initialisation of a plain folder."""
    try:
        return GitRepository(path), False
    except NotGitRepositoryError as exc:
        folder = Path(path).expanduser().resolve()
        # Do not offer to overwrite/repair existing Git metadata or initialise an
        # ancestor's broken worktree. Other Git errors are not caught here.
        if (not allow_initialise or not folder.is_dir()
                or any(os.path.lexists(candidate / ".git") for candidate in (folder, *folder.parents))):
            raise
        answer = QMessageBox.question(
            parent,
            app_dialog_title("Repository Folder Invalid"),
            f"The selected folder is not a Git repository.\n\n{exc}\n\n"
            f"Initialise a new Git repository in this folder?\n{folder}\n\n"
            "Existing files will not be changed or committed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None, False
        # Recheck after confirmation: a directory removed/replaced while the
        # prompt was open must not be recreated or have its Git metadata reset.
        if (not folder.is_dir()
                or any(os.path.lexists(candidate / ".git") for candidate in (folder, *folder.parents))):
            raise GitError("The selected folder changed while confirmation was open. Please try again.")
        return GitRepository.init(folder), True


class NewBranchDialog(QDialog):
    def __init__(self, parent: QWidget, start_points: list[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle(app_dialog_title("New Branch"))
        self.setMinimumWidth(480)
        layout = QFormLayout(self)
        self.name_edit = QLineEdit(self)
        layout.addRow("Name:", self.name_edit)
        self.start_combo = QComboBox(self)
        self.start_combo.addItem("Current HEAD", "")
        for value in start_points:
            self.start_combo.addItem(value, value)
        layout.addRow("Start from:", self.start_combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _accept_if_valid(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Enter a branch name.")
            return
        self.accept()

    def values(self) -> tuple[str, str | None]:
        value = self.start_combo.currentData()
        return self.name_edit.text().strip(), str(value) if value else None


class PublishBranchDialog(QDialog):
    def __init__(self, parent: QWidget, local_branch: str, remotes: list[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle(app_dialog_title("Publish Branch"))
        self.setMinimumWidth(500)
        layout = QFormLayout(self)
        local = QLineEdit(self)
        local.setText(local_branch)
        local.setReadOnly(True)
        layout.addRow("Local branch:", local)
        self.remote_combo = QComboBox(self)
        self.remote_combo.addItems(remotes)
        if "origin" in remotes:
            self.remote_combo.setCurrentText("origin")
        layout.addRow("Remote:", self.remote_combo)
        self.remote_branch_edit = QLineEdit(self)
        self.remote_branch_edit.setText(local_branch)
        layout.addRow("Remote branch:", self.remote_branch_edit)
        self.upstream_check = QCheckBox("Set as upstream", self)
        self.upstream_check.setChecked(True)
        layout.addRow("", self.upstream_check)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Push")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _accept_if_valid(self) -> None:
        if not self.remote_combo.currentText().strip():
            QMessageBox.warning(self, self.windowTitle(), "Select a remote.")
            return
        if not self.remote_branch_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Enter a remote branch name.")
            return
        self.accept()

    def values(self) -> tuple[str, str, bool]:
        return (
            self.remote_combo.currentText().strip(),
            self.remote_branch_edit.text().strip(),
            self.upstream_check.isChecked(),
        )


class BranchDialog(QDialog):
    def __init__(self, window: "GittenWindow") -> None:
        super().__init__(window)
        self.window = window
        self.setWindowTitle(app_dialog_title("Branches"))
        self.setMinimumSize(760, 430)
        layout = QVBoxLayout(self)
        self.current_label = QLabel(self)
        layout.addWidget(self.current_label)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Branch", "Upstream", "Status"])
        self.tree.itemDoubleClicked.connect(lambda _item, _column: self.switch_selected())
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.switch_button = QPushButton("Switch", self)
        self.new_button = QPushButton("New…", self)
        self.rename_button = QPushButton("Rename…", self)
        self.delete_button = QPushButton("Delete…", self)
        self.upstream_button = QPushButton("Upstream…", self)
        self.upstream_menu = QMenu(self.upstream_button)
        self.set_upstream_action = self.upstream_menu.addAction("Set Upstream…")
        self.unset_upstream_action = self.upstream_menu.addAction("Remove Upstream")
        self.upstream_button.setMenu(self.upstream_menu)
        for button in (
            self.switch_button,
            self.new_button,
            self.rename_button,
            self.delete_button,
            self.upstream_button,
        ):
            row.addWidget(button)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.close)
        row.addWidget(buttons)
        layout.addLayout(row)
        self.switch_button.clicked.connect(self.switch_selected)
        self.new_button.clicked.connect(self.create_branch)
        self.rename_button.clicked.connect(self.rename_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.set_upstream_action.triggered.connect(self.set_upstream_selected)
        self.unset_upstream_action.triggered.connect(self.unset_upstream_selected)
        self.reload()

    def selected(self) -> tuple[str, object] | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        value = items[0].data(0, Qt.ItemDataRole.UserRole)
        return value if isinstance(value, tuple) and len(value) == 2 else None

    def _update_buttons(self) -> None:
        selected = self.selected()
        kind = selected[0] if selected else ""
        info = selected[1] if selected else None
        is_local = kind == "local"
        is_remote = kind == "remote"
        current = bool(getattr(info, "current", False)) if is_local else False
        upstream = getattr(info, "upstream", None) if is_local else None
        self.switch_button.setEnabled((is_local and not current) or is_remote)
        self.rename_button.setEnabled(is_local)
        self.delete_button.setEnabled(is_local and not current)
        self.upstream_button.setEnabled(is_local or is_remote)
        self.set_upstream_action.setEnabled(is_local or is_remote)
        self.unset_upstream_action.setEnabled(is_local and upstream is not None)

    def reload(self) -> None:
        repo = self.window.repository
        self.tree.clear()
        if repo is None:
            self.current_label.setText("No repository open")
            self._update_buttons()
            return
        current = repo.branch()
        self.current_label.setText(f"Current branch: {current}")
        try:
            local_root = QTreeWidgetItem(["Local", "", ""])
            remote_root = QTreeWidgetItem(["Remote", "", ""])
            self.tree.addTopLevelItem(local_root)
            self.tree.addTopLevelItem(remote_root)
            for info in repo.branch_infos():
                label = f"● {info.name}" if info.current else info.name
                item = QTreeWidgetItem([label, info.upstream or "—", info.status_text])
                item.setData(0, Qt.ItemDataRole.UserRole, ("local", info))
                if info.current:
                    font = item.font(0)
                    font.setBold(True)
                    item.setFont(0, font)
                    self.tree.setCurrentItem(item)
                local_root.addChild(item)
            for remote in repo.remote_branches():
                item = QTreeWidgetItem([remote.name, "", "Remote-tracking branch"])
                item.setData(0, Qt.ItemDataRole.UserRole, ("remote", remote))
                remote_root.addChild(item)
            local_root.setExpanded(True)
            remote_root.setExpanded(True)
            for column in range(3):
                self.tree.resizeColumnToContents(column)
        except GitError as exc:
            self.window.show_git_error(exc)
        self._update_buttons()

    def switch_selected(self) -> None:
        selected = self.selected()
        if selected is None or self.window.repository is None:
            return
        kind, value = selected
        if kind == "local":
            if getattr(value, "current", False):
                return
            try:
                self.window.repository.switch_branch(value.name)
            except GitError as exc:
                self.window.show_git_error(exc)
                self.window.refresh_repository()
                return
        elif kind == "remote":
            name, ok = QInputDialog.getText(
                self,
                app_dialog_title("Create Local Branch"),
                f"Local branch for {value.name}:",
                text=value.branch,
            )
            if not ok or not name.strip():
                return
            try:
                self.window.repository.create_branch(name, value.name)
            except GitError as exc:
                self.window.show_git_error(exc)
                self.window.refresh_repository()
                return
        else:
            return
        self.window.refresh_repository()
        self.reload()

    def create_branch(self) -> None:
        repo = self.window.repository
        if repo is None:
            return
        try:
            start_points = repo.branches() + [branch.name for branch in repo.remote_branches()]
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        dialog = NewBranchDialog(self, start_points)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name, start_point = dialog.values()
        try:
            repo.create_branch(name, start_point)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.window.refresh_repository()
        self.reload()

    def rename_selected(self) -> None:
        selected = self.selected()
        repo = self.window.repository
        if selected is None or repo is None or selected[0] != "local":
            return
        info = selected[1]
        name, ok = QInputDialog.getText(self, app_dialog_title("Rename Branch"), "New name:", text=info.name)
        if not ok or not name.strip() or name.strip() == info.name:
            return
        try:
            repo.rename_branch(info.name, name)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.window.refresh_repository()
        self.reload()

    def delete_selected(self) -> None:
        selected = self.selected()
        repo = self.window.repository
        if selected is None or repo is None or selected[0] != "local":
            return
        info = selected[1]
        if info.current:
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle(app_dialog_title("Delete Branch"))
        prompt.setIcon(QMessageBox.Icon.Warning)
        prompt.setText(f'Delete branch “{info.name}”?')
        prompt.setInformativeText("This deletes the local branch only. Remote branches are not deleted.")
        prompt.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok)
        prompt.button(QMessageBox.StandardButton.Ok).setText("Delete")
        if prompt.exec() != QMessageBox.StandardButton.Ok:
            return
        try:
            repo.delete_branch(info.name)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.window.refresh_repository()
        self.reload()

    def set_upstream_selected(self) -> None:
        selected = self.selected()
        repo = self.window.repository
        if selected is None or repo is None:
            return
        kind, value = selected
        if kind == "local":
            branch = value.name
            try:
                options = [item.name for item in repo.remote_branches()]
            except GitError as exc:
                self.window.show_git_error(exc)
                return
            if not options:
                QMessageBox.information(self, app_dialog_title("Set Upstream"), "No remote branches are available. Fetch or publish a branch first.")
                return
            upstream, ok = QInputDialog.getItem(
                self, app_dialog_title("Set Upstream"), f"Remote branch for “{branch}”:", options, 0, False
            )
            if not ok:
                return
        elif kind == "remote":
            upstream = value.name
            branch, ok = QInputDialog.getItem(
                self, app_dialog_title("Set Upstream"), "Local branch:", repo.branches(), 0, False
            )
            if not ok:
                return
        else:
            return
        try:
            repo.set_upstream(branch, upstream)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.window.refresh_repository()
        self.reload()

    def unset_upstream_selected(self) -> None:
        selected = self.selected()
        repo = self.window.repository
        if selected is None or repo is None or selected[0] != "local":
            return
        info = selected[1]
        if info.upstream is None:
            return
        try:
            repo.unset_upstream(info.name)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.window.refresh_repository()
        self.reload()


class GitTerminologyDialog(QDialog):
    """Searchable, floating plain-language reference for everyday Git terms."""

    def __init__(self, window: "GittenWindow") -> None:
        super().__init__(window)
        self.setWindowTitle(app_dialog_title("Git Terminology"))
        self.setModal(False)
        self.setMinimumSize(680, 430)
        self.resize(760, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        intro = QLabel(
            "Plain-language Git terms for everyday gitten use. "
            "Search by term or meaning, or filter by category.",
            self,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search Git terms…")
        self.category_combo = QComboBox(self)
        self.category_combo.addItems(["All", "Everyday", "Changes", "History", "Branches", "Remote", "Recovery"])
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.category_combo)
        layout.addLayout(filters)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.term_list = QListWidget(split)
        self.term_list.setMinimumWidth(210)
        details = QWidget(split)
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(12, 4, 4, 4)
        self.term_title = QLabel(details)
        title_font = self.term_title.font()
        title_font.setBold(True)
        title_font.setPointSize(title_font.pointSize() + 2)
        self.term_title.setFont(title_font)
        self.term_category = QLabel(details)
        self.term_definition = QLabel(details)
        self.term_definition.setWordWrap(True)
        self.term_definition.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.term_gitten = QLabel(details)
        self.term_gitten.setWordWrap(True)
        self.term_gitten.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        details_layout.addWidget(self.term_title)
        details_layout.addWidget(self.term_category)
        details_layout.addSpacing(6)
        details_layout.addWidget(self.term_definition)
        details_layout.addSpacing(10)
        details_layout.addWidget(self.term_gitten)
        details_layout.addStretch(1)
        split.addWidget(self.term_list)
        split.addWidget(details)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        self.search_edit.textChanged.connect(self._refresh_terms)
        self.category_combo.currentTextChanged.connect(self._refresh_terms)
        self.term_list.currentRowChanged.connect(self._show_current_term)
        self._refresh_terms()

    def _matches(self, entry: tuple[str, str, str, str], query: str, category: str) -> bool:
        entry_category, term, definition, gitten = entry
        if category != "All" and entry_category != category:
            return False
        if not query:
            return True
        haystack = " ".join((entry_category, term, definition, gitten)).casefold()
        return query in haystack

    def _refresh_terms(self) -> None:
        query = self.search_edit.text().strip().casefold()
        category = self.category_combo.currentText()
        self.term_list.clear()
        for entry in GIT_TERMINOLOGY:
            if not self._matches(entry, query, category):
                continue
            item = QListWidgetItem(entry[1], self.term_list)
            item.setData(Qt.ItemDataRole.UserRole, entry)
        if self.term_list.count():
            self.term_list.setCurrentRow(0)
        else:
            self.term_title.setText("No matching terms")
            self.term_category.clear()
            self.term_definition.setText("Try a broader search or choose All categories.")
            self.term_gitten.clear()

    def _show_current_term(self, row: int) -> None:
        item = self.term_list.item(row) if row >= 0 else None
        entry = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not entry:
            return
        category, term, definition, gitten = entry
        self.term_title.setText(term)
        self.term_category.setText(category)
        self.term_definition.setText(definition)
        self.term_gitten.setText(f"<b>In gitten:</b> {gitten}")


class CloneRepositoryDialog(QDialog):
    def __init__(self, parent: QWidget, start_directory: Path) -> None:
        super().__init__(parent)
        self.setWindowTitle(app_dialog_title("Clone Repository"))
        self.setMinimumWidth(620)
        layout = QFormLayout(self)
        self.start_directory = start_directory.expanduser().resolve()
        self.repository_edit = QLineEdit(self)
        self.repository_edit.setPlaceholderText("https://example/repository.git")
        self.repository_edit.editingFinished.connect(self._suggest_destination)
        layout.addRow("Repository:", self.repository_edit)

        destination_row = QWidget(self)
        destination_layout = QHBoxLayout(destination_row)
        destination_layout.setContentsMargins(0, 0, 0, 0)
        self.destination_edit = QLineEdit(destination_row)
        self.destination_edit.setText(str(self.start_directory))
        browse = QPushButton("Browse…", destination_row)
        browse.clicked.connect(self._browse_destination)
        destination_layout.addWidget(self.destination_edit, 1)
        destination_layout.addWidget(browse)
        layout.addRow("Destination:", destination_row)

        self.auth_button = QPushButton("Authenticate GitHub…", self)
        self.auth_button.clicked.connect(self._authenticate_github)
        layout.addRow("Private GitHub repository:", self.auth_button)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok,
            self,
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Clone")
        self.buttons.accepted.connect(self._accept_if_valid)
        self.buttons.rejected.connect(self.reject)
        layout.addRow(self.buttons)

    @staticmethod
    def _suggest_name(repository: str) -> str:
        value = repository.strip().rstrip("/")
        if not value:
            return ""
        tail = value.rsplit("/", 1)[-1]
        if ":" in tail and "/" not in value:
            tail = tail.rsplit(":", 1)[-1]
        if value.startswith("git@") and ":" in value:
            tail = value.rsplit(":", 1)[-1].rsplit("/", 1)[-1]
        return tail[:-4] if tail.endswith(".git") else tail

    def _suggest_destination(self) -> None:
        current = Path(self.destination_edit.text().strip() or str(self.start_directory)).expanduser()
        if current.resolve() != self.start_directory:
            return
        name = self._suggest_name(self.repository_edit.text())
        if name:
            self.destination_edit.setText(str(self.start_directory / name))

    def _browse_destination(self) -> None:
        current = Path(self.destination_edit.text().strip() or str(Path.home())).expanduser()
        start = current if current.is_dir() else current.parent
        selected = QFileDialog.getExistingDirectory(self, app_dialog_title("Clone Destination"), str(start))
        if not selected:
            return
        name = self._suggest_name(self.repository_edit.text())
        self.destination_edit.setText(str(Path(selected) / name) if name else selected)

    def _authenticate_github(self) -> None:
        url = self.repository_edit.text().strip()
        target = remote_auth_target(url)
        if target is None or not target.supports_gui_auth:
            QMessageBox.information(
                self, app_dialog_title("Remote Authentication"),
                "Enter a GitHub repository URL before opening GitHub authentication.",
            )
            return
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, "show_remote_authentication"):
            parent.show_remote_authentication(remote_url=url)

    def _accept_if_valid(self) -> None:
        if not self.repository_edit.text().strip():
            QMessageBox.warning(self, app_dialog_title("Clone Repository"), "Enter a repository to clone.")
            return
        if not self.destination_edit.text().strip():
            QMessageBox.warning(self, app_dialog_title("Clone Repository"), "Choose a destination path.")
            return
        self.accept()

    def values(self) -> tuple[str, Path]:
        return self.repository_edit.text().strip(), Path(self.destination_edit.text().strip()).expanduser().resolve()


class RemoteEditDialog(QDialog):
    def __init__(self, parent: QWidget, *, remote: Remote | None = None) -> None:
        super().__init__(parent)
        editing = remote is not None
        self.setWindowTitle(app_dialog_title("Edit Remote" if editing else "Add Remote"))
        self.setMinimumWidth(560)
        layout = QFormLayout(self)
        self.name_edit = QLineEdit(self)
        self.name_edit.setText(remote.name if remote else "")
        self.name_edit.setReadOnly(editing)
        self.url_edit = QLineEdit(self)
        self.url_edit.setText(remote.fetch_url if remote else "https://github.com/")
        layout.addRow("Name:", self.name_edit)
        layout.addRow("URL:", self.url_edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Save" if editing else "Add")
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _accept_if_valid(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Enter a remote name.")
            return
        if not self.url_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Enter a remote URL.")
            return
        self.accept()

    def values(self) -> tuple[str, str]:
        return self.name_edit.text().strip(), self.url_edit.text().strip()


class RemotesDialog(QDialog):
    def __init__(self, window: "GittenWindow") -> None:
        super().__init__(window)
        self.window = window
        self.setWindowTitle(app_dialog_title("Remotes"))
        self.setMinimumSize(720, 360)
        layout = QVBoxLayout(self)
        self.remote_tree = QTreeWidget(self)
        self.remote_tree.setHeaderLabels(["Name", "Fetch URL", "Push URL"])
        self.remote_tree.setRootIsDecorated(False)
        self.remote_tree.itemSelectionChanged.connect(self._update_buttons)
        self.remote_tree.itemDoubleClicked.connect(lambda _item, _column: self.edit_selected())
        layout.addWidget(self.remote_tree)

        row = QHBoxLayout()
        self.add_button = QPushButton("Add…", self)
        self.edit_button = QPushButton("Edit…", self)
        self.remove_button = QPushButton("Remove", self)
        self.add_button.clicked.connect(self.add_remote)
        self.edit_button.clicked.connect(self.edit_selected)
        self.remove_button.clicked.connect(self.remove_selected)
        row.addWidget(self.add_button)
        row.addWidget(self.edit_button)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.close)
        row.addWidget(buttons)
        layout.addLayout(row)
        self.reload()

    def selected_remote(self) -> Remote | None:
        items = self.remote_tree.selectedItems()
        return items[0].data(0, Qt.ItemDataRole.UserRole) if items else None

    def _update_buttons(self) -> None:
        selected = self.selected_remote() is not None
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)

    def reload(self) -> None:
        self.remote_tree.clear()
        repo = self.window.repository
        if repo is None:
            self.add_button.setEnabled(False)
            self._update_buttons()
            return
        self.add_button.setEnabled(True)
        try:
            remotes = repo.remotes()
        except GitError as exc:
            self.window.show_git_error(exc)
            remotes = []
        for remote in remotes:
            item = QTreeWidgetItem([remote.name, remote.fetch_url, remote.push_url])
            item.setData(0, Qt.ItemDataRole.UserRole, remote)
            self.remote_tree.addTopLevelItem(item)
        self.remote_tree.resizeColumnToContents(0)
        self._update_buttons()

    def add_remote(self) -> None:
        repo = self.window.repository
        if repo is None:
            return
        dialog = RemoteEditDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name, url = dialog.values()
        try:
            repo.add_remote(name, url)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.reload()
        self.window._update_repository_state()

    def edit_selected(self) -> None:
        repo = self.window.repository
        remote = self.selected_remote()
        if repo is None or remote is None:
            return
        dialog = RemoteEditDialog(self, remote=remote)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        _name, url = dialog.values()
        try:
            repo.set_remote_url(remote.name, url)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.reload()
        self.window._update_repository_state()

    def remove_selected(self) -> None:
        repo = self.window.repository
        remote = self.selected_remote()
        if repo is None or remote is None:
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle(app_dialog_title("Remove Remote"))
        prompt.setIcon(QMessageBox.Icon.Warning)
        prompt.setText(f'Remove remote “{remote.name}”?')
        prompt.setInformativeText(
            "This removes the remote configuration from this repository. "
            "It does not delete the remote repository."
        )
        prompt.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        remove = prompt.addButton("Remove", QMessageBox.ButtonRole.DestructiveRole)
        prompt.exec()
        if prompt.clickedButton() is not remove:
            return
        try:
            repo.remove_remote(remote.name)
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.reload()
        self.window._update_repository_state()


class GitIdentityDialog(QDialog):
    def __init__(self, window: "GittenWindow") -> None:
        super().__init__(window)
        self.window = window
        self.repo = window.repository
        self.setWindowTitle(app_dialog_title("Git Author Identity"))
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        intro = QLabel("Manage the author identity recorded by system Git on commits. This is separate from remote authentication.", self)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        current_heading = QLabel("Current identity", self)
        current_font = current_heading.font(); current_font.setBold(True); current_heading.setFont(current_font)
        layout.addWidget(current_heading)
        effective = QFormLayout()
        self.effective_name = QLabel(self)
        self.effective_email = QLabel(self)
        self.name_source = QLabel(self)
        self.email_source = QLabel(self)
        for label in (self.effective_name, self.effective_email, self.name_source, self.email_source):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
        effective.addRow("Effective name:", self.effective_name)
        effective.addRow("Effective email:", self.effective_email)
        effective.addRow("Name source:", self.name_source)
        effective.addRow("Email source:", self.email_source)
        layout.addLayout(effective)
        change_heading = QLabel("Change identity", self)
        change_font = change_heading.font(); change_font.setBold(True); change_heading.setFont(change_font)
        layout.addWidget(change_heading)
        form = QFormLayout()
        self.scope = QComboBox(self)
        self.scope.addItem("This repository", "local")
        self.scope.addItem("Global user identity", "global")
        self.name_edit = QLineEdit(self)
        self.email_edit = QLineEdit(self)
        self.scope.currentIndexChanged.connect(self._scope_changed)
        form.addRow("Configure:", self.scope)
        form.addRow("Name:", self.name_edit)
        form.addRow("Email:", self.email_edit)
        layout.addLayout(form)
        buttons_row = QHBoxLayout()
        self.use_global = QPushButton("Remove Repository Override", self)
        self.reload_button = QPushButton("Reload", self)
        buttons_row.addWidget(self.use_global)
        buttons_row.addWidget(self.reload_button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.use_global.clicked.connect(self._clear_local)
        self.reload_button.clicked.connect(self.reload)
        self.reload()

    def reload(self) -> None:
        if self.repo is None:
            return
        try:
            identity = self.repo.identity()
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self._identity = identity
        self.effective_name.setText(identity.name or "Not configured")
        self.effective_email.setText(identity.email or "Not configured")
        self.name_source.setText(identity.name_source or "—")
        self.email_source.setText(identity.email_source or "—")
        self.use_global.setEnabled(bool(identity.local_name or identity.local_email))
        self._scope_changed()

    def _scope_changed(self) -> None:
        identity = getattr(self, "_identity", None)
        if identity is None:
            return
        scope = self.scope.currentData()
        if scope == "global":
            self.name_edit.setText(identity.global_name)
            self.email_edit.setText(identity.global_email)
        else:
            self.name_edit.setText(identity.local_name or identity.name)
            self.email_edit.setText(identity.local_email or identity.email)

    def _save(self) -> None:
        if self.repo is None:
            return
        try:
            self.repo.set_identity(self.name_edit.text(), self.email_edit.text(), scope=str(self.scope.currentData()))
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.accept()

    def _clear_local(self) -> None:
        if self.repo is None:
            return
        try:
            self.repo.clear_local_identity()
        except GitError as exc:
            self.window.show_git_error(exc)
            return
        self.reload()


class RemoteAuthenticationDialog(QDialog):
    """Graphical GitHub authentication backed by GitHub CLI, never by stored Gitten secrets."""
    def __init__(
        self,
        window: "GittenWindow",
        *,
        preferred_remote: str = "",
        remote_url: str = "",
    ) -> None:
        super().__init__(window)
        self.window = window
        self.repo = window.repository
        self.direct_url = remote_url.strip()
        self._remotes: list[Remote] = []
        self.target: RemoteAuthTarget | None = None
        self.authenticated = False
        self.login = ""
        self._operation = ""
        self._captured_output = ""
        self.gh_path = github_cli_path()

        self.setWindowTitle(app_dialog_title("Remote Authentication"))
        self.setMinimumWidth(650)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Remote authentication is separate from Git author identity. "
            "For GitHub remotes, gitten can drive GitHub CLI's browser sign-in without exposing a shell or storing your token itself.",
            self,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.remote_combo = QComboBox(self)
        self.remote_combo.currentIndexChanged.connect(self._remote_changed)
        self.remote_value = QLabel(self)
        self.host_value = QLabel(self)
        self.protocol_value = QLabel(self)
        self.provider_value = QLabel(self)
        self.cli_value = QLabel(self)
        self.status_value = QLabel(self)
        self.account_value = QLabel(self)
        for label in (
            self.remote_value, self.host_value, self.protocol_value, self.provider_value,
            self.cli_value, self.status_value, self.account_value,
        ):
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if self.direct_url:
            form.addRow("Remote URL:", self.remote_value)
        else:
            form.addRow("Remote:", self.remote_combo)
            form.addRow("Remote URL:", self.remote_value)
        form.addRow("Host:", self.host_value)
        form.addRow("Protocol:", self.protocol_value)
        form.addRow("Provider:", self.provider_value)
        form.addRow("GitHub CLI:", self.cli_value)
        form.addRow("Status:", self.status_value)
        form.addRow("Account:", self.account_value)
        layout.addLayout(form)

        activity_label = QLabel("Authentication activity:", self)
        layout.addWidget(activity_label)
        self.activity = QPlainTextEdit(self)
        self.activity.setReadOnly(True)
        self.activity.setMaximumBlockCount(500)
        self.activity.setMinimumHeight(150)
        self.activity.setPlaceholderText("GitHub CLI status and browser-authentication messages appear here. Tokens are never requested or displayed by gitten.")
        layout.addWidget(self.activity)

        actions = QHBoxLayout()
        self.check_button = QPushButton("Check Status", self)
        self.sign_in_button = QPushButton("Sign in with Browser", self)
        self.sign_out_button = QPushButton("Sign Out…", self)
        self.install_button = QPushButton("GitHub CLI Information", self)
        actions.addWidget(self.check_button)
        actions.addWidget(self.sign_in_button)
        actions.addWidget(self.sign_out_button)
        actions.addWidget(self.install_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)

        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read_process_output)
        self.process.readyReadStandardError.connect(self._read_process_output)
        self.process.finished.connect(self._process_finished)
        self.process.errorOccurred.connect(self._process_error)
        self.check_button.clicked.connect(self.check_status)
        self.sign_in_button.clicked.connect(self.sign_in)
        self.sign_out_button.clicked.connect(self.sign_out)
        self.install_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://cli.github.com/"))
        )

        self._load_remotes(preferred_remote)

    def _load_remotes(self, preferred_remote: str) -> None:
        if self.direct_url:
            self.remote_value.setText(self.direct_url)
            self._apply_target(remote_auth_target(self.direct_url))
            return
        self.remote_combo.blockSignals(True)
        self.remote_combo.clear()
        try:
            self._remotes = self.repo.remotes() if self.repo is not None else []
        except GitError as exc:
            self._remotes = []
            self.activity.setPlainText(str(exc))
        for remote in self._remotes:
            self.remote_combo.addItem(remote.name)
        if preferred_remote:
            index = self.remote_combo.findText(preferred_remote)
            if index >= 0:
                self.remote_combo.setCurrentIndex(index)
        self.remote_combo.blockSignals(False)
        self._remote_changed()

    def _remote_changed(self, _index: int = -1) -> None:
        index = self.remote_combo.currentIndex()
        if not (0 <= index < len(self._remotes)):
            self.remote_value.setText("No configured remote")
            self._apply_target(None)
            return
        remote = self._remotes[index]
        url = remote.push_url or remote.fetch_url
        self.remote_value.setText(url)
        self._apply_target(remote_auth_target(url))

    def _apply_target(self, target: RemoteAuthTarget | None) -> None:
        self.target = target
        self.authenticated = False
        self.login = ""
        if target is None:
            self.host_value.setText("—")
            self.protocol_value.setText("—")
            self.provider_value.setText("—")
            self.status_value.setText("No network remote selected")
            self.account_value.setText("—")
        else:
            self.host_value.setText(target.host)
            self.protocol_value.setText(target.protocol.upper())
            self.provider_value.setText(target.provider)
            self.status_value.setText("Not checked")
            self.account_value.setText("—")
        self.cli_value.setText(self.gh_path or "Not found on PATH")
        supported = bool(target and target.supports_gui_auth and self.gh_path)
        self.check_button.setEnabled(supported and self.process.state() == QProcess.ProcessState.NotRunning)
        self.sign_in_button.setEnabled(supported and self.process.state() == QProcess.ProcessState.NotRunning)
        self.sign_out_button.setEnabled(False)
        self.install_button.setVisible(not bool(self.gh_path))
        if target is not None and not target.supports_gui_auth:
            self.status_value.setText("No built-in graphical authentication provider for this host")
        elif target is not None and target.supports_gui_auth and not self.gh_path:
            self.status_value.setText("GitHub CLI is required for browser sign-in")
        if supported:
            self.check_status()

    def _set_busy(self, busy: bool) -> None:
        supported = bool(self.target and self.target.supports_gui_auth and self.gh_path)
        self.remote_combo.setEnabled(not busy and not bool(self.direct_url))
        self.check_button.setEnabled(supported and not busy)
        self.sign_in_button.setEnabled(supported and not busy)
        self.sign_out_button.setEnabled(supported and not busy and self.authenticated)

    def _start(self, operation: str, args: list[str], message: str) -> None:
        if not self.gh_path or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self._operation = operation
        self._captured_output = ""
        self.activity.clear()
        self.status_value.setText(message)
        self._set_busy(True)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GH_PROMPT_DISABLED", "1")
        env.insert("GH_SPINNER_DISABLED", "1")
        env.insert("NO_COLOR", "1")
        self.process.setProcessEnvironment(env)
        self.process.setProgram(self.gh_path)
        self.process.setArguments(args)
        self.process.start()

    def check_status(self) -> None:
        if self.target is None or not self.target.supports_gui_auth:
            return
        self._start("status", github_status_args(self.target.host), "Checking GitHub authentication…")

    def sign_in(self) -> None:
        if self.target is None or not self.target.supports_gui_auth:
            return
        self._start(
            "login",
            github_login_args(self.target.host, self.target.protocol),
            "Browser authentication in progress… Follow the GitHub page opened by GitHub CLI.",
        )

    def sign_out(self) -> None:
        if self.target is None or not self.authenticated:
            return
        answer = QMessageBox.question(
            self,
            app_dialog_title("Sign Out of GitHub"),
            f"Sign out {self.login or 'the active account'} from {self.target.host}?\n\n"
            "GitHub CLI owns the stored credential; gitten does not keep a copy.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start(
            "logout",
            github_logout_args(self.target.host, self.login),
            "Signing out…",
        )

    def _read_process_output(self) -> None:
        stdout = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        stderr = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        raw = stdout + stderr
        if not raw:
            return
        self._captured_output += raw
        safe = sanitize_auth_output(raw)
        if safe:
            self.activity.appendPlainText(safe)

    def _process_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._read_process_output()
        operation = self._operation
        self._operation = ""
        target = self.target
        if operation == "status":
            result = parse_github_status(self._captured_output, exit_code)
            self.authenticated = result.authenticated
            self.login = result.login
            if result.authenticated:
                self.status_value.setText("Authenticated")
                self.account_value.setText(result.login or "Active GitHub account")
                if result.protocol:
                    self.protocol_value.setText(result.protocol.upper())
            else:
                self.status_value.setText("Not authenticated")
                self.account_value.setText("—")
            self._set_busy(False)
            return
        if operation == "login":
            if exit_code == 0 and target is not None:
                self._start(
                    "setup",
                    github_setup_git_args(target.host),
                    "Browser sign-in completed. Configuring system Git to use GitHub CLI credentials…",
                )
            else:
                self.status_value.setText("Authentication failed or was cancelled")
                self._set_busy(False)
            return
        if operation == "setup":
            if exit_code == 0 and target is not None:
                self.status_value.setText("Git credential helper configured")
                self._start("status", github_status_args(target.host), "Verifying authentication…")
            else:
                self.status_value.setText("Signed in, but Git credential setup failed")
                self._set_busy(False)
            return
        if operation == "logout":
            if exit_code == 0 and target is not None:
                self.authenticated = False
                self.login = ""
                self._start("status", github_status_args(target.host), "Checking signed-out state…")
            else:
                self.status_value.setText("Sign-out failed")
                self._set_busy(False)
            return
        self._set_busy(False)

    def _process_error(self, _error: QProcess.ProcessError) -> None:
        self.status_value.setText("GitHub CLI process could not be started")
        self._set_busy(False)


class ConflictDialog(QDialog):
    def __init__(self, window: "GittenWindow", change: Change) -> None:
        super().__init__(window)
        self.window = window
        self.repo = window.repository
        self.change = change
        self.setWindowTitle(app_dialog_title("Resolve Conflict"))
        self.resize(820, 620)
        layout = QVBoxLayout(self)
        heading = QLabel(f"Conflict — {change.path}", self)
        font = heading.font(); font.setBold(True); heading.setFont(font)
        layout.addWidget(heading)
        help_text = QLabel(
            "Inspect Git's base/ours/theirs versions, edit the working file in your normal editor, "
            "then stage it to mark the path resolved. gitten does not merge the content automatically.", self,
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        steps = QLabel("1  Inspect versions   →   2  Edit the Working File   →   3  Stage as Resolved", self)
        steps_font = steps.font(); steps_font.setBold(True); steps.setFont(steps_font)
        layout.addWidget(steps)
        self.tabs = QTabWidget(self)
        try:
            stages = self.repo.conflict_stages(change.path) if self.repo else None
        except GitError as exc:
            stages = None
            window.show_git_error(exc)
        values = (
            ("Base", stages.base if stages else None),
            ("Ours", stages.ours if stages else None),
            ("Theirs", stages.theirs if stages else None),
        )
        for name, text in values:
            view = QPlainTextEdit(self.tabs); view.setReadOnly(True); view.setLineWrapMode(window._display_line_wrap_mode())
            view.setFont(window._display_font())
            view.setPlainText(text if text is not None else "This stage is not available for this conflict.")
            self.tabs.addTab(view, name)
        working = QPlainTextEdit(self.tabs); working.setReadOnly(True); working.setLineWrapMode(window._display_line_wrap_mode())
        working.setFont(window._display_font())
        path = self.repo.root / change.path if self.repo else Path(change.path)
        try:
            working.setPlainText(path.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            working.setPlainText(str(exc))
        self.tabs.addTab(working, "Working File")
        layout.addWidget(self.tabs, 1)
        state = self.repo.operation_state() if self.repo else None
        self.state_label = QLabel(f"Repository operation: {state or 'none'}", self)
        layout.addWidget(self.state_label)
        row = QHBoxLayout()
        open_button = QPushButton("Open File", self)
        resolved_button = QPushButton("Stage as Resolved", self)
        continue_button = QPushButton("Continue", self)
        abort_button = QPushButton("Abort Operation…", self)
        close_button = QPushButton("Close", self)
        continue_button.setEnabled(state is not None)
        abort_button.setEnabled(state is not None)
        row.addWidget(open_button); row.addWidget(resolved_button); row.addStretch(1)
        row.addWidget(continue_button); row.addWidget(abort_button); row.addWidget(close_button)
        layout.addLayout(row)
        open_button.clicked.connect(window._open_selected_file)
        resolved_button.clicked.connect(self._stage_resolved)
        continue_button.clicked.connect(self._continue)
        abort_button.clicked.connect(self._abort)
        close_button.clicked.connect(self.accept)

    def _stage_resolved(self) -> None:
        if self.repo is None:
            return
        try:
            self.repo.stage(self.change.path)
        except GitError as exc:
            self.window.show_git_error(exc); return
        self.window.refresh_repository(); self.accept()

    def _continue(self) -> None:
        if self.repo is None:
            return
        try:
            self.repo.continue_operation()
        except GitError as exc:
            self.window.show_git_error(exc); return
        self.window.refresh_repository(); self.accept()

    def _abort(self) -> None:
        if self.repo is None:
            return
        answer = QMessageBox.warning(
            self, app_dialog_title("Abort Git Operation"),
            "Abort the current Git operation and return the repository to its pre-operation state?",
            QMessageBox.StandardButton.Abort | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Abort:
            return
        try:
            self.repo.abort_operation()
        except GitError as exc:
            self.window.show_git_error(exc); return
        self.window.refresh_repository(); self.accept()


class RepositoriesDialog(QDialog):
    """Manage registered repositories; initialise a plain folder only on explicit confirmation."""

    REPOSITORY_ID_ROLE = Qt.ItemDataRole.UserRole
    registry_changed = pyqtSignal()

    def __init__(self, registry: RepositoryRegistry, parent: QWidget | None = None,
                 *, profiles: ProfileRegistry | None = None) -> None:
        super().__init__(parent)
        self.registry = registry
        self.profiles = profiles if profiles is not None else ProfileRegistry()
        self.profile_id = self.profiles.active_profile_id
        self.selected_repository_id: str | None = None
        profile = self.profiles.get(self.profile_id)
        self.setWindowTitle(app_dialog_title(
            f"Manage Repositories — {profile.name}" if profile else "Manage Repositories"
        ))
        self.setWindowIcon(parent.windowIcon() if parent is not None else QIcon())
        self.setMinimumSize(720, 430)

        root = QVBoxLayout(self)
        description = QLabel(
            "Registered Repositories are a persistent, named list. gitten opens only "
            "the Repository you choose; inactive registrations are not scanned or watched.",
            self,
        )
        description.setWordWrap(True)
        root.addWidget(description)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search repositories…")
        self.search_edit.textChanged.connect(lambda _text: self._populate(self._selected_id()))
        root.addWidget(self.search_edit)

        self.repository_list = QListWidget(self)
        self.repository_list.itemDoubleClicked.connect(lambda _item: self._accept_selected())
        self.repository_list.itemSelectionChanged.connect(self._update_buttons)
        root.addWidget(self.repository_list, 1)

        actions = QHBoxLayout()
        self.add_button = QPushButton("Register Repository…", self)
        self.manage_button = QPushButton("Manage Repository", self)
        self.manage_menu = QMenu(self.manage_button)
        self.rename_action = self.manage_menu.addAction("Rename Label…")
        self.relink_action = self.manage_menu.addAction("Relink Folder…")
        self.manage_menu.addSeparator()
        self.relocate_action = self.manage_menu.addAction("Relocate Folder…")
        self.manage_menu.addSeparator()
        if self.profile_id:
            self.add_to_profile_action = self.manage_menu.addAction("Add to Profile…")
            self.add_to_profile_action.triggered.connect(self._add_registered)
        self.remove_action = self.manage_menu.addAction(
            "Remove from Profile" if self.profile_id else "Remove from gitten"
        )
        self.manage_button.setMenu(self.manage_menu)
        actions.addWidget(self.add_button)
        actions.addWidget(self.manage_button)
        actions.addStretch(1)

        self.add_button.clicked.connect(self._add_folder)
        self.rename_action.triggered.connect(self._rename_selected)
        self.relink_action.triggered.connect(self._relink_selected)
        self.relocate_action.triggered.connect(self._relocate_selected)
        self.remove_action.triggered.connect(self._remove_selected)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Close,
            self,
        )
        open_button = self.buttons.button(QDialogButtonBox.StandardButton.Open)
        if open_button is not None:
            open_button.setText("Open Repository")
        self.buttons.accepted.connect(self._accept_selected)
        self.buttons.rejected.connect(self.reject)
        actions.addWidget(self.buttons)
        root.addLayout(actions)
        self._populate(self.registry.active_repository_id)

    def _project_text(self, repository: RepositoryRecord) -> str:
        active = "  [Active]" if repository.repository_id == self.registry.active_repository_id else ""
        unavailable = "  [Folder unavailable]" if not repository.folder.is_dir() else ""
        return f"{repository.name}{active}{unavailable}\n{repository.folder}"

    def _populate(self, selected_id: str | None = None) -> None:
        self.repository_list.clear()
        selected_item: QListWidgetItem | None = None
        query = self.search_edit.text().strip().casefold()
        for repository in self.profiles.scoped_repositories(self.registry):
            if query and query not in f"{repository.name}\n{repository.folder}".casefold():
                continue
            item = QListWidgetItem(self._project_text(repository))
            item.setData(self.REPOSITORY_ID_ROLE, repository.repository_id)
            item.setToolTip(str(repository.folder))
            self.repository_list.addItem(item)
            if repository.repository_id == selected_id:
                selected_item = item
        if selected_item is not None:
            self.repository_list.setCurrentItem(selected_item)
        elif self.repository_list.count():
            self.repository_list.setCurrentRow(0)
        self._update_buttons()

    def _selected_id(self) -> str | None:
        item = self.repository_list.currentItem()
        return str(item.data(self.REPOSITORY_ID_ROLE)) if item is not None else None

    def _selected_repository(self) -> RepositoryRecord | None:
        repository_id = self._selected_id()
        return (self.registry.get(repository_id)
                if repository_id and self.profiles.contains(repository_id, self.profile_id) else None)

    def _update_buttons(self) -> None:
        repository = self._selected_repository()
        selected = repository is not None
        active = selected and repository.repository_id == self.registry.active_repository_id
        self.manage_button.setEnabled(selected or bool(self.profile_id))
        self.rename_action.setEnabled(selected)
        self.relink_action.setEnabled(selected and not active)
        self.relocate_action.setEnabled(selected and repository.folder.is_dir()
                                        and isinstance(self.parentWidget(), GittenWindow)
                                        and not self.parentWidget()._git_busy())
        self.remove_action.setEnabled(selected and (bool(self.profile_id) or not active))
        open_button = self.buttons.button(QDialogButtonBox.StandardButton.Open)
        if open_button is not None:
            open_button.setEnabled(selected and repository.folder.is_dir())

    def _choose_git_repository(self, title: str, start: Path, *, allow_initialise: bool = True) -> Path | None:
        selected = QFileDialog.getExistingDirectory(self, title, str(start))
        if not selected:
            return None
        try:
            repo, _initialised = resolve_repository(self, selected, allow_initialise=allow_initialise)
            return repo.root if repo is not None else None
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            QMessageBox.warning(
                self,
                app_dialog_title("Repository Folder Invalid"),
                f"Choose a folder inside an existing Git repository.\n\n{exc}",
            )
            return None

    def _add_folder(self) -> None:
        start = Path.home()
        current = self._selected_repository()
        if current is not None:
            start = current.folder.parent
        folder = self._choose_git_repository("Add Existing Repository Folder", start)
        if folder is None:
            return
        existing = self.registry.find_folder(folder)
        if existing is not None:
            self._include_registration(existing)
            return
        name, accepted = QInputDialog.getText(
            self,
            app_dialog_title("Repository Name"),
            "Repository label:",
            text=folder.name or "Repository",
        )
        if not accepted or not name.strip():
            return
        repository = self.registry.add_folder(folder, name)
        self._include_registration(repository, newly_registered=True)

    def _include_registration(self, repository: RepositoryRecord, *, newly_registered: bool = False) -> None:
        changed = self.profiles.set_membership(self.profile_id, repository.repository_id, True)
        if newly_registered or changed:
            self.registry_changed.emit()
        if self.profile_id:
            self.search_edit.clear()
        self._populate(repository.repository_id)

    def _add_registered(self) -> None:
        candidates = [record for record in self.registry.ordered_repositories()
                      if not self.profiles.contains(record.repository_id, self.profile_id)]
        if not candidates:
            QMessageBox.information(self, app_dialog_title("Add to Profile"),
                                    "All registered repositories already belong to this profile.")
            return
        labels = [f"{record.name} — {record.folder}" for record in candidates]
        label, accepted = QInputDialog.getItem(
            self, app_dialog_title("Add to Profile"),
            "Repository:", labels, 0, False,
        )
        if accepted and label in labels:
            self._include_registration(candidates[labels.index(label)])

    def _rename_selected(self) -> None:
        repository = self._selected_repository()
        if repository is None:
            return
        name, accepted = QInputDialog.getText(
            self,
            app_dialog_title("Rename Repository Label"),
            "Repository label:",
            text=repository.name,
        )
        if accepted and self.registry.rename(repository.repository_id, name):
            self._populate(repository.repository_id)
            self.registry_changed.emit()

    def _relink_selected(self) -> None:
        repository = self._selected_repository()
        if repository is None or repository.repository_id == self.registry.active_repository_id:
            return
        folder = self._choose_git_repository("Relink Repository Folder", repository.folder.parent, allow_initialise=False)
        if folder is None:
            return
        if not self.registry.relink(repository.repository_id, folder):
            QMessageBox.warning(
                self,
                app_dialog_title("Folder Already Registered"),
                "That Git repository is already registered.",
            )
            return
        self._populate(repository.repository_id)
        self.registry_changed.emit()

    def _relocate_selected(self) -> None:
        repository = self._selected_repository()
        window = self.parentWidget()
        if repository is None or not isinstance(window, GittenWindow) or window._git_busy():
            return
        if not window._resolve_relocation_recovery(self):
            return
        parent = QFileDialog.getExistingDirectory(
            self, app_dialog_title("Choose Destination Parent"), str(repository.folder.parent)
        )
        if not parent:
            return
        try:
            destination = Path(parent).resolve(strict=True) / repository.folder.name
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(self, app_dialog_title("Relocate Folder"), str(exc))
            return
        answer = QMessageBox.question(
            self, app_dialog_title("Relocate Folder"),
            f"Move the entire repository?\n\nFrom: {repository.folder}\nTo: {destination}\n\n"
            "Git history, staged and uncommitted changes, and other files will move with it. "
            "Close other gitten instances, editors, terminals and Git processes using this repository first. "
            "A cross-filesystem move verifies a copy before removing the original.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and window._relocate_repository(repository, destination, self):
            self.search_edit.clear()
            self._populate(repository.repository_id)

    def _remove_selected(self) -> None:
        repository = self._selected_repository()
        if repository is None:
            return
        if self.profile_id:
            response = QMessageBox.question(
                self, app_dialog_title("Remove from Profile"),
                f"Remove ‘{repository.name}’ from this profile?\n\n"
                "Its global registration, other memberships and files will be kept.",
            )
            if response == QMessageBox.StandardButton.Yes and self.profiles.set_membership(
                    self.profile_id, repository.repository_id, False):
                self.registry_changed.emit()
                self._populate()
            return
        response = QMessageBox.question(
            self,
            app_dialog_title("Remove Repository Registration"),
            f"Remove ‘{repository.name}’ from gitten?\n\n"
            "The repository folder, Git history, and files will not be deleted.",
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        if self.registry.remove(repository.repository_id):
            self._populate()
            self.registry_changed.emit()

    def _accept_selected(self) -> None:
        repository = self._selected_repository()
        if repository is None:
            return
        if not repository.folder.is_dir():
            QMessageBox.warning(
                self,
                app_dialog_title("Repository Folder Unavailable"),
                "Relink this Repository to an available folder before opening it.",
            )
            return
        try:
            if GitRepository.discover(repository.folder) != repository.folder:
                raise GitError("The registered folder is no longer the repository root.")
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            QMessageBox.warning(
                self,
                app_dialog_title("Repository Folder Invalid"),
                f"The registered folder is no longer a usable Git repository.\n\n{exc}",
            )
            return
        self.selected_repository_id = repository.repository_id
        self.accept()


class ProfilesDialog(QDialog):
    """Create named repository sets without opening or modifying repositories."""

    PROFILE_ID_ROLE = Qt.ItemDataRole.UserRole
    REPOSITORY_ID_ROLE = Qt.ItemDataRole.UserRole
    profiles_changed = pyqtSignal()

    def __init__(self, profiles: ProfileRegistry, repositories: RepositoryRegistry,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.profiles = profiles
        self.repositories = repositories
        self._updating_memberships = False
        self.setWindowTitle(app_dialog_title("Manage Profiles"))
        self.setWindowIcon(parent.windowIcon() if parent is not None else QIcon())
        self.setMinimumSize(760, 440)

        root = QVBoxLayout(self)
        description = QLabel(
            "Profiles are named sets of registered repositories. All Repositories includes "
            "the entire register. Choose a named profile to edit its membership; "
            "repository files and other profiles are not changed.",
            self,
        )
        description.setWordWrap(True)
        root.addWidget(description)

        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("Profiles", self))
        self.profile_list = QListWidget(self)
        self.profile_list.setMinimumWidth(220)
        self.profile_list.itemSelectionChanged.connect(self._profile_selected)
        left.addWidget(self.profile_list, 1)
        profile_buttons = QHBoxLayout()
        self.add_button = QPushButton("New…", self)
        self.rename_button = QPushButton("Rename…", self)
        self.remove_button = QPushButton("Remove…", self)
        profile_buttons.addWidget(self.add_button)
        profile_buttons.addWidget(self.rename_button)
        profile_buttons.addWidget(self.remove_button)
        left.addLayout(profile_buttons)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("Repositories in selected profile", self))
        self.repository_list = QListWidget(self)
        self.repository_list.itemChanged.connect(self._membership_changed)
        right.addWidget(self.repository_list, 2)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.add_button.clicked.connect(self._add_profile)
        self.rename_button.clicked.connect(self._rename_profile)
        self.remove_button.clicked.connect(self._remove_profile)
        self._populate_profiles(self.profiles.active_profile_id)

    def _selected_profile_id(self) -> str | None:
        item = self.profile_list.currentItem()
        return str(item.data(self.PROFILE_ID_ROLE)) if item is not None else None

    def _populate_profiles(self, selected_id: str | None = None) -> None:
        self.profile_list.clear()
        all_item = QListWidgetItem("All Repositories")
        all_item.setData(self.PROFILE_ID_ROLE, "")
        self.profile_list.addItem(all_item)
        selected_item = all_item if not selected_id else None
        for profile in self.profiles.ordered_profiles():
            item = QListWidgetItem(profile.name)
            item.setData(self.PROFILE_ID_ROLE, profile.profile_id)
            self.profile_list.addItem(item)
            if profile.profile_id == selected_id:
                selected_item = item
        if selected_item is not None:
            self.profile_list.setCurrentItem(selected_item)
        elif self.profile_list.count():
            self.profile_list.setCurrentRow(0)
        else:
            self._populate_repositories(None)
        self._update_buttons()

    def _populate_repositories(self, profile_id: str | None) -> None:
        self._updating_memberships = True
        try:
            self.repository_list.clear()
            profile = self.profiles.get(profile_id or "")
            selected = set(profile.repository_ids) if profile is not None else set()
            for repository in self.repositories.ordered_repositories():
                item = QListWidgetItem(repository.name)
                item.setToolTip(str(repository.folder))
                item.setData(self.REPOSITORY_ID_ROLE, repository.repository_id)
                if profile is not None:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(
                        Qt.CheckState.Checked if repository.repository_id in selected
                        else Qt.CheckState.Unchecked
                    )
                self.repository_list.addItem(item)
        finally:
            self._updating_memberships = False

    def _profile_selected(self) -> None:
        profile_id = self._selected_profile_id()
        self._populate_repositories(profile_id)
        self._update_buttons()

    def _update_buttons(self) -> None:
        selected = bool(self._selected_profile_id())
        self.rename_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
        self.repository_list.setEnabled(self._selected_profile_id() is not None)

    def _add_profile(self) -> None:
        name, accepted = QInputDialog.getText(
            self, app_dialog_title("New Profile"), "Profile name:"
        )
        if not accepted:
            return
        profile = self.profiles.add(name)
        if profile is None:
            QMessageBox.warning(
                self, app_dialog_title("New Profile"),
                "Enter a unique, non-empty profile name.",
            )
            return
        self._populate_profiles(profile.profile_id)
        self.profiles_changed.emit()

    def _rename_profile(self) -> None:
        profile_id = self._selected_profile_id()
        profile = self.profiles.get(profile_id or "")
        if profile is None:
            return
        name, accepted = QInputDialog.getText(
            self, app_dialog_title("Rename Profile"), "Profile name:", text=profile.name
        )
        if not accepted:
            return
        if not self.profiles.rename(profile.profile_id, name):
            QMessageBox.warning(
                self, app_dialog_title("Rename Profile"),
                "Enter a unique, non-empty profile name.",
            )
            return
        self._populate_profiles(profile.profile_id)
        self.profiles_changed.emit()

    def _remove_profile(self) -> None:
        profile_id = self._selected_profile_id()
        profile = self.profiles.get(profile_id or "")
        if profile is None:
            return
        response = QMessageBox.question(
            self,
            app_dialog_title("Remove Profile"),
            f"Remove profile ‘{profile.name}’?\n\nRegistered repositories and their files will not be changed.",
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        if self.profiles.remove(profile.profile_id):
            self._populate_profiles()
            self.profiles_changed.emit()

    def _membership_changed(self, item: QListWidgetItem) -> None:
        if self._updating_memberships:
            return
        profile_id = self._selected_profile_id()
        repository_id = str(item.data(self.REPOSITORY_ID_ROLE) or "")
        if not profile_id or not repository_id:
            return
        included = item.checkState() == Qt.CheckState.Checked
        if self.profiles.set_membership(profile_id, repository_id, included):
            self.profiles_changed.emit()


class RepositoryShortcutFilter(QObject):
    """Let the window's native QActions win over local workspace controls.

    Never install this on QApplication: native dialogs and unrelated windows
    must not enter repository-specific Python shortcut handling.
    """
    def __init__(self, previous: QAction, next_action: QAction, parent: QObject,
                 *, previous_profile: QAction, next_profile: QAction) -> None:
        super().__init__(parent)
        self._previous = previous
        self._next = next_action
        self._previous_profile = previous_profile
        self._next_profile = next_profile

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # A ShortcutOverride type alone does not guarantee a QKeyEvent wrapper.
        # Qt/PyQt must always get a bool, even for a generic event of that type.
        if not isinstance(event, QKeyEvent):
            return False
        try:
            if event.type() != QEvent.Type.ShortcutOverride:
                return False
            key = event.key()
            modifiers = event.modifiers()
            ctrl = Qt.KeyboardModifier.ControlModifier
            shift = Qt.KeyboardModifier.ShiftModifier
            if modifiers == ctrl and key in (Qt.Key.Key_Up, Qt.Key.Key_Left):
                action = self._previous
            elif modifiers == ctrl and key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
                action = self._next
            elif modifiers == ctrl and key == Qt.Key.Key_Tab:
                action = self._next_profile
            elif (modifiers == (ctrl | shift) and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
                  or modifiers == ctrl and key == Qt.Key.Key_Backtab):
                action = self._previous_profile
            else:
                return False
            if not action.isEnabled():
                return False
            # Do not trigger from the filter. Let Qt dispatch the enabled QAction
            # normally (including its window context and auto-repeat policy).
            event.ignore()
            return True
        except RuntimeError:
            # A Qt object can be deleted while its owning window is tearing down.
            # Leave the event to Qt instead of raising through a virtual callback.
            return False


class RelocationProgressDialog(QDialog):
    """An in-flight filesystem transaction must complete or roll back before closing."""

    def __init__(self, label: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(app_dialog_title("Relocate Folder"))
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(label, self))
        progress = QProgressBar(self)
        progress.setRange(0, 0)
        layout.addWidget(progress)

    def reject(self) -> None:
        pass

    def closeEvent(self, event) -> None:
        event.ignore()


class GittenWindow(QMainWindow):
    def __init__(self, initial_repository: str | Path | None = None) -> None:
        super().__init__()
        self.runtime_paths = RuntimePaths.detect(Path(__file__).resolve().parents[1] / "main.py")
        self.repository: GitRepository | None = None
        self.recent_repositories: list[str] = []
        self.repository_registry = RepositoryRegistry()
        self.profile_registry = ProfileRegistry()
        self.branch_dialog: BranchDialog | None = None
        self.remotes_dialog: RemotesDialog | None = None
        self.shortcuts_dialog: QDialog | None = None
        self.terminology_dialog: GitTerminologyDialog | None = None
        self.runtime_dialog: QDialog | None = None
        self.about_dialog: QDialog | None = None
        self._selected_change: Change | None = None
        self._selected_mode = "unstaged"
        self._selected_history_oid: str | None = None
        self._selected_history_path: str | None = None
        self._diff_context = "changes"
        self._network_action = ""
        self._network_kind = ""
        self._network_args: list[str] = []
        self._clone_destination: Path | None = None
        self._clone_source = ""
        self.git_process = QProcess(self)
        self.git_process.finished.connect(self._network_finished)
        self.thread_pool = QThreadPool(self)
        self.thread_pool.setMaxThreadCount(2)
        self._workers: list[GitWorker] = []
        self._working_refresh_token = 0
        self._repository_refresh_token = 0
        self._diff_token = 0
        self._history_token = 0
        self._local_mutation_busy = False
        self._shutting_down = False
        self.git_process.errorOccurred.connect(self._network_error)
        self._diff_hunks: list[DiffHunk] = []
        self._current_hunk_index = -1
        self._current_changes: list[Change] = []
        self._monitor_signature: tuple[tuple[str, str, str, str | None], ...] = ()
        self._watched_root: Path | None = None
        self.repository_watcher = QFileSystemWatcher(self)
        self.repository_watcher.directoryChanged.connect(self._repository_fs_event)
        self.repository_watcher.fileChanged.connect(self._repository_fs_event)
        self.monitor_debounce = QTimer(self)
        self.monitor_debounce.setSingleShot(True)
        self.monitor_debounce.setInterval(350)
        self.monitor_debounce.timeout.connect(self._auto_refresh_working_tree)
        self.monitor_reconcile = QTimer(self)
        self.monitor_reconcile.setInterval(4000)
        self.monitor_reconcile.timeout.connect(self._reconcile_repository_monitor)
        self.monitor_reconcile.start()

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setMinimumSize(760, 500)
        self.resize(1080, 720)
        if self.runtime_paths.icon_path.is_file():
            self.setWindowIcon(QIcon(str(self.runtime_paths.icon_path)))

        self._load_preferences()
        self._session_profile_id = self.profile_registry.active_profile_id
        self.repository_registry.set_active("")
        self._build_ui()
        self._apply_theme()
        self._update_repository_state()
        recovery_pending = os.path.lexists(self._relocation_journal())
        self._resolve_relocation_recovery(self)

        if initial_repository is not None:
            self.open_repository(initial_repository)
        elif not recovery_pending and self.profile_registry.remembered_repository():
            self._restore_profile_repository()
        elif (not recovery_pending and self._legacy_last_repository and self.last_repository
              and not self.profile_registry.active_profile_id):
            # Legacy configurations may have a last path predating the register.
            self.open_repository(self.last_repository, quiet=True)

    def _run_background(self, function, on_result, *, on_error=None) -> None:
        if self._shutting_down:
            return
        repo = self.repository
        worker = GitWorker(function)
        self._workers.append(worker)
        def cleanup() -> None:
            try:
                self._workers.remove(worker)
            except ValueError:
                pass
        def result(value) -> None:
            cleanup()
            if not self._shutting_down and self.repository is repo:
                on_result(value)
        def error(exc) -> None:
            cleanup()
            if self._shutting_down or self.repository is not repo:
                return
            if on_error is not None:
                on_error(exc)
            else:
                self.show_git_error(exc)
        worker.signals.result.connect(result)
        worker.signals.error.connect(error)
        self.thread_pool.start(worker)

    def _run_mutation_background(self, label: str, function, on_success=None) -> None:
        if self._local_mutation_busy:
            return
        self._local_mutation_busy = True
        self.statusBar().showMessage(f"{label} in progress…")
        self._update_repository_state()
        def done(value) -> None:
            self._local_mutation_busy = False
            if on_success is not None:
                on_success(value)
            self.refresh_repository()
            self.statusBar().showMessage(f"{label} completed", 8000)
            self._update_repository_state()
        def failed(exc) -> None:
            self._local_mutation_busy = False
            self.show_git_error(exc)
            self.refresh_repository()
            self._update_repository_state()
        self._run_background(function, done, on_error=failed)

    # ---------- preferences ----------
    def _load_preferences(self) -> None:
        self.last_repository = ""
        self._legacy_last_repository = False
        self.theme = "system"
        self.default_commit_message = ""
        self.display_font_string = ""
        self.word_wrap = False
        path = self.runtime_paths.config_path
        if not path.is_file():
            for legacy in self.runtime_paths.legacy_config_paths:
                if legacy.is_file():
                    path = legacy
                    break
        try:
            if path.stat().st_size > MAX_CONFIG_SIZE:
                return
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        recents = data.get("recent_repositories", [])
        if isinstance(recents, list):
            self.recent_repositories = [str(x) for x in recents if isinstance(x, str)][:MAX_RECENT_REPOSITORIES]
        self.repository_registry.load(
            data.get("repositories", []),
            data.get("active_repository_id", ""),
        )
        self.profile_registry.load(
            data.get("profiles", []),
            data.get("active_profile_id", ""),
            data.get("profile_last_repository_ids"),
        )
        self._legacy_last_repository = "profile_last_repository_ids" not in data
        if self._legacy_last_repository:
            # 0.2.6 had one global last path, even when a profile was selected.
            # Keep it in All and migrate to the selected profile only if a member.
            legacy_path = data.get("last_repository")
            record = self.repository_registry.find_folder(legacy_path) if (
                isinstance(legacy_path, str) and legacy_path) else None
            if record is not None:
                self.profile_registry.remember_repository("", record.repository_id)
                self.profile_registry.remember_repository(
                    self.profile_registry.active_profile_id, record.repository_id)
        self.profile_registry.prune_repository_ids(
            {item.repository_id for item in self.repository_registry.repositories}
        )
        if isinstance(data.get("last_repository"), str):
            self.last_repository = data["last_repository"]
        saved_theme = data.get("theme")
        if saved_theme not in {"dark", "light", "system"}:
            saved_theme = data.get("appimage_theme")
        if saved_theme in {"dark", "light", "system"}:
            self.theme = saved_theme
        message = data.get("default_commit_message")
        if isinstance(message, str):
            self.default_commit_message = message.strip().replace("\n", " ").replace("\r", " ")[:4096]
        display_font = data.get("display_font")
        if isinstance(display_font, str) and len(display_font) <= 4096:
            self.display_font_string = display_font
        word_wrap = data.get("word_wrap")
        if isinstance(word_wrap, bool):
            self.word_wrap = word_wrap

    def _save_preferences(self) -> None:
        root = self.runtime_paths.config_root
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {
            "last_repository": str(self.repository.root) if self.repository else "",
            "recent_repositories": self.recent_repositories[:MAX_RECENT_REPOSITORIES],
            "repository_registry_version": self.repository_registry.SCHEMA_VERSION,
            "repositories": self.repository_registry.serialise(),
            "active_repository_id": self.repository_registry.active_repository_id,
            "profile_registry_version": self.profile_registry.SCHEMA_VERSION,
            "profiles": self.profile_registry.serialise(),
            "active_profile_id": self.profile_registry.active_profile_id,
            "profile_last_repository_ids": self.profile_registry.serialise_last_repositories(),
            "theme": self.theme,
            "default_commit_message": self.default_commit_message,
            "display_font": self.display_font_string,
            "word_wrap": self.word_wrap,
        }
        temp = root / ".gitten.json.tmp"
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(self.runtime_paths.config_path)

    def _remember_repository(self, root: Path) -> None:
        value = str(root)
        self.recent_repositories = [p for p in self.recent_repositories if p != value]
        self.recent_repositories.insert(0, value)
        self.recent_repositories = self.recent_repositories[:MAX_RECENT_REPOSITORIES]
        self._rebuild_recent_menu()
        if hasattr(self, "start_recent"):
            self._rebuild_start_recent()
        if hasattr(self, "start_repositories"):
            self._rebuild_start_repositories()
        try:
            self._save_preferences()
        except OSError as exc:
            self.show_git_error(exc)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self._build_actions()
        self._build_menus()
        self._build_toolbar()

        self.central_stack = QStackedWidget(self)

        self.start_page = QWidget(self.central_stack)
        start_outer = QVBoxLayout(self.start_page)
        start_outer.setContentsMargins(48, 30, 48, 32)
        start_outer.setSpacing(10)

        start_logo = self.start_logo = ClickableLabel(self.start_page)
        start_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        start_logo.setCursor(Qt.CursorShape.PointingHandCursor)
        start_logo.setToolTip("Choose profile")
        start_logo.clicked.connect(self._show_profile_menu_from_logo)
        if self.runtime_paths.icon_path.is_file():
            pixmap = QPixmap(str(self.runtime_paths.icon_path))
            if not pixmap.isNull():
                start_logo.setPixmap(
                    pixmap.scaled(
                        96, 96,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        start_outer.addWidget(start_logo)
        start_title = QLabel("gitten", self.start_page)
        start_title_font = start_title.font()
        start_title_font.setPointSize(start_title_font.pointSize() + 8)
        start_title_font.setBold(True)
        start_title.setFont(start_title_font)
        start_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        start_outer.addWidget(start_title)
        start_subtitle = QLabel("Open, clone, initialize, or return to a Git repository", self.start_page)
        start_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        start_outer.addWidget(start_subtitle)

        start_actions = QHBoxLayout()
        start_actions.setSpacing(10)
        start_actions.addStretch(1)
        self.start_open_button = QPushButton("Open Repository…", self.start_page)
        self.start_clone_button = QPushButton("Clone Repository…", self.start_page)
        self.start_init_button = QPushButton("Initialise Repository…", self.start_page)
        self.start_open_button.clicked.connect(self.choose_repository)
        self.start_clone_button.clicked.connect(self.clone_repository)
        self.start_init_button.clicked.connect(self.initialize_repository)
        for button in (self.start_open_button, self.start_clone_button, self.start_init_button):
            start_actions.addWidget(button)
        start_actions.addStretch(1)
        start_outer.addLayout(start_actions)

        inventories = QHBoxLayout()
        inventories.setSpacing(18)

        recent_panel = QWidget(self.start_page)
        recent_layout = QVBoxLayout(recent_panel)
        recent_layout.setContentsMargins(0, 0, 0, 0)
        recent_heading = QLabel("Recent Repositories", recent_panel)
        recent_heading_font = recent_heading.font()
        recent_heading_font.setBold(True)
        recent_heading.setFont(recent_heading_font)
        recent_layout.addWidget(recent_heading)
        self.start_recent = QListWidget(recent_panel)
        self.start_recent.itemDoubleClicked.connect(self._open_start_recent)
        recent_layout.addWidget(self.start_recent, 1)
        inventories.addWidget(recent_panel, 1)

        repositories_panel = QWidget(self.start_page)
        repositories_layout = QVBoxLayout(repositories_panel)
        repositories_layout.setContentsMargins(0, 0, 0, 0)
        repositories_heading = QLabel("Repositories", repositories_panel)
        repositories_heading_font = repositories_heading.font()
        repositories_heading_font.setBold(True)
        repositories_heading.setFont(repositories_heading_font)
        repositories_layout.addWidget(repositories_heading)
        self.start_repositories = QListWidget(repositories_panel)
        self.start_repositories.itemDoubleClicked.connect(self._open_start_registered)
        repositories_layout.addWidget(self.start_repositories, 1)
        self.start_manage_repositories_button = QPushButton("Manage Repositories…", repositories_panel)
        self.start_manage_repositories_button.clicked.connect(self.show_repositories)
        repositories_layout.addWidget(self.start_manage_repositories_button)
        inventories.addWidget(repositories_panel, 1)

        start_outer.addLayout(inventories, 1)
        self.central_stack.addWidget(self.start_page)

        central = QWidget(self.central_stack)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(9)

        repo_row = QHBoxLayout()
        repo_row.setSpacing(10)
        brand_widget = QWidget(central)
        brand_layout = QHBoxLayout(brand_widget)
        brand_layout.setContentsMargins(0, 0, 4, 0)
        brand_layout.setSpacing(7)
        self.brand_logo = ClickableLabel(brand_widget)
        self.brand_logo.setFixedSize(42, 42)
        self.brand_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.brand_logo.clicked.connect(self._show_profile_menu_from_logo)
        if self.runtime_paths.icon_path.is_file():
            pixmap = QPixmap(str(self.runtime_paths.icon_path))
            if not pixmap.isNull():
                self.brand_logo.setPixmap(
                    pixmap.scaled(
                        40, 40,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        brand_layout.addWidget(self.brand_logo)
        self._update_profile_indicator()
        repo_row.addWidget(brand_widget)

        repo_identity = QWidget(central)
        repo_identity_layout = QVBoxLayout(repo_identity)
        repo_identity_layout.setContentsMargins(0, 0, 0, 0)
        repo_identity_layout.setSpacing(0)
        self.repo_label = QLabel("No repository open", repo_identity)
        self.repo_label.setTextFormat(Qt.TextFormat.PlainText)
        font = self.repo_label.font()
        font.setBold(True)
        self.repo_label.setFont(font)
        self.repo_online_link = QLabel('· <a href="visit-online">Visit Online…</a>', repo_identity)
        self.repo_online_link.setTextFormat(Qt.TextFormat.RichText)
        self.repo_online_link.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.repo_online_link.setOpenExternalLinks(False)
        self.repo_online_link.linkActivated.connect(self.open_repository_online)
        self.repo_online_link.hide()
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(5)
        name_row.addWidget(self.repo_label)
        name_row.addWidget(self.repo_online_link)
        name_row.addStretch(1)
        self.repo_path_label = QLabel("", repo_identity)
        self.repo_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        repo_identity_layout.addLayout(name_row)
        repo_identity_layout.addWidget(self.repo_path_label)
        self.branch_state_label = QLabel("", central)
        self.branch_combo = QComboBox(central)
        self.branch_combo.setMinimumWidth(180)
        self.branch_combo.activated.connect(self._branch_combo_changed)
        repo_row.addWidget(repo_identity, 1)
        repo_row.addWidget(self.branch_state_label)
        repo_row.addWidget(QLabel("Branch:", central))
        repo_row.addWidget(self.branch_combo)
        outer.addLayout(repo_row)

        splitter = QSplitter(Qt.Orientation.Horizontal, central)

        changes_page = QWidget(splitter)
        changes_layout = QVBoxLayout(changes_page)
        changes_layout.setContentsMargins(4, 4, 4, 4)
        changes_heading = QLabel("Changes", changes_page)
        changes_heading_font = changes_heading.font()
        changes_heading_font.setBold(True)
        changes_heading.setFont(changes_heading_font)
        changes_layout.addWidget(changes_heading)
        self.changes_tree = QTreeWidget(changes_page)
        self.changes_tree.setHeaderLabels(["Changes", "State"])
        self.changes_tree.setRootIsDecorated(True)
        self.changes_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.changes_tree.itemSelectionChanged.connect(self._change_selected)
        self.changes_tree.itemDoubleClicked.connect(lambda _item, _col: self._open_selected_file())
        changes_layout.addWidget(self.changes_tree, 1)
        action_row = QHBoxLayout()
        action_row.setSpacing(7)
        self.stage_button = QPushButton("Stage", changes_page)
        self.unstage_button = QPushButton("Unstage", changes_page)
        self.discard_button = QPushButton("Discard…", changes_page)
        action_row.addWidget(self.stage_button)
        action_row.addWidget(self.unstage_button)
        action_row.addWidget(self.discard_button)
        changes_layout.addLayout(action_row)
        self.stage_button.clicked.connect(self.stage_selected)
        self.unstage_button.clicked.connect(self.unstage_selected)
        self.discard_button.clicked.connect(self.discard_selected)

        diff_page = QWidget(splitter)
        diff_layout = QVBoxLayout(diff_page)
        diff_layout.setContentsMargins(4, 4, 4, 4)
        self.diff_title = QLabel("Diff", diff_page)
        title_font = self.diff_title.font()
        title_font.setBold(True)
        self.diff_title.setFont(title_font)
        diff_layout.addWidget(self.diff_title)
        self.diff_view = QPlainTextEdit(diff_page)
        self.diff_view.setReadOnly(True)
        self.diff_view.setLineWrapMode(self._display_line_wrap_mode())
        self.diff_view.setFont(self._display_font())
        self.diff_highlighter = DiffHighlighter(self.diff_view.document())
        diff_layout.addWidget(self.diff_view, 1)
        self.hunk_controls = QWidget(diff_page)
        hunk_row = QHBoxLayout(self.hunk_controls)
        hunk_row.setContentsMargins(0, 0, 0, 0)
        self.hunk_label = QLabel("No hunk", self.hunk_controls)
        self.previous_hunk_button = QPushButton("Previous", self.hunk_controls)
        self.next_hunk_button = QPushButton("Next", self.hunk_controls)
        self.stage_hunk_button = QPushButton("Stage Hunk", self.hunk_controls)
        self.unstage_hunk_button = QPushButton("Unstage Hunk", self.hunk_controls)
        self.previous_hunk_button.clicked.connect(lambda: self._move_hunk(-1))
        self.next_hunk_button.clicked.connect(lambda: self._move_hunk(1))
        self.stage_hunk_button.clicked.connect(self.stage_selected_hunk)
        self.unstage_hunk_button.clicked.connect(self.unstage_selected_hunk)
        hunk_row.addWidget(self.hunk_label)
        hunk_row.addStretch(1)
        hunk_row.addWidget(self.previous_hunk_button)
        hunk_row.addWidget(self.next_hunk_button)
        hunk_row.addWidget(self.stage_hunk_button)
        hunk_row.addWidget(self.unstage_hunk_button)
        diff_layout.addWidget(self.hunk_controls)

        history_page = QWidget(splitter)
        history_layout = QVBoxLayout(history_page)
        history_layout.setContentsMargins(4, 4, 4, 4)
        history_heading = QLabel("History", history_page)
        history_heading_font = history_heading.font()
        history_heading_font.setBold(True)
        history_heading.setFont(history_heading_font)
        history_layout.addWidget(history_heading)
        self.history_list = QListWidget(history_page)
        self.history_list.currentItemChanged.connect(self._history_selected)
        history_layout.addWidget(self.history_list, 2)
        self.history_files = QTreeWidget(history_page)
        self.history_files.setHeaderLabels(["Status", "Changed File"])
        self.history_files.currentItemChanged.connect(self._history_file_selected)
        history_layout.addWidget(self.history_files, 1)
        history_actions = QHBoxLayout()
        history_actions.setSpacing(7)
        self.restore_history_file_button = QPushButton("Restore File…", history_page)
        self.revert_commit_button = QPushButton("Revert Commit…", history_page)
        self.restore_history_file_button.clicked.connect(self.restore_history_file)
        self.revert_commit_button.clicked.connect(self.revert_selected_commit)
        history_actions.addWidget(self.restore_history_file_button)
        history_actions.addWidget(self.revert_commit_button)
        history_actions.addStretch(1)
        history_layout.addLayout(history_actions)

        splitter.addWidget(changes_page)
        splitter.addWidget(diff_page)
        splitter.addWidget(history_page)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 3)
        splitter.setSizes([280, 500, 360])
        outer.addWidget(splitter, 1)

        commit_row = QHBoxLayout()
        self.commit_message = QLineEdit(central)
        self.commit_message.setText(self.default_commit_message)
        self.commit_message.setPlaceholderText("Commit message…")
        self.commit_message.returnPressed.connect(self.commit_staged)
        self.commit_message.textChanged.connect(self._update_commit_state)
        self.commit_button = QPushButton("Commit Staged", central)
        self.commit_button.clicked.connect(self.commit_staged)
        commit_row.addWidget(self.commit_message, 1)
        commit_row.addWidget(self.commit_button)
        outer.addLayout(commit_row)

        self.central_stack.addWidget(central)
        self.workspace_page = central
        self.setCentralWidget(self.central_stack)
        self._rebuild_start_recent()
        self._rebuild_start_repositories()
        self.setStatusBar(QStatusBar(self))

        # Scope override handling to stable main-workspace input controls only.
        # The normal QAction shortcuts continue to work elsewhere in this window.
        self._repository_shortcut_filter = RepositoryShortcutFilter(
            self.previous_repository_action, self.next_repository_action, self,
            previous_profile=self.previous_profile_action, next_profile=self.next_profile_action)
        views = (self.start_recent, self.start_repositories, self.changes_tree,
                 self.diff_view, self.history_list, self.history_files)
        for view in views:
            view.installEventFilter(self._repository_shortcut_filter)
            view.viewport().installEventFilter(self._repository_shortcut_filter)
        for control in (self.commit_message, self.branch_combo):
            control.installEventFilter(self._repository_shortcut_filter)

    def _build_actions(self) -> None:
        self.open_action = QAction("Open Repository…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.choose_repository)
        self.clone_action = QAction("Clone Repository…", self)
        self.clone_action.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.clone_action.triggered.connect(self.clone_repository)
        self.init_action = QAction("Initialise Repository…", self)
        self.init_action.setShortcut(QKeySequence("Ctrl+N"))
        self.init_action.triggered.connect(self.initialize_repository)
        self.close_repository_action = QAction("Close Repository", self)
        self.close_repository_action.setShortcut(QKeySequence("Ctrl+W"))
        self.close_repository_action.triggered.connect(self.close_repository)
        self.manage_repositories_action = QAction("Manage Repositories…", self)
        self.manage_repositories_action.setShortcut(QKeySequence("F9"))
        self.manage_repositories_action.triggered.connect(self.show_repositories)
        self.previous_repository_action = QAction("Previous Repository", self)
        self.previous_repository_action.setShortcuts([QKeySequence("Ctrl+Up"), QKeySequence("Ctrl+Left")])
        self.previous_repository_action.setProperty("shortcutMenu", "File")
        self.previous_repository_action.triggered.connect(lambda: self._navigate_repository(-1))
        self.addAction(self.previous_repository_action)
        self.next_repository_action = QAction("Next Repository", self)
        self.next_repository_action.setShortcuts([QKeySequence("Ctrl+Down"), QKeySequence("Ctrl+Right")])
        self.next_repository_action.setProperty("shortcutMenu", "File")
        self.next_repository_action.triggered.connect(lambda: self._navigate_repository(1))
        self.addAction(self.next_repository_action)
        self.previous_profile_action = QAction("Previous Profile", self)
        self.previous_profile_action.setShortcut(QKeySequence("Ctrl+Shift+Tab"))
        self.previous_profile_action.setProperty("shortcutMenu", "Repository")
        self.previous_profile_action.triggered.connect(lambda: self._navigate_profile(-1))
        self.addAction(self.previous_profile_action)
        self.next_profile_action = QAction("Next Profile", self)
        self.next_profile_action.setShortcut(QKeySequence("Ctrl+Tab"))
        self.next_profile_action.setProperty("shortcutMenu", "Repository")
        self.next_profile_action.triggered.connect(lambda: self._navigate_profile(1))
        self.addAction(self.next_profile_action)
        self.refresh_action = QAction("Refresh", self)
        self.refresh_action.setShortcut(QKeySequence("F5"))
        self.refresh_action.triggered.connect(self.refresh_repository)
        self.open_folder_action = QAction("Open Repository Folder", self)
        self.open_folder_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.open_folder_action.triggered.connect(self.open_repository_folder)
        self.exit_action = QAction("Exit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

        self.fetch_action = QAction("Fetch", self)
        self.fetch_action.setShortcut(QKeySequence("Ctrl+F"))
        self.fetch_action.triggered.connect(lambda: self.run_network_git("Fetch", ["fetch", "--prune"]))
        self.pull_action = QAction("Pull", self)
        self.pull_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self.pull_action.triggered.connect(self.pull_repository)
        self.push_action = QAction("Push", self)
        self.push_action.setShortcut(QKeySequence("Ctrl+P"))
        self.push_action.triggered.connect(self.push_repository)
        self.remotes_action = QAction("Remotes…", self)
        self.remotes_action.setShortcut(QKeySequence("Ctrl+R"))
        self.remotes_action.triggered.connect(self.show_remotes)
        self.branches_action = QAction("Branches…", self)
        self.branches_action.setShortcut(QKeySequence("Ctrl+B"))
        self.branches_action.triggered.connect(self.show_branches)
        self.identity_action = QAction("Git Author Identity…", self)
        self.identity_action.triggered.connect(self.show_git_identity)
        self.authentication_action = QAction("Remote Authentication…", self)
        self.authentication_action.triggered.connect(self.show_remote_authentication)

        self.stage_action = QAction("Stage", self)
        self.stage_action.setShortcut(QKeySequence("Ctrl+S"))
        self.stage_action.triggered.connect(self.stage_selected)
        self.unstage_action = QAction("Unstage", self)
        self.unstage_action.triggered.connect(self.unstage_selected)
        self.discard_action = QAction("Discard…", self)
        self.discard_action.triggered.connect(self.discard_selected)
        self.resolve_conflict_action = QAction("Resolve Conflict…", self)
        self.resolve_conflict_action.triggered.connect(self.resolve_selected_conflict)
        self.stage_hunk_action = QAction("Stage Hunk", self)
        self.stage_hunk_action.triggered.connect(self.stage_selected_hunk)
        self.unstage_hunk_action = QAction("Unstage Hunk", self)
        self.unstage_hunk_action.triggered.connect(self.unstage_selected_hunk)
        self.stage_all_action = QAction("Stage All", self)
        self.stage_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.stage_all_action.triggered.connect(self.stage_all)
        self.unstage_all_action = QAction("Unstage All", self)
        self.unstage_all_action.triggered.connect(self.unstage_all)
        self.commit_action = QAction("Commit Staged", self)
        self.commit_action.setShortcuts([QKeySequence("Ctrl+Enter"), QKeySequence("Ctrl+Return")])
        self.commit_action.triggered.connect(self.commit_staged)
        self.commit_message_group = QActionGroup(self)
        self.commit_message_group.setExclusive(True)
        self.ask_commit_message_action = QAction("Ask every time", self, checkable=True)
        self.custom_commit_message_action = QAction("Custom…", self, checkable=True)
        for action in (self.ask_commit_message_action, self.custom_commit_message_action):
            self.commit_message_group.addAction(action)
        self.ask_commit_message_action.setChecked(not bool(self.default_commit_message))
        self.custom_commit_message_action.setChecked(bool(self.default_commit_message))
        self.ask_commit_message_action.triggered.connect(self.ask_commit_message_every_time)
        self.custom_commit_message_action.triggered.connect(self.configure_commit_message)

        self.focus_changes_action = QAction("Focus Changes", self)
        self.focus_changes_action.setShortcut(QKeySequence("Ctrl+1"))
        self.focus_changes_action.triggered.connect(lambda: self.changes_tree.setFocus())
        self.focus_diff_action = QAction("Focus Diff", self)
        self.focus_diff_action.setShortcut(QKeySequence("Ctrl+2"))
        self.focus_diff_action.triggered.connect(lambda: self.diff_view.setFocus())
        self.focus_history_action = QAction("Focus History", self)
        self.focus_history_action.setShortcut(QKeySequence("Ctrl+3"))
        self.focus_history_action.triggered.connect(lambda: self.history_list.setFocus())

        self.documentation_action = QAction("Documentation", self)
        self.documentation_action.setShortcut(QKeySequence("F1"))
        self.documentation_action.triggered.connect(self.open_documentation)
        self.shortcuts_action = QAction("Keyboard Shortcuts", self)
        self.shortcuts_action.setShortcut(QKeySequence("Ctrl+Shift+/"))
        self.shortcuts_action.triggered.connect(self.show_shortcuts)
        self.terminology_action = QAction("Git Terminology…", self)
        self.terminology_action.setShortcut(QKeySequence("Shift+F1"))
        self.terminology_action.triggered.connect(self.show_terminology)
        self.github_action = QAction("GitHub Repository", self)
        self.github_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://github.com/pythoine/gitten")))
        self.issue_action = QAction("Raise an Issue", self)
        self.issue_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://github.com/pythoine/gitten/issues/new")))
        self.runtime_action = QAction("Runtime…", self)
        self.runtime_action.triggered.connect(self.show_runtime)
        self.about_action = QAction(f"About {APP_NAME}", self)
        self.about_action.triggered.connect(self.show_about)

        self.theme_dark_action = QAction("Dark", self, checkable=True)
        self.theme_light_action = QAction("Light", self, checkable=True)
        self.theme_system_action = QAction("System", self, checkable=True)
        self.display_font_action = QAction("Display Font…", self)
        self.display_font_action.triggered.connect(self.choose_display_font)
        self.word_wrap_action = QAction("Word Wrap", self, checkable=True)
        self.word_wrap_action.setChecked(self.word_wrap)
        self.word_wrap_action.triggered.connect(self.set_word_wrap)
        for action, value in (
            (self.theme_dark_action, "dark"),
            (self.theme_light_action, "light"),
            (self.theme_system_action, "system"),
        ):
            action.triggered.connect(lambda checked=False, theme=value: self.set_theme(theme))

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.init_action)
        file_menu.addSeparator()
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.clone_action)
        file_menu.addAction(self.close_repository_action)
        file_menu.addSeparator()
        self.recent_menu = file_menu.addMenu("Recent Repositories")
        self._rebuild_recent_menu()
        file_menu.addAction(self.manage_repositories_action)
        file_menu.addSeparator()
        file_menu.addAction(self.open_folder_action)
        file_menu.addAction(self.refresh_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        repo_menu = self.menuBar().addMenu("&Repository")
        repo_menu.addAction(self.fetch_action)
        repo_menu.addAction(self.pull_action)
        repo_menu.addAction(self.push_action)
        repo_menu.addSeparator()
        repo_menu.addAction(self.remotes_action)
        repo_menu.addAction(self.branches_action)
        repo_menu.addSeparator()
        self.profile_menu = repo_menu.addMenu("Profile")
        self._rebuild_profile_menu()
        repo_menu.addSeparator()
        repo_menu.addAction(self.identity_action)
        repo_menu.addAction(self.authentication_action)

        changes_menu = self.menuBar().addMenu("&Changes")
        changes_menu.addAction(self.stage_action)
        changes_menu.addAction(self.unstage_action)
        changes_menu.addAction(self.discard_action)
        changes_menu.addAction(self.resolve_conflict_action)
        changes_menu.addSeparator()
        changes_menu.addAction(self.stage_hunk_action)
        changes_menu.addAction(self.unstage_hunk_action)
        changes_menu.addSeparator()
        changes_menu.addAction(self.stage_all_action)
        changes_menu.addAction(self.unstage_all_action)
        changes_menu.addSeparator()
        self.commit_message_menu = changes_menu.addMenu("Commit Message")
        self.commit_message_menu.addActions([self.ask_commit_message_action, self.custom_commit_message_action])
        changes_menu.addAction(self.commit_action)

        view_menu = self.menuBar().addMenu("&View")
        view_menu.addAction(self.focus_changes_action)
        view_menu.addAction(self.focus_diff_action)
        view_menu.addAction(self.focus_history_action)
        view_menu.addSeparator()
        view_menu.addAction(self.word_wrap_action)
        view_menu.addAction(self.display_font_action)
        view_menu.addSeparator()
        self.theme_menu = view_menu.addMenu("Theme")
        self.theme_menu.addActions([self.theme_dark_action, self.theme_light_action, self.theme_system_action])

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(self.documentation_action)
        help_menu.addSeparator()
        help_menu.addAction(self.terminology_action)
        help_menu.addAction(self.shortcuts_action)
        help_menu.addSeparator()
        help_menu.addAction(self.github_action)
        help_menu.addAction(self.issue_action)
        help_menu.addSeparator()
        help_menu.addAction(self.runtime_action)
        help_menu.addAction(self.about_action)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Repository", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)

        def gap(width: int) -> QWidget:
            spacer = QWidget(toolbar)
            spacer.setFixedWidth(width)
            return spacer

        toolbar.addAction(self.open_action)
        toolbar.addWidget(gap(8))
        toolbar.addAction(self.manage_repositories_action)
        spring = QWidget(toolbar)
        spring.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spring)
        toolbar.addAction(self.refresh_action)
        toolbar.addWidget(gap(8))
        toolbar.addAction(self.fetch_action)
        toolbar.addWidget(gap(8))
        toolbar.addAction(self.pull_action)
        toolbar.addWidget(gap(8))
        toolbar.addAction(self.push_action)

    def _profile_recent_paths(self) -> list[str]:
        return self.profile_registry.scoped_recent_paths(
            self.repository_registry, self.recent_repositories)

    def _rebuild_recent_menu(self) -> None:
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        valid = [path for path in self._profile_recent_paths() if Path(path).exists()]
        if not valid:
            action = self.recent_menu.addAction("No recent repositories")
            action.setEnabled(False)
            self._rebuild_start_recent()
            return
        for path in valid:
            action = self.recent_menu.addAction(path)
            action.triggered.connect(lambda checked=False, value=path: self._open_recent_repository(value))
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("Clear Recent Repositories")
        clear.triggered.connect(self.clear_recent_repositories)
        self._rebuild_start_recent()

    def _rebuild_start_recent(self) -> None:
        if not hasattr(self, "start_recent"):
            return
        self.start_recent.clear()
        valid = [path for path in self._profile_recent_paths() if Path(path).exists()]
        if not valid:
            item = QListWidgetItem("No recent repositories")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.start_recent.addItem(item)
            return
        for path in valid:
            item = QListWidgetItem(Path(path).name or path)
            item.setToolTip(path)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.start_recent.addItem(item)

    def _open_start_recent(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self._open_recent_repository(str(path))

    def _open_recent_repository(self, path: str) -> None:
        if path not in self._profile_recent_paths():
            return
        if self.profile_registry.active_profile_id:
            record = self.repository_registry.find_folder(path)
            if record is not None:
                self._open_registered_repository(record.repository_id)
        else:
            self.open_repository(path)

    def clear_recent_repositories(self) -> None:
        scoped = set(self._profile_recent_paths())
        self.recent_repositories = [path for path in self.recent_repositories if path not in scoped]
        self._rebuild_recent_menu()
        self._rebuild_start_recent()
        self._save_preferences()

    def _profile_repositories(self) -> tuple[RepositoryRecord, ...]:
        return self.profile_registry.scoped_repositories(self.repository_registry)

    def _active_profile_name(self) -> str:
        profile = self.profile_registry.get(self.profile_registry.active_profile_id)
        return profile.name if profile is not None else "All Repositories"

    def _update_profile_indicator(self) -> None:
        for name in ("brand_logo", "start_logo"):
            logo = getattr(self, name, None)
            if logo is not None:
                logo.setToolTip(f"Profile: {self._active_profile_name()}\nClick to choose a profile")

    def _rebuild_profile_menu(self) -> None:
        if not hasattr(self, "profile_menu"):
            return
        self.profile_menu.clear()
        if hasattr(self, "profile_action_group"):
            self.profile_action_group.deleteLater()
        self.profile_action_group = QActionGroup(self.profile_menu)
        self.profile_action_group.setExclusive(True)
        active_id = self.profile_registry.active_profile_id

        all_action = QAction("All Repositories", self.profile_menu, checkable=True)
        all_action.setData("")
        all_action.setChecked(not active_id)
        all_action.triggered.connect(lambda _checked=False: self._select_profile(""))
        self.profile_action_group.addAction(all_action)
        self.profile_menu.addAction(all_action)

        profiles = self.profile_registry.ordered_profiles()
        if profiles:
            self.profile_menu.addSeparator()
            for profile in profiles:
                action = QAction(profile.name, self.profile_menu, checkable=True)
                action.setData(profile.profile_id)
                action.setChecked(profile.profile_id == active_id)
                action.triggered.connect(
                    lambda _checked=False, profile_id=profile.profile_id:
                    self._select_profile(profile_id)
                )
                self.profile_action_group.addAction(action)
                self.profile_menu.addAction(action)

        self.profile_menu.addSeparator()
        manage = self.profile_menu.addAction("Manage Profiles…")
        manage.triggered.connect(self.show_profiles)
        self._update_profile_indicator()
        self._update_profile_navigation_actions()

    def _sync_profile_selection(self) -> None:
        for action in self.profile_action_group.actions():
            action.setChecked(action.data() == self.profile_registry.active_profile_id)
        self._update_profile_indicator()

    def _select_profile(self, profile_id: str) -> None:
        if (self._git_busy() or profile_id == self.profile_registry.active_profile_id
                or not self.profile_registry.set_active(profile_id)):
            self._sync_profile_selection()
            return
        self._restore_profile_repository()
        try:
            self._save_preferences()
        except OSError as exc:
            self.show_git_error(exc)
        self._sync_profile_selection()

    def _restore_profile_repository(self) -> None:
        """Switch sessions using a remembered member, never an unrelated global path."""
        self._session_profile_id = self.profile_registry.active_profile_id
        target = self.profile_registry.remembered_repository()
        active = self.repository_registry.active_repository_id
        if not target or target != active or self.repository is None:
            self._reset_repository_session()
            if target and not self._open_registered_repository(target, quiet=True):
                self.profile_registry.remember_repository(self._session_profile_id, "")
        self._update_repository_state()
        self._rebuild_recent_menu()
        self._rebuild_start_repositories()

    def _show_profile_menu_from_logo(self) -> None:
        if not hasattr(self, "profile_menu") or self._git_busy():
            return
        self._sync_profile_selection()
        source = self.sender()
        if not isinstance(source, QLabel):
            source = self.brand_logo
        self.profile_menu.exec(source.mapToGlobal(source.rect().bottomLeft()))

    def _persist_profiles(self) -> None:
        self.profile_registry.prune_repository_ids(
            {item.repository_id for item in self.repository_registry.repositories}
        )
        if self._session_profile_id != self.profile_registry.active_profile_id:
            # Deleting the active named profile returns to the All session.
            self._restore_profile_repository()
        elif (self.repository is not None
              and not self.profile_registry.contains(self.repository_registry.active_repository_id)):
            self._reset_repository_session()
            self._update_repository_state()
        try:
            self._save_preferences()
        except OSError as exc:
            self.show_git_error(exc)
        self._rebuild_profile_menu()
        self._rebuild_recent_menu()
        self._rebuild_start_repositories()
        self._update_repository_navigation_actions()

    def show_profiles(self) -> None:
        if self._git_busy():
            return
        dialog = ProfilesDialog(self.profile_registry, self.repository_registry, self)
        dialog.profiles_changed.connect(self._persist_profiles)
        dialog.exec()

    def _update_profile_navigation_actions(self) -> None:
        enabled = bool(self.profile_registry.profiles) and not self._git_busy()
        self.previous_profile_action.setEnabled(enabled)
        self.next_profile_action.setEnabled(enabled)

    def _navigate_profile(self, direction: int) -> None:
        if self._git_busy() or direction not in (-1, 1):
            return
        profile_ids = ["", *(profile.profile_id for profile in self.profile_registry.ordered_profiles())]
        current = profile_ids.index(self.profile_registry.active_profile_id)
        self._select_profile(profile_ids[(current + direction) % len(profile_ids)])

    def _update_repository_navigation_actions(self) -> None:
        enabled = bool(self._profile_repositories()) and not self._git_busy()
        self.previous_repository_action.setEnabled(enabled)
        self.next_repository_action.setEnabled(enabled)

    def _navigate_repository(self, direction: int) -> None:
        if self._git_busy() or direction not in (-1, 1):
            return
        records = self._profile_repositories()
        if not records:
            return
        active_id = self.repository_registry.active_repository_id
        current = next((index for index, record in enumerate(records)
                        if record.repository_id == active_id), None)
        if current is None:
            target = 0 if direction > 0 else len(records) - 1
        else:
            target = current + direction
        if 0 <= target < len(records):
            self._open_registered_repository(records[target].repository_id)

    def _rebuild_start_repositories(self) -> None:
        if not hasattr(self, "start_repositories"):
            return
        self.start_repositories.clear()
        repositories = self._profile_repositories()
        if not repositories:
            empty_text = (
                "No registered repositories" if not self.repository_registry.repositories
                else "No repositories in this profile"
            )
            item = QListWidgetItem(empty_text)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.start_repositories.addItem(item)
            return
        active_id = self.repository_registry.active_repository_id
        for repository in repositories:
            suffix = "  [Active]" if repository.repository_id == active_id else ""
            if not repository.folder.is_dir():
                suffix += "  [Folder unavailable]"
            item = QListWidgetItem(f"{repository.name}{suffix}")
            item.setToolTip(str(repository.folder))
            item.setData(Qt.ItemDataRole.UserRole, repository.repository_id)
            self.start_repositories.addItem(item)

    def _open_start_registered(self, item: QListWidgetItem) -> None:
        repository_id = item.data(Qt.ItemDataRole.UserRole)
        if repository_id:
            self._open_registered_repository(str(repository_id))

    def _open_registered_repository(self, repository_id: str, *, quiet: bool = False) -> bool:
        if self._git_busy() or not self.profile_registry.contains(repository_id):
            return False
        repository = self.repository_registry.get(repository_id)
        if repository is None:
            return False
        if not repository.folder.is_dir():
            if not quiet:
                QMessageBox.warning(
                    self,
                    app_dialog_title("Repository Folder Unavailable"),
                    "Relink this Repository to an available folder before opening it.",
                )
            return False
        try:
            repo = GitRepository(repository.folder)
            if repo.root != repository.folder:
                raise GitError("The registered folder is no longer the repository root. Relink it in Manage Repositories.")
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            if not quiet:
                self.show_git_error(exc)
            return False
        self._activate_repository(repo)
        return True

    def _persist_repository_registry(self) -> None:
        self._persist_profiles()

    def show_repositories(self) -> None:
        if self._git_busy():
            return
        dialog = RepositoriesDialog(self.repository_registry, self, profiles=self.profile_registry)
        dialog.registry_changed.connect(self._persist_repository_registry)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_repository_id:
            self._open_registered_repository(dialog.selected_repository_id)

    def _relocation_journal(self) -> Path:
        return self.runtime_paths.config_root / "repository-relocation.json"

    def _resolve_relocation_recovery(self, owner: QWidget) -> bool:
        journal = self._relocation_journal()
        if not os.path.lexists(journal):
            return True
        detail = str(journal)
        identity = None
        try:
            info = journal.lstat()
            identity = (info.st_dev, info.st_ino)
            if info.st_size <= MAX_CONFIG_SIZE and not journal.is_symlink():
                data = json.loads(journal.read_text(encoding="utf-8"))
                detail = "\n".join(f"{key.capitalize()}: {data[key]}"
                                   for key in ("source", "destination", "copy", "backup"))
                pid = data.get("pid")
                if os.name == "posix" and isinstance(pid, int) and pid > 0 and pid != os.getpid():
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        pass
                    except PermissionError:
                        QMessageBox.warning(owner, app_dialog_title("Relocation Recovery"),
                                            "Another process may still own the relocation record. Close it first.")
                        return False
                    else:
                        QMessageBox.warning(owner, app_dialog_title("Relocation Recovery"),
                                            "Another process still owns the relocation record. Close it first.")
                        return False
        except (OSError, ValueError, KeyError, TypeError):
            pass
        answer = QMessageBox.question(
            owner, app_dialog_title("Incomplete Repository Relocation"),
            "An interrupted relocation or retained recovery copy needs inspection.\n\n"
            f"{detail}\n\n"
            "Check which folders exist and retain all necessary files. Use Relink Folder… if needed. "
            "Only clear this recovery record after checking the folders. "
            "Clearing the record does not move or delete repository files.\n\n"
            "Have you checked the folders and want to clear the recovery record?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        try:
            info = journal.lstat()
            if (info.st_dev, info.st_ino) != identity:
                raise OSError("The recovery record changed. Inspect it again before clearing.")
            journal.unlink()
            return True
        except OSError as exc:
            QMessageBox.warning(owner, app_dialog_title("Relocation Recovery"), str(exc))
            return False

    def _run_relocation_job(self, owner: QWidget, label: str, function):
        """Run a relocation step off the GUI thread, keeping the manager modal."""
        progress = RelocationProgressDialog(label, owner)
        outcome = {}
        worker = GitWorker(function)

        def succeeded(value):
            outcome["value"] = value
            progress.accept()

        def failed(exc):
            outcome["error"] = exc
            progress.accept()

        worker.signals.result.connect(succeeded)
        worker.signals.error.connect(failed)
        self.thread_pool.start(worker)
        progress.exec()
        progress.deleteLater()
        if "error" in outcome:
            raise outcome["error"]
        if "value" not in outcome:
            raise RelocationError("Relocation ended without a result; inspect the recovery record.")
        return outcome["value"]

    def _relocate_repository(self, record: RepositoryRecord, destination: Path, owner: QWidget) -> bool:
        """Coordinate filesystem transaction and existing stable-ID/preferences state."""
        if self._git_busy() or self.repository_registry.get(record.repository_id) != record:
            return False
        source = record.folder
        transaction = RelocationTransaction(source, destination, self._relocation_journal(),
                                             record.repository_id)
        was_active = self.repository is not None and self.repository.root == source
        old_recents = list(self.recent_repositories)
        draft = self.commit_message.text() if was_active else ""
        suspended = False
        committed = False
        error = None
        warning = None
        self._local_mutation_busy = True
        self.monitor_debounce.stop()
        self.monitor_reconcile.stop()
        try:
            for other in self.repository_registry.repositories:
                if other.repository_id != record.repository_id and any(
                    path == other.folder or path in other.folder.parents or other.folder in path.parents
                    for path in (source, destination)
                ):
                    raise RelocationError("Relocation overlaps another registered repository.")
            protected = (self.runtime_paths.launcher_root, self.runtime_paths.package_root,
                         self.runtime_paths.config_root.resolve(), Path(sys.executable).resolve(),
                         Path.cwd().resolve(), Path.home().resolve())
            if any(source == path or source in path.parents for path in protected):
                raise RelocationError("Relocation would move gitten, its settings, the home directory, or the running working directory.")
            if not self.thread_pool.waitForDone(5000):
                raise RelocationError("Repository reads are still finishing. Try relocation again in a moment.")
            if was_active:
                self._reset_repository_session()
                suspended = True
            self._update_repository_state()
            self._run_relocation_job(owner, "Relocating and verifying repository files…", transaction.move)
            try:
                relocated = GitRepository(destination) if was_active else None
                if not self.repository_registry.relink(record.repository_id, destination):
                    raise RelocationError("Unable to update the registered folder.")
                self.recent_repositories = list(dict.fromkeys(
                    str(destination) if path == str(source) else path for path in old_recents
                ))
                if was_active:
                    self.repository = relocated
                    self.repository_registry.set_active(record.repository_id)
                # A failed preference write must never be treated as a successful move.
                self._save_preferences()
                committed = True
            except Exception as exc:
                if was_active:
                    self.repository = None
                    self.repository_registry.set_active("")
                self.repository_registry.relink(record.repository_id, source)
                self.recent_repositories = old_recents
                try:
                    self._run_relocation_job(owner, "Restoring original repository folder…", transaction.rollback)
                except Exception as rollback:
                    raise RelocationError(f"{exc}\n\nRollback incomplete: {rollback}\n\n{transaction.recovery_text()}") from exc
                raise RelocationError(f"{exc}\n\n{transaction.recovery_text()}") from exc
            warning = self._run_relocation_job(owner, "Finalising verified relocation…",
                                               lambda: transaction.finish(self.runtime_paths.config_path))
        except Exception as exc:
            error = f"{exc}\n\n{transaction.recovery_text()}" if committed else str(exc)
        finally:
            if suspended and not committed and transaction.source_restored:
                try:
                    self.repository = GitRepository(source)
                    self.repository_registry.set_active(record.repository_id)
                except (GitError, OSError, subprocess.SubprocessError):
                    self.repository = None
                    self.repository_registry.set_active("")
            if suspended and self.repository is not None:
                self.commit_message.setText(draft)
            self._local_mutation_busy = False
            self.monitor_reconcile.start()
            self._rebuild_recent_menu()
            self._rebuild_start_repositories()
            self._update_repository_state()
            if suspended and self.repository is not None:
                self.refresh_repository()
        if error or warning:
            QMessageBox.warning(owner, app_dialog_title("Relocate Folder"), error or warning)
        if committed:
            self.statusBar().showMessage(f"Repository relocated to {destination}", 8000)
        return committed

    # ---------- repository lifecycle ----------
    def choose_repository(self) -> None:
        start = str(self.repository.root if self.repository else Path.home())
        path = QFileDialog.getExistingDirectory(self, app_dialog_title("Open Repository"), start)
        if path:
            self.open_repository(path)

    def clone_repository(self) -> None:
        if self._git_busy():
            return
        if self.repository is not None:
            start = self.repository.root.parent
        else:
            start = Path.home()
        dialog = CloneRepositoryDialog(self, start)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        repository, destination = dialog.values()
        if not destination.parent.exists():
            QMessageBox.warning(
                self,
                app_dialog_title("Clone Repository"),
                f"The destination parent does not exist:\n\n{destination.parent}",
            )
            return
        git = shutil.which("git")
        if not git:
            self.show_git_error(GitError("Git is not installed or is not available on PATH."))
            return
        self._network_action = "Clone"
        self._network_kind = "clone"
        self._network_args = ["clone", repository, str(destination)]
        self._clone_destination = destination
        self._clone_source = repository
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GIT_TERMINAL_PROMPT", "0")
        self.git_process.setProcessEnvironment(env)
        self.git_process.setWorkingDirectory(str(destination.parent))
        self.git_process.setProgram(git)
        self.git_process.setArguments(["clone", repository, str(destination)])
        self.statusBar().showMessage("Cloning…")
        self.git_process.start()
        self._update_repository_state()

    def initialize_repository(self) -> None:
        path = QFileDialog.getExistingDirectory(self, app_dialog_title("Initialise Repository"), str(Path.home()))
        if not path:
            return
        try:
            repo = GitRepository.init(path)
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            self.show_git_error(exc)
            return
        self._activate_repository(repo)
        self._offer_initialised_repository_remote(repo)

    def _offer_initialised_repository_remote(self, repo: GitRepository) -> None:
        try:
            has_remotes = bool(repo.remotes())
        except GitError:
            has_remotes = False
        if not has_remotes:
            prompt = QMessageBox(self)
            prompt.setWindowTitle(app_dialog_title("Repository Initialised"))
            prompt.setIcon(QMessageBox.Icon.Information)
            prompt.setText("Repository initialised successfully.")
            prompt.setInformativeText("Would you like to configure a remote now?")
            later = prompt.addButton("Later", QMessageBox.ButtonRole.RejectRole)
            add = prompt.addButton("Add Remote…", QMessageBox.ButtonRole.AcceptRole)
            prompt.setDefaultButton(add)
            prompt.exec()
            if prompt.clickedButton() is add:
                self.show_remotes(start_add=True)

    def open_repository(self, path: str | Path, quiet: bool = False) -> None:
        if self._git_busy():
            return
        try:
            repo, initialised = resolve_repository(self, path, allow_initialise=not quiet)
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            if not quiet:
                self.show_git_error(exc)
            return
        if repo is not None:
            self._activate_repository(repo)
            if initialised:
                self._offer_initialised_repository_remote(repo)

    def _activate_repository(self, repo: GitRepository) -> None:
        if self.repository is None or self.repository.root != repo.root:
            self._reset_repository_session()
            self.repository = repo
        registered = self.repository_registry.add_folder(repo.root)
        self.profile_registry.set_membership(
            self.profile_registry.active_profile_id, registered.repository_id, True)
        self.profile_registry.remember_repository(
            self.profile_registry.active_profile_id, registered.repository_id)
        self.repository_registry.set_active(registered.repository_id)
        self._remember_repository(repo.root)
        self._update_repository_state()
        self.refresh_repository()

    def _reset_repository_session(self) -> None:
        """Clear all repository-bound UI before displaying another repository."""
        # Invalidate in-flight read callbacks and detach the previous monitor.
        self._repository_refresh_token += 1
        self._working_refresh_token += 1
        self._diff_token += 1
        self._history_token += 1
        if self.branch_dialog is not None:
            self.branch_dialog.close()
        if self.remotes_dialog is not None:
            self.remotes_dialog.close()
        self.repository = None
        self._set_repository_online_link(None)
        self.repository_registry.set_active("")
        self.monitor_debounce.stop()
        self._configure_repository_monitor()
        self._monitor_signature = ()
        self._selected_change = None
        self._selected_mode = "unstaged"
        self._diff_hunks = []
        self._current_hunk_index = -1
        self._current_changes = []
        self._selected_history_oid = None
        self._selected_history_path = None
        self._diff_context = "changes"
        for widget in (self.changes_tree, self.history_list, self.history_files, self.branch_combo):
            was_blocked = widget.blockSignals(True)
            widget.clear()
            widget.blockSignals(was_blocked)
        self.commit_message.setText(self.default_commit_message)
        self.diff_title.setText("Diff")
        self.diff_view.setPlainText("Select one or more changed files.")
        self._update_hunk_controls()
        self._update_history_buttons()
        self._update_change_buttons()

    def close_repository(self) -> None:
        """Close the current repository session without changing repository data."""
        if self.repository is None or self._git_busy():
            return
        self.profile_registry.remember_repository(self.profile_registry.active_profile_id, "")
        self._reset_repository_session()
        self._rebuild_start_repositories()
        self._update_repository_navigation_actions()
        self._update_repository_state()
        self._save_preferences()

    def refresh_repository(self) -> None:
        repo = self.repository
        if repo is None:
            self._configure_repository_monitor()
            self._update_repository_state()
            return
        self._repository_refresh_token += 1
        token = self._repository_refresh_token
        def load():
            return (repo.status(), repo.history(), repo.branches(), repo.branch())
        def apply(result) -> None:
            if self.repository is not repo or token != self._repository_refresh_token:
                return
            changes, commits, branches, branch = result
            self._populate_changes(changes, preserve_selection=True)
            selected_oid = self._selected_history_oid
            self.history_list.blockSignals(True)
            self.history_list.clear()
            restore_history = None
            for commit in commits:
                item = QListWidgetItem(f"{commit.short_oid}  {commit.subject}\n{commit.author} · {commit.date}")
                item.setData(Qt.ItemDataRole.UserRole, commit.oid)
                self.history_list.addItem(item)
                if selected_oid and commit.oid == selected_oid:
                    restore_history = item
            self.history_list.blockSignals(False)
            if restore_history is not None:
                self.history_list.setCurrentItem(restore_history)
            else:
                self._selected_history_oid = None
                self._selected_history_path = None
                self.history_files.clear()
                self._update_history_buttons()
            self.branch_combo.blockSignals(True)
            self.branch_combo.clear()
            self.branch_combo.addItems(branches)
            if branch in branches:
                self.branch_combo.setCurrentText(branch)
            elif branch:
                self.branch_combo.addItem(branch)
                self.branch_combo.setCurrentText(branch)
            self.branch_combo.blockSignals(False)
            self._configure_repository_monitor()
            self._monitor_signature = tuple((c.path, c.index_status, c.worktree_status, c.original_path) for c in changes)
            self._update_repository_state()
        self._run_background(load, apply)

    def refresh_working_tree(self) -> None:
        repo = self.repository
        if repo is None:
            return
        self._working_refresh_token += 1
        token = self._working_refresh_token
        def apply(changes) -> None:
            if self.repository is not repo or token != self._working_refresh_token:
                return
            self._populate_changes(changes, preserve_selection=True)
            self._monitor_signature = tuple((c.path, c.index_status, c.worktree_status, c.original_path) for c in changes)
            self._update_repository_state()
        self._run_background(repo.status, apply)

    def _populate_changes(self, changes: list[Change], *, preserve_selection: bool) -> None:
        self._current_changes = list(changes)
        selected_keys: set[tuple[str, str]] = set()
        if preserve_selection:
            for change, mode in self._selected_change_entries():
                selected_keys.add((change.path, mode))
            if not selected_keys and self._selected_change is not None:
                selected_keys.add((self._selected_change.path, self._selected_mode))
        expanded: dict[str, bool] = {}
        for i in range(self.changes_tree.topLevelItemCount()):
            old = self.changes_tree.topLevelItem(i)
            data = old.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, str):
                expanded[data] = old.isExpanded()
        scroll = self.diff_view.verticalScrollBar().value()
        self.changes_tree.blockSignals(True)
        self.changes_tree.clear()
        groups = {
            "staged": QTreeWidgetItem(["Staged", ""]),
            "unstaged": QTreeWidgetItem(["Changes", ""]),
            "untracked": QTreeWidgetItem(["Untracked", ""]),
            "conflicted": QTreeWidgetItem(["Conflicts", ""]),
        }
        for key, item in groups.items():
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            item.setData(0, Qt.ItemDataRole.UserRole, key)
        for change in changes:
            if change.conflicted:
                self._add_change_item(groups["conflicted"], change, "conflicted")
            else:
                if change.staged:
                    self._add_change_item(groups["staged"], change, "staged")
                if change.unstaged:
                    self._add_change_item(groups["unstaged"], change, "unstaged")
                if change.untracked:
                    self._add_change_item(groups["untracked"], change, "untracked")
        restore_items: list[QTreeWidgetItem] = []
        for key in ("conflicted", "staged", "unstaged", "untracked"):
            group = groups[key]
            if not group.childCount():
                continue
            group.setText(0, f"{group.text(0)} ({group.childCount()})")
            self.changes_tree.addTopLevelItem(group)
            group.setExpanded(expanded.get(key, True))
            for index in range(group.childCount()):
                child = group.child(index)
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if data and (data[0].path, data[1]) in selected_keys:
                    restore_items.append(child)
        self.changes_tree.blockSignals(False)
        if restore_items:
            self.changes_tree.clearSelection()
            for item in restore_items:
                item.setSelected(True)
            if self._diff_context == "changes":
                self._change_selected()
                repo = self.repository
                QTimer.singleShot(0, lambda value=scroll: self.diff_view.verticalScrollBar().setValue(value)
                                  if self.repository is repo else None)
            else:
                self._change_selected(update_diff=False)
        else:
            self._selected_change = None
            self._diff_hunks = []
            self._current_hunk_index = -1
            if self._diff_context == "changes":
                self.diff_title.setText("Diff")
                self.diff_view.setPlainText("Working tree clean." if not changes else "Select one or more changed files.")
            self._update_hunk_controls()
            self._update_change_buttons()

    def _repository_fs_event(self, _path: str) -> None:
        if self.repository is not None:
            self.monitor_debounce.start()

    def _auto_refresh_working_tree(self) -> None:
        if self.repository is None:
            return
        if self._git_busy():
            self.monitor_debounce.start(700)
            return
        self.refresh_working_tree()
        self._configure_repository_monitor()

    def _reconcile_repository_monitor(self) -> None:
        if self.repository is None or self._git_busy():
            return
        self._configure_repository_monitor()
        try:
            signature = self.repository.status_signature()
        except GitError:
            return
        if signature != self._monitor_signature:
            self.monitor_debounce.start()

    def _configure_repository_monitor(self) -> None:
        root = self.repository.root if self.repository is not None else None
        current = self.repository_watcher.directories() + self.repository_watcher.files()
        if current:
            self.repository_watcher.removePaths(current)
        self._watched_root = root
        if root is None or not root.is_dir():
            return
        paths: list[str] = []
        for directory, dirs, _files in os.walk(root):
            dirs[:] = [name for name in dirs if name != ".git"]
            paths.append(str(Path(directory)))
        try:
            git_dir = self.repository.git_dir()
            for name in ("HEAD", "index", "MERGE_HEAD", "REBASE_HEAD"):
                path = git_dir / name
                if path.exists():
                    paths.append(str(path))
        except (GitError, OSError):
            pass
        if paths:
            # Keep native watchers bounded; the periodic Git status reconciliation is the fallback.
            self.repository_watcher.addPaths(paths[:2048])

    def _add_change_item(self, parent: QTreeWidgetItem, change: Change, mode: str) -> None:
        state = "??" if change.untracked else f"{change.index_status}{change.worktree_status}"
        item = QTreeWidgetItem([change.path, state])
        item.setData(0, Qt.ItemDataRole.UserRole, (change, mode))
        parent.addChild(item)

    def _git_busy(self) -> bool:
        return self._local_mutation_busy or self.git_process.state() != QProcess.ProcessState.NotRunning

    def _update_window_title(self) -> None:
        if self.repository is not None:
            self.setWindowTitle(f"{self.repository.name} — {APP_NAME} {APP_VERSION}")
        else:
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")

    def _update_repository_state(self) -> None:
        self._update_window_title()
        has_repo = self.repository is not None
        busy = self._git_busy()
        remotes = []
        if has_repo:
            try:
                remotes = self.repository.remotes()
            except GitError:
                remotes = []
        has_remotes = bool(remotes)
        self._set_repository_online_link(select_remote_web_url(remotes))
        self.open_action.setEnabled(not busy)
        self.clone_action.setEnabled(not busy)
        self.init_action.setEnabled(not busy)
        if hasattr(self, "recent_menu"):
            self.recent_menu.setEnabled(not busy)
        self.manage_repositories_action.setEnabled(not busy)
        self.profile_menu.setEnabled(not busy)
        self.brand_logo.setEnabled(not busy)
        self.start_logo.setEnabled(not busy)
        self._update_repository_navigation_actions()
        self._update_profile_navigation_actions()
        for action in (self.close_repository_action, self.refresh_action, self.open_folder_action, self.branches_action, self.identity_action, self.authentication_action, self.stage_all_action, self.unstage_all_action, self.focus_changes_action, self.focus_diff_action, self.focus_history_action):
            action.setEnabled(has_repo and not busy)
        self.remotes_action.setEnabled(has_repo and not busy)
        for action in (self.fetch_action, self.pull_action, self.push_action):
            action.setEnabled(has_repo and has_remotes and not busy)
        self.branch_combo.setEnabled(has_repo and not busy)
        if self.branch_dialog is not None:
            self.branch_dialog.setEnabled(has_repo and not busy)
        if self.remotes_dialog is not None:
            self.remotes_dialog.setEnabled(has_repo and not busy)
        self.commit_message.setEnabled(has_repo and not busy)
        self._update_commit_state()
        if hasattr(self, "central_stack"):
            self.central_stack.setCurrentWidget(self.workspace_page if has_repo else self.start_page)
        if hasattr(self, "start_open_button"):
            for button in (self.start_open_button, self.start_clone_button, self.start_init_button, self.start_manage_repositories_button):
                button.setEnabled(not busy)
        if not has_repo:
            self._current_changes = []
            self.repo_label.setText("No repository open")
            self.repo_path_label.setText("")
            self.branch_state_label.setText("")
            self.branch_combo.clear()
            self.changes_tree.clear()
            self.history_list.clear()
            self.history_files.clear()
            self._selected_history_oid = None
            self._selected_history_path = None
            self.diff_view.setPlainText("Open a Git repository to begin.")
            if busy:
                self.statusBar().showMessage("Cloning…" if self._network_kind == "clone" else f"{self._network_action or 'Git operation'} in progress…")
            else:
                self.statusBar().showMessage("Ready")
            self._update_change_buttons()
            return
        try:
            summary = self.repository.branch_summary()
        except GitError:
            summary = self.repository.branch()
        self.repo_label.setText(self.repository.name)
        self.repo_path_label.setText(str(self.repository.root))
        self.repo_path_label.setToolTip(str(self.repository.root))
        self.branch_state_label.setText(summary)
        if busy:
            self.statusBar().showMessage("Cloning…" if self._network_kind == "clone" else f"{self._network_action or 'Git operation'} in progress…")
        else:
            self.statusBar().showMessage(summary)
        self._update_change_buttons()

    # ---------- selection / diffs ----------
    def _selected_change_entries(self) -> list[tuple[Change, str]]:
        result: list[tuple[Change, str]] = []
        for item in self.changes_tree.selectedItems():
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple) and len(data) == 2 and isinstance(data[0], Change):
                result.append((data[0], str(data[1])))
        return result

    @staticmethod
    def _unique_paths(entries: list[tuple[Change, str]], modes: set[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for change, mode in entries:
            if mode in modes and change.path not in seen:
                seen.add(change.path)
                result.append(change.path)
        return result

    def _change_selected(self, *, update_diff: bool = True) -> None:
        if update_diff:
            self._diff_context = "changes"
            self._diff_token += 1
        entries = self._selected_change_entries()
        self._selected_change = None
        self._diff_hunks = []
        self._current_hunk_index = -1
        if not entries:
            if update_diff:
                self.diff_title.setText("Diff")
                self.diff_view.setPlainText("Select one or more changed files." if self._current_changes else "Working tree clean.")
            self._update_hunk_controls()
            self._update_change_buttons()
            return
        change, mode = entries[0]
        self._selected_change = change
        self._selected_mode = mode
        if len(entries) > 1:
            if update_diff:
                counts = {mode: sum(1 for _change, selected_mode in entries if selected_mode == mode) for mode in {entry_mode for _change, entry_mode in entries}}
                labels = {"staged": "staged", "unstaged": "changed", "untracked": "untracked", "conflicted": "conflicted"}
                detail = " · ".join(f"{counts[mode]} {labels.get(mode, mode)}" for mode in ("staged", "unstaged", "untracked", "conflicted") if counts.get(mode))
                self.diff_title.setText(f"{len(entries)} selected" + (f" · {detail}" if detail else ""))
                self.diff_view.setPlainText("Select one file to inspect its diff or work with individual hunks.")
            self._update_hunk_controls()
            self._update_change_buttons()
            return
        if update_diff:
            token = self._diff_token
            repo = self.repository
            label = {"unstaged": "Working diff", "staged": "Staged diff", "untracked": "Untracked", "conflicted": "Conflict"}.get(mode, mode.capitalize())
            paths = f"{change.original_path} → {change.path}" if change.original_path else change.path
            self.diff_title.setText(f"{label} — {paths}")
            self.diff_view.setPlainText("Loading diff…")
            if repo is not None:
                def load_diff():
                    return repo.diff(change, mode), repo.diff_hunks(change, mode)
                def apply_diff(result) -> None:
                    if token != self._diff_token or self.repository is not repo or self._diff_context != "changes":
                        return
                    current = self._selected_change_entries()
                    if len(current) != 1 or current[0][0].path != change.path or current[0][1] != mode:
                        return
                    text, hunks = result
                    self._diff_hunks = hunks
                    self._current_hunk_index = 0 if hunks else -1
                    self.diff_view.setPlainText(text)
                    self._update_hunk_controls()
                self._run_background(load_diff, apply_diff, on_error=lambda exc: self.diff_view.setPlainText(str(exc))
                                     if token == self._diff_token and self._diff_context == "changes" else None)
        self._update_hunk_controls()
        self._update_change_buttons()

    def _history_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        self._diff_context = "history"
        self._history_token += 1
        was_blocked = self.history_files.blockSignals(True)
        self.history_files.clear()
        self.history_files.blockSignals(was_blocked)
        self._selected_history_oid = None
        self._selected_history_path = None
        self._update_history_buttons()
        if current is None or self.repository is None:
            self.diff_title.setText("Diff")
            self.diff_view.setPlainText("Select a commit to inspect its diff.")
            return
        self._selected_change = None
        self._diff_hunks = []
        self._current_hunk_index = -1
        self._update_hunk_controls()
        self._update_change_buttons()
        oid = current.data(Qt.ItemDataRole.UserRole)
        if not oid:
            return
        self._selected_history_oid = str(oid)
        repo = self.repository
        token = self._history_token
        self.diff_title.setText(f"Commit {str(oid)[:12]} — {current.text().splitlines()[0].split("  ", 1)[-1]}")
        self.diff_view.setPlainText("Loading commit…")
        def load():
            return repo.show_commit(str(oid)), repo.commit_files(str(oid))
        def apply(result) -> None:
            if self.repository is not repo or token != self._history_token or self._selected_history_oid != str(oid):
                return
            text, files = result
            self.history_files.clear()
            for changed in files:
                display = f"{changed.original_path} → {changed.path}" if changed.original_path else changed.path
                item = QTreeWidgetItem([changed.status, display])
                item.setData(0, Qt.ItemDataRole.UserRole, changed.path)
                self.history_files.addTopLevelItem(item)
            if self._diff_context == "history":
                self.diff_view.setPlainText(text)
            self._update_history_buttons()
        self._run_background(load, apply, on_error=lambda exc: self.diff_view.setPlainText(str(exc))
                             if token == self._history_token and self._diff_context == "history" else None)

    def _history_file_selected(self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None) -> None:
        self._diff_context = "history"
        self._selected_history_path = None
        if current is None or self.repository is None or not self._selected_history_oid:
            self._update_history_buttons(); return
        path = current.data(0, Qt.ItemDataRole.UserRole)
        if not path:
            self._update_history_buttons(); return
        oid = self._selected_history_oid
        self._selected_history_path = str(path)
        repo = self.repository
        self._history_token += 1
        token = self._history_token
        self.diff_title.setText(f"Commit {oid[:12]} → {self._selected_history_path}")
        self.diff_view.setPlainText("Loading commit file…")
        def apply(text) -> None:
            if self.repository is repo and token == self._history_token and self._selected_history_oid == oid and self._selected_history_path == str(path) and self._diff_context == "history":
                self.diff_view.setPlainText(text)
        self._run_background(lambda: repo.show_commit_file(oid, str(path)), apply, on_error=lambda exc: self.diff_view.setPlainText(str(exc))
                             if token == self._history_token and self._diff_context == "history" and self._selected_history_path == str(path) else None)
        self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        busy = self._git_busy()
        self.restore_history_file_button.setEnabled(bool(self.repository and self._selected_history_oid and self._selected_history_path and not busy))
        self.revert_commit_button.setEnabled(bool(self.repository and self._selected_history_oid and not busy))

    def _update_commit_state(self) -> None:
        staged_count = len({change.path for change in self._current_changes if change.staged and not change.conflicted})
        busy = self._git_busy()
        has_message = bool(self.commit_message.text().strip()) if hasattr(self, "commit_message") else False
        can_commit = bool(self.repository and not busy and staged_count and has_message)
        if hasattr(self, "commit_button"):
            self.commit_button.setText(f"Commit {staged_count} file" + ("s" if staged_count != 1 else "") if staged_count else "Commit Staged")
            self.commit_button.setEnabled(can_commit)
        if hasattr(self, "commit_action"):
            self.commit_action.setText(f"Commit {staged_count} file" + ("s" if staged_count != 1 else "") if staged_count else "Commit Staged")
            self.commit_action.setEnabled(can_commit)

    def _update_change_buttons(self) -> None:
        entries = self._selected_change_entries()
        has_repo = self.repository is not None and not self._git_busy()
        can_stage = has_repo and bool(self._unique_paths(entries, {"unstaged", "untracked", "conflicted"}))
        can_unstage = has_repo and bool(self._unique_paths(entries, {"staged"}))
        can_discard = has_repo and bool(entries) and all(mode in {"unstaged", "untracked"} for _change, mode in entries)
        can_resolve = has_repo and len(entries) == 1 and entries[0][1] == "conflicted"
        stage_count = len(self._unique_paths(entries, {"unstaged", "untracked", "conflicted"}))
        unstage_count = len(self._unique_paths(entries, {"staged"}))
        discard_count = len({change.path for change, _mode in entries}) if can_discard else 0
        self.stage_button.setText(f"Stage {stage_count}" if stage_count > 1 else "Stage")
        self.unstage_button.setText(f"Unstage {unstage_count}" if unstage_count > 1 else "Unstage")
        self.discard_button.setText(f"Discard {discard_count}…" if discard_count > 1 else "Discard…")
        self.stage_button.setEnabled(can_stage)
        self.unstage_button.setEnabled(can_unstage)
        self.discard_button.setEnabled(can_discard)
        self.stage_action.setEnabled(can_stage)
        self.unstage_action.setEnabled(can_unstage)
        self.discard_action.setEnabled(can_discard)
        self.resolve_conflict_action.setEnabled(can_resolve)
        self._update_hunk_controls()
        self._update_history_buttons()
        self._update_commit_state()

    def _update_hunk_controls(self) -> None:
        count = len(self._diff_hunks)
        valid = 0 <= self._current_hunk_index < count
        self.hunk_label.setText(f"Hunk {self._current_hunk_index + 1} of {count}" if valid else "No hunk")
        self.hunk_controls.setVisible(bool(count))
        self.previous_hunk_button.setEnabled(valid and self._current_hunk_index > 0)
        self.next_hunk_button.setEnabled(valid and self._current_hunk_index + 1 < count)
        busy = self._git_busy()
        can_stage = valid and not busy and self._selected_mode == "unstaged"
        can_unstage = valid and not busy and self._selected_mode == "staged"
        self.stage_hunk_button.setEnabled(can_stage)
        self.unstage_hunk_button.setEnabled(can_unstage)
        self.stage_hunk_action.setEnabled(can_stage)
        self.unstage_hunk_action.setEnabled(can_unstage)

    def _move_hunk(self, offset: int) -> None:
        if not self._diff_hunks:
            return
        self._current_hunk_index = max(0, min(len(self._diff_hunks) - 1, self._current_hunk_index + offset))
        header = self._diff_hunks[self._current_hunk_index].header
        document = self.diff_view.document()
        block = document.begin()
        while block.isValid():
            if block.text() == header:
                cursor = self.diff_view.textCursor()
                cursor.setPosition(block.position())
                self.diff_view.setTextCursor(cursor)
                self.diff_view.centerCursor()
                break
            block = block.next()
        self._update_hunk_controls()

    def stage_selected_hunk(self) -> None:
        if self.repository is None or not (0 <= self._current_hunk_index < len(self._diff_hunks)):
            return
        try:
            self.repository.stage_hunk(self._diff_hunks[self._current_hunk_index])
        except GitError as exc:
            self.show_git_error(exc)
            return
        self.refresh_working_tree()

    def unstage_selected_hunk(self) -> None:
        if self.repository is None or not (0 <= self._current_hunk_index < len(self._diff_hunks)):
            return
        try:
            self.repository.unstage_hunk(self._diff_hunks[self._current_hunk_index])
        except GitError as exc:
            self.show_git_error(exc)
            return
        self.refresh_working_tree()

    # ---------- change actions ----------
    def stage_selected(self) -> None:
        if self.repository is None:
            return
        paths = self._unique_paths(self._selected_change_entries(), {"unstaged", "untracked", "conflicted"})
        if not paths:
            return
        try:
            self.repository.stage_many(paths)
        except GitError as exc:
            self.show_git_error(exc); return
        self.refresh_working_tree()

    def unstage_selected(self) -> None:
        if self.repository is None:
            return
        paths = self._unique_paths(self._selected_change_entries(), {"staged"})
        if not paths:
            return
        try:
            self.repository.unstage_many(paths)
        except GitError as exc:
            self.show_git_error(exc); return
        self.refresh_working_tree()

    def stage_all(self) -> None:
        if self.repository is None:
            return
        try:
            self.repository.stage_all()
        except GitError as exc:
            self.show_git_error(exc); return
        self.refresh_working_tree()

    def unstage_all(self) -> None:
        if self.repository is None:
            return
        try:
            self.repository.unstage_all()
        except GitError as exc:
            self.show_git_error(exc); return
        self.refresh_working_tree()

    def discard_selected(self) -> None:
        if self.repository is None:
            return
        entries = self._selected_change_entries()
        if not entries or not all(mode in {"unstaged", "untracked"} for _change, mode in entries):
            return
        changes: list[Change] = []
        seen: set[str] = set()
        for change, _mode in entries:
            if change.path not in seen:
                seen.add(change.path); changes.append(change)
        paths = "\n".join(f"• {change.path}" for change in changes[:12])
        if len(changes) > 12:
            paths += f"\n• …and {len(changes) - 12} more"
        warning = (
            f"Discard the selected {len(changes)} path(s)?\n\n{paths}\n\n"
            "Tracked working changes will be restored and untracked paths will be permanently deleted. "
            "Uncommitted work may be lost."
        )
        answer = QMessageBox.warning(
            self, app_dialog_title("Discard Changes"), warning,
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Discard:
            return
        try:
            self.repository.discard_many(changes)
        except GitError as exc:
            self.show_git_error(exc); return
        self.refresh_working_tree()

    def resolve_selected_conflict(self) -> None:
        entries = self._selected_change_entries()
        if self.repository is None or len(entries) != 1 or entries[0][1] != "conflicted":
            return
        ConflictDialog(self, entries[0][0]).exec()

    def restore_history_file(self) -> None:
        if self.repository is None or not self._selected_history_oid or not self._selected_history_path:
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle(app_dialog_title("Restore File"))
        prompt.setIcon(QMessageBox.Icon.Warning)
        prompt.setText(f"Restore this file from commit {self._selected_history_oid[:12]}?")
        prompt.setInformativeText(
            f"{self._selected_history_path}\n\nThis writes the historical contents into the working tree "
            "but does not commit them automatically."
        )
        restore_button = prompt.addButton("Restore", QMessageBox.ButtonRole.DestructiveRole)
        prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.exec()
        if prompt.clickedButton() is not restore_button:
            return
        repo = self.repository
        path = self._selected_history_path
        oid = self._selected_history_oid
        self._run_mutation_background("Restore File", lambda: repo.restore_path(path, source=oid))

    def revert_selected_commit(self) -> None:
        if self.repository is None or not self._selected_history_oid:
            return
        answer = QMessageBox.warning(
            self, app_dialog_title("Revert Commit"),
            f"Create a new commit that reverts {self._selected_history_oid[:12]}?\n\n"
            "This preserves existing history. Git may stop for conflict resolution if the revert cannot be applied cleanly.",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Ok:
            return
        repo = self.repository
        oid = self._selected_history_oid
        def completed(output) -> None:
            if output:
                self.statusBar().showMessage(output.splitlines()[0], 8000)
        self._run_mutation_background("Revert Commit", lambda: repo.revert_commit(oid), completed)

    def _set_default_commit_message(self, message: str) -> None:
        previous = self.default_commit_message
        self.default_commit_message = message.strip()[:4096]
        self.ask_commit_message_action.setChecked(not bool(self.default_commit_message))
        self.custom_commit_message_action.setChecked(bool(self.default_commit_message))
        if not self.commit_message.text() or self.commit_message.text() == previous:
            self.commit_message.setText(self.default_commit_message)
        self._save_preferences()

    def ask_commit_message_every_time(self) -> None:
        self._set_default_commit_message("")

    def configure_commit_message(self) -> None:
        message, accepted = QInputDialog.getText(
            self, app_dialog_title("Commit Message"), "Default commit message:",
            QLineEdit.EchoMode.Normal, self.default_commit_message,
        )
        if accepted and message.strip():
            self._set_default_commit_message(message)
        else:
            self.ask_commit_message_action.setChecked(not bool(self.default_commit_message))
            self.custom_commit_message_action.setChecked(bool(self.default_commit_message))

    def commit_staged(self) -> None:
        if self.repository is None:
            return
        message = self.commit_message.text()
        staged_count = len({change.path for change in self._current_changes if change.staged and not change.conflicted})
        if not message.strip() or not staged_count:
            return
        try:
            output = self.repository.commit(message)
        except GitError as exc:
            if GitRepository.is_identity_error(exc):
                prompt = QMessageBox(self)
                prompt.setWindowTitle(app_dialog_title("Git Author Identity Required"))
                prompt.setIcon(QMessageBox.Icon.Warning)
                prompt.setText("Git cannot create this commit because no author name and email are configured.")
                configure = prompt.addButton("Configure Author Identity…", QMessageBox.ButtonRole.AcceptRole)
                prompt.addButton(QMessageBox.StandardButton.Cancel)
                prompt.exec()
                if prompt.clickedButton() is configure and self.show_git_identity():
                    try:
                        output = self.repository.commit(message)
                    except GitError as retry_error:
                        self.show_git_error(retry_error); return
                else:
                    return
            else:
                self.show_git_error(exc); return
        self.commit_message.setText(self.default_commit_message)
        self.statusBar().showMessage(output.splitlines()[0] if output else "Commit created", 8000)
        self.refresh_repository()

    def show_git_identity(self) -> bool:
        if self.repository is None:
            return False
        return GitIdentityDialog(self).exec() == QDialog.DialogCode.Accepted

    def _preferred_remote_name(self) -> str:
        repo = self.repository
        if repo is None:
            return ""
        try:
            branch = repo.branch()
            upstream = repo.branch_upstream(branch)
            if upstream and "/" in upstream:
                return upstream.split("/", 1)[0]
            remotes = repo.remotes()
        except GitError:
            return ""
        if len(remotes) == 1:
            return remotes[0].name
        if any(remote.name == "origin" for remote in remotes):
            return "origin"
        return remotes[0].name if remotes else ""

    def _remote_name_from_args(self, args: list[str]) -> str:
        repo = self.repository
        if repo is None:
            return ""
        try:
            names = {remote.name for remote in repo.remotes()}
        except GitError:
            return ""
        for arg in args[1:]:
            if arg in names:
                return arg
        return ""

    def show_remote_authentication(
        self,
        *,
        preferred_remote: str = "",
        remote_url: str = "",
    ) -> bool:
        if not remote_url and self.repository is None:
            return False
        dialog = RemoteAuthenticationDialog(
            self,
            preferred_remote=preferred_remote or self._preferred_remote_name(),
            remote_url=remote_url,
        )
        dialog.exec()
        return dialog.authenticated

    def _show_remote_authentication_failure(
        self,
        operation: str,
        detail: str,
        *,
        remote_url: str = "",
        preferred_remote: str = "",
        can_retry: bool,
    ) -> bool:
        prompt = QMessageBox(self)
        prompt.setWindowTitle(app_dialog_title("Remote Authentication Required"))
        prompt.setIcon(QMessageBox.Icon.Warning)
        prompt.setText(f"{operation} could not authenticate with the remote host.")
        safe_detail = sanitize_auth_output(detail)
        message = (
            "Git author name/email is separate from remote authentication. "
            "For GitHub remotes, gitten can open GitHub's browser sign-in through GitHub CLI and then "
            "configure system Git to use that credential.\n\n"
            "Existing local commits and working files are unchanged by this failed network operation."
        )
        if safe_detail:
            message += f"\n\nGit reported:\n{safe_detail}"
        prompt.setInformativeText(message)
        authenticate = prompt.addButton("Configure Authentication…", QMessageBox.ButtonRole.AcceptRole)
        prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.exec()
        if prompt.clickedButton() is not authenticate:
            return False
        ready = self.show_remote_authentication(preferred_remote=preferred_remote, remote_url=remote_url)
        if ready and can_retry:
            retry = QMessageBox.question(
                self,
                app_dialog_title(f"Retry {operation}"),
                f"Remote authentication is configured. Retry {operation} now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            return retry == QMessageBox.StandardButton.Yes
        return ready

    # ---------- branches / files ----------
    def _branch_combo_changed(self, _index: int) -> None:
        if self.repository is None:
            return
        branch = self.branch_combo.currentText().strip()
        if not branch or branch == self.repository.branch():
            return
        try:
            self.repository.switch_branch(branch)
        except GitError as exc:
            self.show_git_error(exc)
            self.refresh_repository()
            return
        self.refresh_repository()

    def show_branches(self) -> None:
        if self.repository is None:
            return
        if self.branch_dialog is None:
            self.branch_dialog = BranchDialog(self)
            self.branch_dialog.finished.connect(lambda _result: setattr(self, "branch_dialog", None))
        self.branch_dialog.reload()
        self.branch_dialog.show()
        self.branch_dialog.raise_()
        self.branch_dialog.activateWindow()

    def show_remotes(self, *, start_add: bool = False) -> None:
        if self.repository is None:
            return
        if self.remotes_dialog is None:
            self.remotes_dialog = RemotesDialog(self)
            self.remotes_dialog.finished.connect(lambda _result: setattr(self, "remotes_dialog", None))
        self.remotes_dialog.reload()
        self.remotes_dialog.show()
        self.remotes_dialog.raise_()
        self.remotes_dialog.activateWindow()
        if start_add:
            self.remotes_dialog.add_remote()

    def _open_selected_file(self) -> None:
        entries = self._selected_change_entries()
        if self.repository is None or len(entries) != 1:
            return
        path = (self.repository.root / entries[0][0].path.rstrip("/")).resolve()
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _set_repository_online_link(self, url: str | None) -> None:
        self.repo_online_link.setToolTip(url or "")
        self.repo_online_link.setVisible(bool(url))

    def open_repository_online(self, _link: str = "") -> None:
        """Re-resolve the current repository's remote before opening a browser."""
        repo = self.repository
        try:
            url = select_remote_web_url(repo.remotes()) if repo is not None else None
        except (GitError, OSError, subprocess.SubprocessError):
            url = None
        self._set_repository_online_link(url)
        if url is None:
            return
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.warning(self, app_dialog_title("Visit Online"),
                                "The online repository could not be opened.")

    def open_repository_folder(self) -> None:
        if self.repository is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repository.root)))

    # ---------- network git ----------
    def pull_repository(self) -> None:
        repo = self.repository
        if repo is None:
            return
        try:
            branch = repo.branch()
            local_branches = repo.branches()
            upstream = repo.branch_upstream(branch) if branch in local_branches else None
        except GitError as exc:
            self.show_git_error(exc)
            return
        if upstream is None:
            prompt = QMessageBox(self)
            prompt.setWindowTitle(app_dialog_title("Pull Requires Upstream"))
            prompt.setIcon(QMessageBox.Icon.Information)
            if branch in local_branches:
                prompt.setText(f'The current branch “{branch}” does not have an upstream branch.')
                prompt.setInformativeText(
                    "Open Branches to set its upstream branch, then try Pull again."
                )
            else:
                prompt.setText("The current HEAD is not a local branch that can be pulled.")
                prompt.setInformativeText(
                    "Open Branches to switch to a local branch, then try Pull again."
                )
            open_branches = prompt.addButton("Open Branches…", QMessageBox.ButtonRole.AcceptRole)
            prompt.addButton(QMessageBox.StandardButton.Cancel)
            prompt.exec()
            if prompt.clickedButton() is open_branches:
                self.show_branches()
            return
        self.run_network_git("Pull", ["pull", "--ff-only"])

    def push_repository(self) -> None:
        repo = self.repository
        if repo is None:
            return
        branch = repo.branch()
        try:
            local_branches = repo.branches()
            upstream = repo.branch_upstream(branch) if branch in local_branches else None
            remotes = [remote.name for remote in repo.remotes()]
        except GitError as exc:
            self.show_git_error(exc)
            return
        if branch not in local_branches:
            QMessageBox.warning(
                self, app_dialog_title("Push"),
                "The current HEAD is not a local branch that can be published."
            )
            return
        if upstream is not None:
            self.run_network_git("Push", ["push"])
            return
        if not remotes:
            QMessageBox.information(self, app_dialog_title("Push"), "Configure a remote before publishing this branch.")
            return
        dialog = PublishBranchDialog(self, branch, remotes)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        remote, remote_branch, set_upstream = dialog.values()
        try:
            args = GitRepository.first_push_args(branch, remote, remote_branch, set_upstream=set_upstream)
        except GitError as exc:
            self.show_git_error(exc)
            return
        self.run_network_git("Push", args)

    def run_network_git(self, label: str, args: list[str]) -> None:
        if self.repository is None or self._git_busy():
            return
        self._network_action = label
        self._network_kind = "repository"
        self._network_args = list(args)
        self._clone_destination = None
        self._clone_source = ""
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GIT_TERMINAL_PROMPT", "0")
        self.git_process.setProcessEnvironment(env)
        self.git_process.setWorkingDirectory(str(self.repository.root))
        self.git_process.setProgram(self.repository.git_executable)
        self.git_process.setArguments(["-C", str(self.repository.root), *args])
        self.statusBar().showMessage(f"{label} in progress…")
        self.git_process.start()
        self._update_repository_state()

    def _network_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        stdout = bytes(self.git_process.readAllStandardOutput()).decode("utf-8", "replace").strip()
        stderr = bytes(self.git_process.readAllStandardError()).decode("utf-8", "replace").strip()
        label = self._network_action or "Git operation"
        kind = self._network_kind
        failed_args = list(self._network_args)
        clone_destination = self._clone_destination
        clone_source = self._clone_source
        self._network_action = ""
        self._network_kind = ""
        self._network_args = []
        self._clone_destination = None
        self._clone_source = ""
        detail = "\n".join(x for x in (stdout, stderr) if x).strip()
        if kind == "clone":
            self._update_repository_state()
            if exit_code == 0 and clone_destination is not None:
                self.open_repository(clone_destination)
                self.statusBar().showMessage("Clone completed", 8000)
                if detail:
                    QMessageBox.information(self, app_dialog_title("Clone"), detail)
            else:
                if is_remote_authentication_error(detail):
                    ready = self._show_remote_authentication_failure(
                        "Clone", detail, remote_url=clone_source, can_retry=False,
                    )
                    if ready:
                        self.statusBar().showMessage("Authentication configured. Retry Clone Repository… with a clean destination.", 10000)
                else:
                    QMessageBox.warning(self, app_dialog_title("Clone Failed"), detail or f"Git exited with status {exit_code}.")
            return
        self._update_repository_state()
        self.refresh_repository()
        if self.branch_dialog is not None:
            self.branch_dialog.reload()
        if self.remotes_dialog is not None:
            self.remotes_dialog.reload()
        if exit_code == 0:
            self.statusBar().showMessage(f"{label} completed", 8000)
            if detail:
                QMessageBox.information(self, app_dialog_title(label), detail)
        else:
            if is_remote_authentication_error(detail):
                ready = self._show_remote_authentication_failure(
                    label, detail, preferred_remote=self._remote_name_from_args(failed_args), can_retry=True,
                )
                if ready and failed_args:
                    self.run_network_git(label, failed_args)
            else:
                QMessageBox.warning(self, app_dialog_title(f"{label} Failed"), detail or f"Git exited with status {exit_code}.")

    def _network_error(self, _error: QProcess.ProcessError) -> None:
        if self.git_process.state() == QProcess.ProcessState.NotRunning:
            self._update_repository_state()
        self.statusBar().showMessage("Git process error", 8000)

    # ---------- display/theme/help ----------
    def _display_font(self) -> QFont:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if self.display_font_string:
            restored = QFont()
            if restored.fromString(self.display_font_string):
                font = restored
        return font

    def _display_line_wrap_mode(self):
        return (
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if self.word_wrap else QPlainTextEdit.LineWrapMode.NoWrap
        )

    def _apply_display_preferences(self) -> None:
        if hasattr(self, "diff_view"):
            self.diff_view.setFont(self._display_font())
            self.diff_view.setLineWrapMode(self._display_line_wrap_mode())
        if hasattr(self, "word_wrap_action"):
            self.word_wrap_action.setChecked(self.word_wrap)

    def choose_display_font(self) -> None:
        font, accepted = QFontDialog.getFont(
            self._display_font(), self, app_dialog_title("Display Font")
        )
        if not accepted:
            return
        self.display_font_string = font.toString()
        self._apply_display_preferences()
        self._save_preferences()

    def set_word_wrap(self, enabled: bool) -> None:
        self.word_wrap = bool(enabled)
        self._apply_display_preferences()
        self._save_preferences()

    def set_theme(self, theme: str) -> None:
        if theme not in {"dark", "light", "system"}:
            return
        self.theme = theme
        self._apply_theme()
        self._save_preferences()

    def _apply_theme(self) -> None:
        for action, value in (
            (getattr(self, "theme_dark_action", None), "dark"),
            (getattr(self, "theme_light_action", None), "light"),
            (getattr(self, "theme_system_action", None), "system"),
        ):
            if action is not None:
                action.setChecked(self.theme == value)
        app = QApplication.instance()
        if app is None:
            return
        if self.theme == "system":
            app.setStyleSheet("")
        else:
            path = self.runtime_paths.theme_paths.get(self.theme)
            try:
                app.setStyleSheet(path.read_text(encoding="utf-8") if path else "")
            except OSError:
                app.setStyleSheet("")
        if self.shortcuts_dialog is not None:
            self._apply_shortcuts_dialog_theme(self.shortcuts_dialog)

    def _apply_shortcuts_dialog_theme(self, dialog: QDialog) -> None:
        # Only the supplied Nuxpad dialog-specific rules are transplanted.
        # System appearance and the rest of gitten's shell remain unchanged.
        if self.theme == "system":
            dialog.setStyleSheet("")
            return
        path = self.runtime_paths.resource_root / "styles" / f"keyboard-shortcuts-{self.theme}.qss"
        try:
            dialog.setStyleSheet(path.read_text(encoding="utf-8"))
        except OSError:
            dialog.setStyleSheet("")

    def _git_version_text(self) -> str:
        if self.repository is not None:
            try:
                return self.repository.git_version()
            except (GitError, OSError, subprocess.SubprocessError):
                pass
        git = shutil.which("git")
        if not git:
            return "Git not found on PATH."
        try:
            proc = subprocess.run(
                [git, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return "Git version could not be read."
        return (proc.stdout or proc.stderr).strip() or "Git version could not be read."

    def _shortcut_catalog(self):
        """Discover live menu actions and independently registered window actions."""
        seen_actions = set()

        def collect(menu):
            entries = []
            for action in menu.actions():
                submenu = action.menu()
                if submenu is not None:
                    entries.extend(collect(submenu))
                    continue
                if action.isSeparator() or action in seen_actions:
                    continue
                seen_actions.add(action)
                entries.append((action.text(), action))
            return entries

        catalog = {}
        for action in self.menuBar().actions():
            menu = action.menu()
            if menu is not None:
                catalog[action.text().replace("&", "")] = collect(menu)
        # Action-owned category metadata describes hidden window commands;
        # no list of command names or key sequences is maintained here.
        for action in self.actions():
            if action in seen_actions or action.isSeparator():
                continue
            category = action.property("shortcutMenu")
            if category or action.shortcuts():
                catalog.setdefault(category or "Other", []).append((action.text(), action))
                seen_actions.add(action)
        return catalog

    def show_shortcuts(self) -> None:
        """Show the live shortcut inventory with searchable fuzzy filtering."""
        if self.shortcuts_dialog is not None:
            self.shortcuts_dialog.refresh_shortcuts()
            self.shortcuts_dialog.show()
            self.shortcuts_dialog.raise_()
            self.shortcuts_dialog.activateWindow()
            return

        dialog = QDialog(self)
        dialog.setObjectName("keyboardShortcutsDialog")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.setWindowTitle(app_dialog_title("Keyboard Shortcuts"))
        dialog.setWindowIcon(self.windowIcon())
        dialog.setModal(False)
        dialog.resize(700, 560)

        outer = QVBoxLayout(dialog)
        filter_row = QHBoxLayout()

        search = QLineEdit(dialog)
        search.setPlaceholderText("Search commands or shortcuts")
        search.setClearButtonEnabled(True)
        search.setAccessibleName("Search keyboard shortcuts")

        catalog = self._shortcut_catalog()
        category = QComboBox(dialog)
        category.setObjectName("keyboardShortcutsMenu")
        category.setAccessibleName("Shortcut menu")
        category.addItems(["All", *catalog.keys()])
        category.setCurrentIndex(0)

        filter_row.addWidget(search, 1)
        filter_row.addWidget(QLabel("Menu:", dialog))
        filter_row.addWidget(category)
        outer.addLayout(filter_row)

        rows = []
        table = QTableWidget(0, 2, dialog)
        dialog.table = table
        table.setAlternatingRowColors(True)
        table.setHorizontalHeaderLabels(["Command", "Shortcut"])
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        outer.addWidget(table, 1)

        no_matches = QLabel("No matching shortcuts.", dialog)
        no_matches.setAlignment(Qt.AlignmentFlag.AlignCenter)
        no_matches.hide()
        outer.addWidget(no_matches)

        def apply_filter():
            query = search.text().strip().casefold()
            selected = category.currentText()
            any_visible = False
            for row_index, (
                menu_name,
                _label,
                _shortcut,
                label_search,
                shortcut_tokens_value,
            ) in enumerate(rows):
                row_visible = (
                    (selected == "All" or selected == menu_name)
                    and (
                        not query
                        or query in label_search
                        or any(shortcut_query_matches(query, tokens)
                               for tokens in shortcut_tokens_value)
                    )
                )
                table.setRowHidden(row_index, not row_visible)
                any_visible = any_visible or row_visible
            table.setVisible(any_visible)
            no_matches.setVisible(not any_visible)

        refresh_timer = QTimer(dialog)
        refresh_timer.setSingleShot(True)
        watched_actions = set()

        def refresh_shortcuts():
            catalog = self._shortcut_catalog()
            updated_rows = []
            for menu_name, entries in catalog.items():
                for label, action in entries:
                    if action not in watched_actions:
                        action.changed.connect(refresh_timer.start)
                        watched_actions.add(action)
                    clean_label = label.replace("&", "").replace("…", "").strip()
                    bindings = tuple(dict.fromkeys(
                        text for sequence in action.shortcuts()
                        if (text := sequence.toString(QKeySequence.SequenceFormat.NativeText).strip())
                    ))
                    if not clean_label or not bindings:
                        continue
                    updated_rows.append((
                        menu_name, clean_label, " / ".join(bindings), clean_label.casefold(),
                        tuple(shortcut_tokens(binding) for binding in bindings),
                    ))
            updated_rows.sort(key=lambda row: row[1].casefold())
            if rows != updated_rows:
                rows[:] = updated_rows
                table.setRowCount(len(rows))
                for i, (_menu, label, shortcut, _label_search, _binding_tokens) in enumerate(rows):
                    table.setItem(i, 0, QTableWidgetItem(label))
                    table.setItem(i, 1, QTableWidgetItem(shortcut))
                table.resizeColumnsToContents()
            categories = ["All", *catalog.keys()]
            if [category.itemText(i) for i in range(category.count())] != categories:
                selected = category.currentText()
                category.blockSignals(True)
                category.clear()
                category.addItems(categories)
                category.setCurrentText(selected if selected in categories else "All")
                category.blockSignals(False)
            apply_filter()

        dialog.refresh_shortcuts = refresh_shortcuts
        refresh_timer.timeout.connect(refresh_shortcuts)
        search.textChanged.connect(apply_filter)
        category.currentTextChanged.connect(apply_filter)
        refresh_shortcuts()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok,
            dialog,
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setText("OK")
        buttons.accepted.connect(dialog.close)
        outer.addWidget(buttons)

        dialog.finished.connect(
            lambda _result: setattr(self, "shortcuts_dialog", None)
        )
        self.shortcuts_dialog = dialog
        self._apply_shortcuts_dialog_theme(dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        search.setFocus(Qt.FocusReason.ShortcutFocusReason)


    def open_documentation(self) -> None:
        """Open the local copy of the canonical source-root README.md."""
        readme = self.runtime_paths.documentation_path
        if not readme.is_file():
            QMessageBox.warning(
                self, app_dialog_title("Documentation Not Found"),
                f"The bundled README.md could not be found:\n{readme}",
            )
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(readme))):
            QMessageBox.warning(
                self, app_dialog_title("Documentation"),
                f"The bundled README.md could not be opened:\n{readme}",
            )

    def show_terminology(self) -> None:
        if self.terminology_dialog is not None:
            self.terminology_dialog.show()
            self.terminology_dialog.raise_()
            self.terminology_dialog.activateWindow()
            return
        dialog = GitTerminologyDialog(self)
        dialog.finished.connect(lambda _result: setattr(self, "terminology_dialog", None))
        self.terminology_dialog = dialog
        dialog.show()

    def _github_cli_version_text(self) -> str:
        gh = github_cli_path()
        if not gh:
            return "Not installed"
        try:
            proc = subprocess.run(
                [gh, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", check=False, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return "GitHub CLI version could not be read."
        text = (proc.stdout or proc.stderr).strip()
        return text.splitlines()[0] if text else "GitHub CLI version could not be read."

    def _runtime_git_rows(self) -> tuple[tuple[str, str], ...]:
        git_path = shutil.which("git") or "Not found on PATH"
        return (("Git Version", self._git_version_text()), ("Git executable", git_path))

    def _runtime_rows(self) -> tuple[tuple[str, str], ...]:
        gh_path = github_cli_path() or "Not found on PATH"
        return (
            ("Application", f"{APP_NAME} {APP_VERSION}"),
            ("Runtime", self.runtime_paths.runtime_label),
            ("Python", platform.python_version()),
            ("PyQt6", PYQT_VERSION_STR),
            ("Qt", QT_VERSION_STR),
            *self._runtime_git_rows(),
            ("GitHub CLI", self._github_cli_version_text()),
            ("GitHub CLI executable", gh_path),
            ("Python executable", sys.executable),
            ("Platform", platform.platform()),
            ("Configuration", str(self.runtime_paths.config_path)),
        )

    def show_runtime(self) -> None:
        if self.runtime_dialog is not None:
            for label_text, value in self._runtime_git_rows():
                self.runtime_dialog.git_labels[label_text].setText(value)
            self.runtime_dialog.show(); self.runtime_dialog.raise_(); self.runtime_dialog.activateWindow(); return
        dialog = QDialog(self)
        dialog.setWindowTitle(app_dialog_title("Runtime"))
        dialog.setModal(False)
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        intro = QLabel("Runtime and dependency information for this gitten session.", dialog)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        dialog.git_labels = {}
        for label_text, value in self._runtime_rows():
            name_label = QLabel(f"{label_text}:", dialog)
            name_font = name_label.font()
            name_font.setBold(True)
            name_label.setFont(name_font)
            value_label = QLabel(value, dialog)
            if label_text in ("Git Version", "Git executable"):
                dialog.git_labels[label_text] = value_label
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(name_label, value_label)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        buttons.rejected.connect(dialog.close)
        layout.addWidget(buttons)
        dialog.finished.connect(lambda _result: setattr(self, "runtime_dialog", None))
        self.runtime_dialog = dialog
        dialog.show()

    def show_about(self) -> None:
        """Show the Nuxpad-convention modeless About dialog."""
        if self.about_dialog is not None:
            self.about_dialog.show()
            self.about_dialog.raise_()
            self.about_dialog.activateWindow()
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"About {APP_NAME} {APP_VERSION}")
        dialog.setWindowIcon(self.windowIcon())
        dialog.setModal(False)
        dialog.setMinimumWidth(390)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(10)

        logo_label = QLabel(dialog)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self.runtime_paths.icon_path.is_file():
            pixmap = QPixmap(str(self.runtime_paths.icon_path))
            if not pixmap.isNull():
                logo_label.setPixmap(
                    pixmap.scaled(
                        112,
                        112,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                layout.addWidget(logo_label)

        title = QLabel(f"<h2>{APP_NAME}</h2>", dialog)
        title.setTextFormat(Qt.TextFormat.RichText)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        version = QLabel(f"Version {APP_VERSION}", dialog)
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)

        tagline = QLabel("<b>Friendly. Fast. Focused.</b>", dialog)
        tagline.setTextFormat(Qt.TextFormat.RichText)
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(tagline)

        description = QLabel(
            "A lightweight desktop Git client for reviewing changes, creating commits, "
            "managing repositories and publishing Git history through the system Git implementation.",
            dialog,
        )
        description.setWordWrap(True)
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(description)

        details = QLabel(
            '<a href="https://github.com/pythoine/gitten">https://github.com/pythoine/gitten</a><br>'
            "Built with Python and PyQt6.<br>"
            'Copyright © 2026 Bruno Machado (<a href="https://github.com/brunonlinespace/">brunonlinespace</a>)<br>'
            "Licensed under the GNU General Public License v3 or later.",
            dialog,
        )
        details.setTextFormat(Qt.TextFormat.RichText)
        details.setWordWrap(True)
        details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        details.setOpenExternalLinks(True)
        details.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        layout.addWidget(details)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, parent=dialog)
        buttons.accepted.connect(dialog.close)
        layout.addWidget(buttons)
        dialog.finished.connect(lambda _result: setattr(self, "about_dialog", None))
        self.about_dialog = dialog
        dialog.show()

    def show_git_error(self, error: object) -> None:
        QMessageBox.warning(self, app_dialog_title("Git Error"), str(error))

    def _prepare_shutdown(self) -> bool:
        """Quiesce child Qt objects before QApplication begins final cleanup."""
        if self._shutting_down:
            return True
        self._shutting_down = True
        self.monitor_debounce.stop()
        self.monitor_reconcile.stop()
        self.repository_watcher.blockSignals(True)
        self._working_refresh_token += 1
        self._repository_refresh_token += 1
        self._diff_token += 1
        self._history_token += 1

        # Read-only workers are normally brief, but they must finish while the
        # window and their signal receivers are still valid. If one does not,
        # retain the live window and let the user retry instead of tearing Qt
        # wrappers down underneath it.
        if not self.thread_pool.waitForDone(5000):
            self.repository_watcher.blockSignals(False)
            self.monitor_reconcile.start()
            self._shutting_down = False
            return False

        for worker in self._workers:
            for signal in (worker.signals.result, worker.signals.error):
                try:
                    signal.disconnect()
                except (TypeError, RuntimeError):
                    pass
        self._workers.clear()
        return True

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._local_mutation_busy:
            QMessageBox.information(
                self, app_dialog_title("Git Operation Running"),
                "A local Git recovery operation is still running. Finish it before closing gitten.",
            )
            event.ignore(); return
        if self.git_process.state() != QProcess.ProcessState.NotRunning:
            answer = QMessageBox.question(
                self,
                app_dialog_title("Git Operation Running"),
                "A Git network operation is still running. Stop it and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore(); return
            self.git_process.kill()
            self.git_process.waitForFinished(2000)
        if not self._prepare_shutdown():
            QMessageBox.information(
                self,
                app_dialog_title("Git Operation Running"),
                "A background repository read is still finishing. Try closing gitten again in a moment.",
            )
            event.ignore(); return
        self._save_preferences()
        event.accept()


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gitten", description="Small, focused desktop Git client")
    parser.add_argument("repository", nargs="?", help="Repository or a path inside one")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    app = QApplication(sys.argv[:1] + ([] if argv is None else argv))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(f"{APP_NAME} {APP_VERSION}")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("brunonlinespace")
    app.setDesktopFileName("gitten")
    window = GittenWindow(args.repository)
    window.show()
    exit_code = app.exec()
    # Closing the last window ends the event loop, but QMainWindow is not
    # delete-on-close by default. Destroy it and all Qt children before the
    # QApplication wrapper is released; leaving both to Python frame cleanup
    # can make SIP visit partially destroyed wrappers at process exit.
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return exit_code
