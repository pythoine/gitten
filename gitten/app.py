# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, focused PyQt6 desktop client for everyday Git work."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import (
    PYQT_VERSION_STR, QT_VERSION_STR, QFileSystemWatcher, QObject, QProcess,
    QProcessEnvironment, QRunnable, QThreadPool, QTimer, Qt, QUrl, pyqtSignal, pyqtSlot,
)
from PyQt6.QtGui import (
    QAction, QColor, QDesktopServices, QFontDatabase, QIcon, QKeySequence, QPixmap,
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
    QPushButton,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gitten import APP_NAME, APP_VERSION
from gitten.git_backend import Change, DiffHunk, GitError, GitRepository, Remote
from gitten.github_auth import (
    RemoteAuthTarget, github_cli_path, github_login_args, github_logout_args,
    github_setup_git_args, github_status_args, is_remote_authentication_error,
    parse_github_status, remote_auth_target, sanitize_auth_output,
)
from gitten.runtime_paths import RuntimePaths

MAX_CONFIG_SIZE = 64 * 1024
MAX_RECENT_REPOSITORIES = 10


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
    return f"{subject} — {APP_NAME}"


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
        self.upstream_button = QPushButton("Set Upstream…", self)
        self.unset_upstream_button = QPushButton("Remove Upstream", self)
        refresh = QPushButton("Refresh", self)
        for button in (
            self.switch_button,
            self.new_button,
            self.rename_button,
            self.delete_button,
            self.upstream_button,
            self.unset_upstream_button,
        ):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(refresh)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        self.switch_button.clicked.connect(self.switch_selected)
        self.new_button.clicked.connect(self.create_branch)
        self.rename_button.clicked.connect(self.rename_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.upstream_button.clicked.connect(self.set_upstream_selected)
        self.unset_upstream_button.clicked.connect(self.unset_upstream_selected)
        refresh.clicked.connect(self.reload)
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
        self.unset_upstream_button.setEnabled(is_local and upstream is not None)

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
        self.name_edit.setText(remote.name if remote else "origin")
        self.name_edit.setReadOnly(editing)
        self.url_edit = QLineEdit(self)
        self.url_edit.setText(remote.fetch_url if remote else "")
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
        layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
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
        self.use_global = QPushButton("Use Global Identity", self)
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
            view = QPlainTextEdit(self.tabs); view.setReadOnly(True); view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            view.setPlainText(text if text is not None else "This stage is not available for this conflict.")
            self.tabs.addTab(view, name)
        working = QPlainTextEdit(self.tabs); working.setReadOnly(True); working.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        working.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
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


class GittenWindow(QMainWindow):
    def __init__(self, initial_repository: str | Path | None = None) -> None:
        super().__init__()
        self.runtime_paths = RuntimePaths.detect(Path(__file__).resolve().parents[1] / "main.py")
        self.repository: GitRepository | None = None
        self.recent_repositories: list[str] = []
        self.branch_dialog: BranchDialog | None = None
        self.remotes_dialog: RemotesDialog | None = None
        self.shortcuts_dialog: QDialog | None = None
        self.terminology_dialog: GitTerminologyDialog | None = None
        self.runtime_dialog: QDialog | None = None
        self._selected_change: Change | None = None
        self._selected_mode = "unstaged"
        self._selected_history_oid: str | None = None
        self._selected_history_path: str | None = None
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
        self.git_process.errorOccurred.connect(self._network_error)
        self._diff_hunks: list[DiffHunk] = []
        self._current_hunk_index = -1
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

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(760, 500)
        self.resize(1080, 720)
        if self.runtime_paths.icon_path.is_file():
            self.setWindowIcon(QIcon(str(self.runtime_paths.icon_path)))

        self._load_preferences()
        self._build_ui()
        self._apply_theme()
        self._update_repository_state()

        if initial_repository is not None:
            self.open_repository(initial_repository)
        elif self.last_repository:
            try:
                self.open_repository(self.last_repository, quiet=True)
            except Exception:
                pass

    def _run_background(self, function, on_result, *, on_error=None) -> None:
        worker = GitWorker(function)
        self._workers.append(worker)
        def cleanup() -> None:
            try:
                self._workers.remove(worker)
            except ValueError:
                pass
        def result(value) -> None:
            cleanup(); on_result(value)
        def error(exc) -> None:
            cleanup()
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
        self.theme = "system"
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
        if isinstance(data.get("last_repository"), str):
            self.last_repository = data["last_repository"]
        saved_theme = data.get("theme")
        if saved_theme not in {"dark", "light", "system"}:
            saved_theme = data.get("appimage_theme")
        if saved_theme in {"dark", "light", "system"}:
            self.theme = saved_theme

    def _save_preferences(self) -> None:
        root = self.runtime_paths.config_root
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {
            "last_repository": str(self.repository.root) if self.repository else "",
            "recent_repositories": self.recent_repositories[:MAX_RECENT_REPOSITORIES],
            "theme": self.theme,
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
        self._save_preferences()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self._build_actions()
        self._build_menus()
        self._build_toolbar()

        central = QWidget(self)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(7)

        repo_row = QHBoxLayout()
        self.repo_label = QLabel("No repository open", central)
        font = self.repo_label.font()
        font.setBold(True)
        self.repo_label.setFont(font)
        self.branch_combo = QComboBox(central)
        self.branch_combo.setMinimumWidth(180)
        self.branch_combo.activated.connect(self._branch_combo_changed)
        repo_row.addWidget(self.repo_label, 1)
        repo_row.addWidget(QLabel("Branch:", central))
        repo_row.addWidget(self.branch_combo)
        outer.addLayout(repo_row)

        splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.left_tabs = QTabWidget(splitter)

        changes_page = QWidget(self.left_tabs)
        changes_layout = QVBoxLayout(changes_page)
        changes_layout.setContentsMargins(4, 4, 4, 4)
        self.changes_tree = QTreeWidget(changes_page)
        self.changes_tree.setHeaderLabels(["Changes", "State"])
        self.changes_tree.setRootIsDecorated(True)
        self.changes_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.changes_tree.itemSelectionChanged.connect(self._change_selected)
        self.changes_tree.itemDoubleClicked.connect(lambda _item, _col: self._open_selected_file())
        changes_layout.addWidget(self.changes_tree)
        action_row = QHBoxLayout()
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
        self.left_tabs.addTab(changes_page, "Changes")

        history_page = QWidget(self.left_tabs)
        history_layout = QVBoxLayout(history_page)
        history_layout.setContentsMargins(4, 4, 4, 4)
        self.history_list = QListWidget(history_page)
        self.history_list.currentItemChanged.connect(self._history_selected)
        history_layout.addWidget(self.history_list, 2)
        self.history_files = QTreeWidget(history_page)
        self.history_files.setHeaderLabels(["Status", "Changed File"])
        self.history_files.currentItemChanged.connect(self._history_file_selected)
        history_layout.addWidget(self.history_files, 1)
        history_actions = QHBoxLayout()
        self.restore_history_file_button = QPushButton("Restore File…", history_page)
        self.revert_commit_button = QPushButton("Revert Commit…", history_page)
        self.restore_history_file_button.clicked.connect(self.restore_history_file)
        self.revert_commit_button.clicked.connect(self.revert_selected_commit)
        history_actions.addWidget(self.restore_history_file_button)
        history_actions.addWidget(self.revert_commit_button)
        history_actions.addStretch(1)
        history_layout.addLayout(history_actions)
        self.left_tabs.addTab(history_page, "History")

        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(4, 4, 4, 4)
        self.diff_title = QLabel("Diff", right)
        title_font = self.diff_title.font()
        title_font.setBold(True)
        self.diff_title.setFont(title_font)
        right_layout.addWidget(self.diff_title)
        self.diff_view = QPlainTextEdit(right)
        self.diff_view.setReadOnly(True)
        self.diff_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diff_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.diff_highlighter = DiffHighlighter(self.diff_view.document())
        right_layout.addWidget(self.diff_view, 1)
        hunk_row = QHBoxLayout()
        self.hunk_label = QLabel("No hunk", right)
        self.previous_hunk_button = QPushButton("Previous", right)
        self.next_hunk_button = QPushButton("Next", right)
        self.stage_hunk_button = QPushButton("Stage Hunk", right)
        self.unstage_hunk_button = QPushButton("Unstage Hunk", right)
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
        right_layout.addLayout(hunk_row)
        splitter.addWidget(self.left_tabs)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        outer.addWidget(splitter, 1)

        commit_row = QHBoxLayout()
        self.commit_message = QLineEdit(central)
        self.commit_message.setPlaceholderText("Commit message…")
        self.commit_message.returnPressed.connect(self.commit_staged)
        self.commit_button = QPushButton("Commit Staged", central)
        self.commit_button.clicked.connect(self.commit_staged)
        commit_row.addWidget(self.commit_message, 1)
        commit_row.addWidget(self.commit_button)
        outer.addLayout(commit_row)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar(self))

    def _build_actions(self) -> None:
        self.open_action = QAction("Open Repository…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.choose_repository)
        self.clone_action = QAction("Clone Repository…", self)
        self.clone_action.triggered.connect(self.clone_repository)
        self.init_action = QAction("Initialize Repository…", self)
        self.init_action.triggered.connect(self.initialize_repository)
        self.refresh_action = QAction("Refresh", self)
        self.refresh_action.setShortcut(QKeySequence("F5"))
        self.refresh_action.triggered.connect(self.refresh_repository)
        self.open_folder_action = QAction("Open Repository Folder", self)
        self.open_folder_action.triggered.connect(self.open_repository_folder)
        self.exit_action = QAction("Exit", self)
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.exit_action.triggered.connect(self.close)

        self.fetch_action = QAction("Fetch", self)
        self.fetch_action.triggered.connect(lambda: self.run_network_git("Fetch", ["fetch", "--prune"]))
        self.pull_action = QAction("Pull", self)
        self.pull_action.triggered.connect(lambda: self.run_network_git("Pull", ["pull", "--ff-only"]))
        self.push_action = QAction("Push", self)
        self.push_action.triggered.connect(self.push_repository)
        self.remotes_action = QAction("Remotes…", self)
        self.remotes_action.triggered.connect(self.show_remotes)
        self.branches_action = QAction("Branches…", self)
        self.branches_action.triggered.connect(self.show_branches)
        self.identity_action = QAction("Git Author Identity…", self)
        self.identity_action.triggered.connect(self.show_git_identity)
        self.authentication_action = QAction("Remote Authentication…", self)
        self.authentication_action.triggered.connect(self.show_remote_authentication)

        self.stage_action = QAction("Stage", self)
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
        self.stage_all_action.triggered.connect(self.stage_all)
        self.unstage_all_action = QAction("Unstage All", self)
        self.unstage_all_action.triggered.connect(self.unstage_all)

        self.shortcuts_action = QAction("Keyboard Shortcuts", self)
        self.shortcuts_action.triggered.connect(self.show_shortcuts)
        self.terminology_action = QAction("Git Terminology…", self)
        self.terminology_action.triggered.connect(self.show_terminology)
        self.git_version_action = QAction("Git Version", self)
        self.git_version_action.triggered.connect(self.show_git_version)
        self.runtime_action = QAction("Runtime…", self)
        self.runtime_action.triggered.connect(self.show_runtime)
        self.about_action = QAction(f"About {APP_NAME}", self)
        self.about_action.triggered.connect(self.show_about)

        self.theme_dark_action = QAction("Dark", self, checkable=True)
        self.theme_light_action = QAction("Light", self, checkable=True)
        self.theme_system_action = QAction("System", self, checkable=True)
        for action, value in (
            (self.theme_dark_action, "dark"),
            (self.theme_light_action, "light"),
            (self.theme_system_action, "system"),
        ):
            action.triggered.connect(lambda checked=False, theme=value: self.set_theme(theme))

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.clone_action)
        file_menu.addAction(self.init_action)
        self.recent_menu = file_menu.addMenu("Recent Repositories")
        self._rebuild_recent_menu()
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
        repo_menu.addSeparator()
        repo_menu.addAction(self.branches_action)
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

        view_menu = self.menuBar().addMenu("&View")
        self.theme_menu = view_menu.addMenu("Theme")
        self.theme_menu.addActions([self.theme_dark_action, self.theme_light_action, self.theme_system_action])

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(self.shortcuts_action)
        help_menu.addAction(self.terminology_action)
        help_menu.addSeparator()
        help_menu.addAction(self.git_version_action)
        help_menu.addAction(self.runtime_action)
        help_menu.addSeparator()
        help_menu.addAction(self.about_action)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Repository", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)
        for action in (self.open_action, self.refresh_action, self.fetch_action, self.pull_action, self.push_action):
            toolbar.addAction(action)

    def _rebuild_recent_menu(self) -> None:
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        valid = [path for path in self.recent_repositories if Path(path).exists()]
        if not valid:
            action = self.recent_menu.addAction("No recent repositories")
            action.setEnabled(False)
            return
        for path in valid:
            action = self.recent_menu.addAction(path)
            action.triggered.connect(lambda checked=False, value=path: self.open_repository(value))
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("Clear Recent Repositories")
        clear.triggered.connect(self.clear_recent_repositories)

    def clear_recent_repositories(self) -> None:
        self.recent_repositories.clear()
        self._rebuild_recent_menu()
        self._save_preferences()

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
        path = QFileDialog.getExistingDirectory(self, app_dialog_title("Initialize Repository"), str(Path.home()))
        if not path:
            return
        try:
            repo = GitRepository.init(path)
        except GitError as exc:
            self.show_git_error(exc)
            return
        self.repository = repo
        self._remember_repository(repo.root)
        self.refresh_repository()
        try:
            has_remotes = bool(repo.remotes())
        except GitError:
            has_remotes = False
        if not has_remotes:
            prompt = QMessageBox(self)
            prompt.setWindowTitle(app_dialog_title("Repository Initialized"))
            prompt.setIcon(QMessageBox.Icon.Information)
            prompt.setText("Repository initialized successfully.")
            prompt.setInformativeText("Would you like to configure a remote now?")
            later = prompt.addButton("Later", QMessageBox.ButtonRole.RejectRole)
            add = prompt.addButton("Add Remote…", QMessageBox.ButtonRole.AcceptRole)
            prompt.setDefaultButton(add)
            prompt.exec()
            if prompt.clickedButton() is add:
                self.show_remotes(start_add=True)

    def open_repository(self, path: str | Path, quiet: bool = False) -> None:
        try:
            repo = GitRepository(path)
        except (GitError, OSError) as exc:
            if not quiet:
                self.show_git_error(exc)
            return
        self.repository = repo
        self._remember_repository(repo.root)
        self.refresh_repository()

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
        selected_keys: set[tuple[str, str]] = set()
        active_tab = self.left_tabs.currentIndex()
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
            if active_tab == 0:
                self._change_selected()
                QTimer.singleShot(0, lambda value=scroll: self.diff_view.verticalScrollBar().setValue(value))
            else:
                self._change_selected(update_diff=False)
                self.left_tabs.setCurrentIndex(active_tab)
        else:
            self._selected_change = None
            self._diff_hunks = []
            self._current_hunk_index = -1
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

    def _update_repository_state(self) -> None:
        has_repo = self.repository is not None
        busy = self._git_busy()
        has_remotes = False
        if has_repo:
            try:
                has_remotes = bool(self.repository.remotes())
            except GitError:
                has_remotes = False
        self.open_action.setEnabled(not busy)
        self.clone_action.setEnabled(not busy)
        self.init_action.setEnabled(not busy)
        if hasattr(self, "recent_menu"):
            self.recent_menu.setEnabled(not busy)
        for action in (self.refresh_action, self.open_folder_action, self.branches_action, self.identity_action, self.authentication_action, self.stage_all_action, self.unstage_all_action):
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
        self.commit_button.setEnabled(has_repo and not busy)
        if not has_repo:
            self.repo_label.setText("No repository open")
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
        self.repo_label.setText(f"{self.repository.name}  —  {self.repository.root}")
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
        entries = self._selected_change_entries()
        self._selected_change = None
        self._diff_hunks = []
        self._current_hunk_index = -1
        if not entries:
            self._update_hunk_controls()
            self._update_change_buttons()
            return
        change, mode = entries[0]
        self._selected_change = change
        self._selected_mode = mode
        if len(entries) > 1:
            if update_diff:
                self.diff_title.setText(f"{len(entries)} changes selected")
                self.diff_view.setPlainText(
                    "Batch selection. Stage, Unstage or Discard will operate on the eligible selected paths.\n\n"
                    "Select a single file to inspect its diff or work with individual hunks."
                )
                self.left_tabs.setCurrentIndex(0)
            self._update_hunk_controls()
            self._update_change_buttons()
            return
        if update_diff:
            self._diff_token += 1
            token = self._diff_token
            repo = self.repository
            label = {"unstaged": "Working diff", "staged": "Staged diff", "untracked": "Untracked", "conflicted": "Conflict"}.get(mode, mode.capitalize())
            paths = f"{change.original_path} → {change.path}" if change.original_path else change.path
            self.diff_title.setText(f"{label} — {paths}")
            self.diff_view.setPlainText("Loading diff…")
            self.left_tabs.setCurrentIndex(0)
            if repo is not None:
                def load_diff():
                    return repo.diff(change, mode), repo.diff_hunks(change, mode)
                def apply_diff(result) -> None:
                    if token != self._diff_token or self.repository is not repo:
                        return
                    current = self._selected_change_entries()
                    if len(current) != 1 or current[0][0].path != change.path or current[0][1] != mode:
                        return
                    text, hunks = result
                    self._diff_hunks = hunks
                    self._current_hunk_index = 0 if hunks else -1
                    self.diff_view.setPlainText(text)
                    self._update_hunk_controls()
                self._run_background(load_diff, apply_diff, on_error=lambda exc: self.diff_view.setPlainText(str(exc)))
        self._update_hunk_controls()
        self._update_change_buttons()

    def _history_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        self.history_files.clear()
        self._selected_history_oid = None
        self._selected_history_path = None
        self._update_history_buttons()
        if current is None or self.repository is None:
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
        self._history_token += 1
        token = self._history_token
        self.diff_title.setText(f"Commit — {str(oid)[:12]}")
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
            self.diff_view.setPlainText(text)
            self._update_history_buttons()
        self._run_background(load, apply, on_error=lambda exc: self.diff_view.setPlainText(str(exc)))

    def _history_file_selected(self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None) -> None:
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
        self.diff_title.setText(f"Commit file — {self._selected_history_path}")
        self.diff_view.setPlainText("Loading commit file…")
        def apply(text) -> None:
            if self.repository is repo and token == self._history_token and self._selected_history_oid == oid and self._selected_history_path == str(path):
                self.diff_view.setPlainText(text)
        self._run_background(lambda: repo.show_commit_file(oid, str(path)), apply, on_error=lambda exc: self.diff_view.setPlainText(str(exc)))
        self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        busy = self._git_busy()
        self.restore_history_file_button.setEnabled(bool(self.repository and self._selected_history_oid and self._selected_history_path and not busy))
        self.revert_commit_button.setEnabled(bool(self.repository and self._selected_history_oid and not busy))

    def _update_change_buttons(self) -> None:
        entries = self._selected_change_entries()
        has_repo = self.repository is not None and not self._git_busy()
        can_stage = has_repo and bool(self._unique_paths(entries, {"unstaged", "untracked", "conflicted"}))
        can_unstage = has_repo and bool(self._unique_paths(entries, {"staged"}))
        can_discard = has_repo and bool(entries) and all(mode in {"unstaged", "untracked"} for _change, mode in entries)
        can_resolve = has_repo and len(entries) == 1 and entries[0][1] == "conflicted"
        self.stage_button.setEnabled(can_stage)
        self.unstage_button.setEnabled(can_unstage)
        self.discard_button.setEnabled(can_discard)
        self.stage_action.setEnabled(can_stage)
        self.unstage_action.setEnabled(can_unstage)
        self.discard_action.setEnabled(can_discard)
        self.resolve_conflict_action.setEnabled(can_resolve)
        self._update_hunk_controls()
        self._update_history_buttons()

    def _update_hunk_controls(self) -> None:
        count = len(self._diff_hunks)
        valid = 0 <= self._current_hunk_index < count
        self.hunk_label.setText(f"Hunk {self._current_hunk_index + 1} of {count}" if valid else "No hunk")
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

    def commit_staged(self) -> None:
        if self.repository is None:
            return
        message = self.commit_message.text()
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
        self.commit_message.clear()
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

    def open_repository_folder(self) -> None:
        if self.repository is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repository.root)))

    # ---------- network git ----------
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

    # ---------- theme/help ----------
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
            return
        path = self.runtime_paths.theme_paths.get(self.theme)
        try:
            app.setStyleSheet(path.read_text(encoding="utf-8") if path else "")
        except OSError:
            app.setStyleSheet("")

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

    def show_git_version(self) -> None:
        QMessageBox.information(self, app_dialog_title("Git Version"), self._git_version_text())

    def show_shortcuts(self) -> None:
        if self.shortcuts_dialog is not None:
            self.shortcuts_dialog.show(); self.shortcuts_dialog.raise_(); self.shortcuts_dialog.activateWindow(); return
        dialog = QDialog(self)
        dialog.setWindowTitle(app_dialog_title("Keyboard Shortcuts"))
        dialog.setModal(False)
        layout = QFormLayout(dialog)
        for key, action in (
            ("Ctrl+O", "Open Repository"),
            ("F5", "Refresh"),
            ("Enter", "Commit when focus is in Commit message"),
            ("Double-click changed file", "Open with desktop default application"),
        ):
            layout.addRow(key, QLabel(action, dialog))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        buttons.rejected.connect(dialog.close)
        layout.addRow(buttons)
        dialog.finished.connect(lambda _result: setattr(self, "shortcuts_dialog", None))
        self.shortcuts_dialog = dialog
        dialog.show()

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

    def _runtime_rows(self) -> tuple[tuple[str, str], ...]:
        git_path = shutil.which("git") or "Not found on PATH"
        gh_path = github_cli_path() or "Not found on PATH"
        return (
            ("Application", f"{APP_NAME} {APP_VERSION}"),
            ("Runtime", self.runtime_paths.runtime_label),
            ("Python", platform.python_version()),
            ("PyQt6", PYQT_VERSION_STR),
            ("Qt", QT_VERSION_STR),
            ("Git", self._git_version_text()),
            ("Git executable", git_path),
            ("GitHub CLI", self._github_cli_version_text()),
            ("GitHub CLI executable", gh_path),
            ("Python executable", sys.executable),
            ("Platform", platform.platform()),
            ("Preferences", str(self.runtime_paths.config_path)),
        )

    def show_runtime(self) -> None:
        if self.runtime_dialog is not None:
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
        for label_text, value in self._runtime_rows():
            value_label = QLabel(value, dialog)
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(f"{label_text}:", value_label)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
        buttons.rejected.connect(dialog.close)
        layout.addWidget(buttons)
        dialog.finished.connect(lambda _result: setattr(self, "runtime_dialog", None))
        self.runtime_dialog = dialog
        dialog.show()

    def show_about(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(app_dialog_title(f"About {APP_NAME}"))
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        icon_label = QLabel(dialog)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self.runtime_paths.icon_path.is_file():
            pixmap = QPixmap(str(self.runtime_paths.icon_path))
            if not pixmap.isNull():
                icon_label.setPixmap(
                    pixmap.scaled(
                        112,
                        112,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        layout.addWidget(icon_label)

        title = QLabel(f"<h2>{APP_NAME}</h2>", dialog)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        version = QLabel(f"Version {APP_VERSION}", dialog)
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)

        description = QLabel(
            "A small, focused desktop Git client for reviewing changes, "
            "creating meaningful checkpoints and publishing Git history.",
            dialog,
        )
        description.setWordWrap(True)
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(description)

        project = QLabel(
            '<a href="https://github.com/pythoine/gitten">gitten project on GitHub</a>',
            dialog,
        )
        project.setOpenExternalLinks(True)
        project.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(project)

        built_on = QLabel(
            f"Built on Python {platform.python_version()} · PyQt6 {PYQT_VERSION_STR} · Qt {QT_VERSION_STR}",
            dialog,
        )
        built_on.setWordWrap(True)
        built_on.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(built_on)
        runtime = QLabel(f"Runtime: {self.runtime_paths.runtime_label}", dialog)
        runtime.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(runtime)

        copyright_label = QLabel(
            '© 2026 Bruno Machado · <a href="https://github.com/brunonlinespace">brunonlinespace</a><br>'
            'Licensed under the GNU GPLv3 or later.',
            dialog,
        )
        copyright_label.setOpenExternalLinks(True)
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(copyright_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, dialog)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def show_git_error(self, error: object) -> None:
        QMessageBox.warning(self, app_dialog_title("Git Error"), str(error))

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
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("brunonlinespace")
    app.setDesktopFileName("gitten")
    window = GittenWindow(args.repository)
    window.show()
    return app.exec()
