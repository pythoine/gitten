#!/usr/bin/env python3
"""Static source-release checks for gitten 0.2.9."""
from __future__ import annotations
import ast
import hashlib
import json
import re
import struct
import sys
import zlib
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1]
ROOT = PROGRAM.parent
SOURCE_MANIFEST = PROGRAM / "SOURCE_MANIFEST.sha256"
EXPECTED_VERSION = "0.2.9"
EXPECTED_REPOSITORY = "https://github.com/pythoine/gitten"
GPL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_json_no_duplicates(path: Path):
    def hook(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                fail(f"duplicate JSON key in {path.name}: {key}")
            result[key] = value
        return result
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=hook)
    except (json.JSONDecodeError, UnicodeError) as exc:
        fail(f"invalid JSON in {path.name}: {exc}")


def validate_png(path: Path) -> None:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        fail("official icon is not a PNG")
    pos = 8
    idat = bytearray()
    ihdr = None
    saw_iend = False
    while pos < len(raw):
        if pos + 12 > len(raw):
            fail("official icon has truncated PNG chunk")
        length = struct.unpack(">I", raw[pos:pos+4])[0]
        ctype = raw[pos+4:pos+8]
        data = raw[pos+8:pos+8+length]
        crc_bytes = raw[pos+8+length:pos+12+length]
        if len(data) != length or len(crc_bytes) != 4:
            fail("official icon has truncated PNG data")
        expected_crc = struct.unpack(">I", crc_bytes)[0]
        actual_crc = zlib.crc32(ctype)
        actual_crc = zlib.crc32(data, actual_crc) & 0xffffffff
        if actual_crc != expected_crc:
            fail(f"official icon PNG CRC mismatch in {ctype!r}")
        if ctype == b"IHDR":
            ihdr = data
        elif ctype == b"IDAT":
            idat.extend(data)
        elif ctype == b"IEND":
            saw_iend = True
            break
        pos += 12 + length
    if ihdr is None or len(ihdr) != 13 or not saw_iend or not idat:
        fail("official icon PNG structure is incomplete")
    width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", ihdr)
    if (width, height) != (1024, 1024) or bit_depth != 8 or color_type != 6 or comp != 0 or filt != 0 or interlace != 0:
        fail(f"official icon must remain 1024x1024 non-interlaced 8-bit RGBA; got {width}x{height}, depth {bit_depth}, color {color_type}, interlace {interlace}")
    try:
        decoded = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        fail(f"official icon PNG IDAT does not decode: {exc}")
    expected_len = height * (1 + width * 4)
    if len(decoded) != expected_len:
        fail(f"official icon decoded byte count mismatch: {len(decoded)} != {expected_len}")


def source_files() -> set[str]:
    result = set()
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel == "gitten/SOURCE_MANIFEST.sha256":
            continue
        if any(part == "__pycache__" for part in path.parts) or path.suffix in {".pyc", ".pyo"}:
            fail(f"Python cache/bytecode present: {rel}")
        result.add(rel)
    return result


def validate_source_manifest() -> None:
    if not SOURCE_MANIFEST.is_file():
        fail("missing gitten/SOURCE_MANIFEST.sha256")
    entries = {}
    for lineno, line in enumerate(SOURCE_MANIFEST.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        if "  " not in line:
            fail(f"malformed source manifest line {lineno}")
        digest, rel = line.split("  ", 1)
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            fail(f"invalid SHA-256 at source manifest line {lineno}")
        pp = Path(rel)
        if pp.is_absolute() or rel.startswith("./") or "\\" in rel or ".." in pp.parts or rel == "gitten/SOURCE_MANIFEST.sha256":
            fail(f"unsafe/ambiguous source manifest path: {rel}")
        if rel in entries:
            fail(f"duplicate source manifest path: {rel}")
        entries[rel] = digest
    actual_files = source_files()
    if set(entries) != actual_files:
        missing = sorted(actual_files - set(entries))
        unexpected = sorted(set(entries) - actual_files)
        fail(f"source manifest coverage mismatch; unlisted={missing}, nonexistent={unexpected}")
    for rel, digest in entries.items():
        actual = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
        if actual != digest:
            fail(f"source manifest hash mismatch: {rel}")


def main() -> int:
    dirs = sorted(p.name for p in ROOT.iterdir() if p.is_dir() and p.name != "__pycache__")
    if dirs != ["gitten"]:
        fail(f"source root must contain exactly one immediate directory gitten/: {dirs}")
    root_py = sorted(p.name for p in ROOT.glob("*.py"))
    root_json = sorted(p.name for p in ROOT.glob("*.json"))
    if root_py != ["main.py"]:
        fail(f"root must contain exactly main.py as its Python file: {root_py}")
    if root_json != ["suite-pythoine-component.json"]:
        fail(f"root must contain exactly suite-pythoine-component.json as its JSON file: {root_json}")
    for path in (ROOT/"README.md", ROOT/"LICENSE", PROGRAM/"requirements.txt", PROGRAM/"__init__.py", PROGRAM/"app.py", PROGRAM/"git_backend.py", PROGRAM/"runtime_paths.py", PROGRAM/"github_auth.py", PROGRAM/"remote_web.py", PROGRAM/"repository_registry.py", PROGRAM/"repository_relocation.py", PROGRAM/"assets/icons/gitten.png"):
        if not path.is_file(): fail(f"missing required file: {path.relative_to(ROOT)}")
    for path in (ROOT/"main.py", PROGRAM/"tools/release_check.py", PROGRAM/"packaging/fedora/build-appimage.sh", PROGRAM/"packaging/fedora/test-appimage.sh", PROGRAM/"packaging/appimage/AppRun", PROGRAM/"portable/run-gitten.sh"):
        if path.stat().st_mode & 0o111 == 0:
            fail(f"required executable bit missing: {path.relative_to(ROOT)}")
    if (PROGRAM/"LICENSE").exists() or (ROOT/"requirements.txt").exists() or (PROGRAM/"docs/README.md").exists():
        fail("duplicate legacy README/licence/dependency location remains")

    data = load_json_no_duplicates(ROOT/"suite-pythoine-component.json")
    expected = {
        "id":"gitten", "name":"gitten", "version":EXPECTED_VERSION,
        "publisher_id":"brunonlinespace", "portable_command":["main.py"],
        "icon":"gitten/assets/icons/gitten.png", "repository":EXPECTED_REPOSITORY,
        "desktop_id":"gitten", "appstream_id":"io.github.brunonlinespace.gitten",
        "component_kind":"extension", "capabilities":{"routing":False,"open":False,"create":False},
        "extensions":[]
    }
    for key, value in expected.items():
        if data.get(key) != value: fail(f"component metadata mismatch for {key}: {data.get(key)!r}")
    if not isinstance(data.get("description"), str) or not data["description"].strip():
        fail("component description missing")
    if "publisher" in data and data["publisher"] != data["publisher_id"]:
        fail("publisher must equal publisher_id when present")

    main_text=(ROOT/"main.py").read_text(encoding="utf-8")
    init_text=(PROGRAM/"__init__.py").read_text(encoding="utf-8")
    try: ast.parse(main_text, filename="main.py")
    except SyntaxError as exc: fail(f"main.py syntax error: {exc}")
    if 'APP_NAME = "gitten"' not in init_text or f'APP_VERSION = "{EXPECTED_VERSION}"' not in init_text or "RELEASE_LABEL" in init_text:
        fail("application version identity mismatch")

    readme=(ROOT/"README.md").read_text(encoding="utf-8")
    declarations=re.findall(r"(?im)^\s*(?:\*\*)?Current release:\s*(?:\*\*)?`?([0-9A-Za-z._+-]+)`?(?:\*\*)?\s*$", readme)
    if len(declarations) != 1 or declarations[0].strip() != EXPECTED_VERSION:
        fail(f"README must contain exactly one Current release: {EXPECTED_VERSION} declaration; got {declarations}")

    if hashlib.sha256((ROOT/"LICENSE").read_bytes()).hexdigest() != GPL_SHA256:
        fail("root LICENSE is not the approved GPLv3 text")
    if (ROOT/"pyproject.toml").exists():
        fail("requirements.txt and pyproject.toml must not coexist")
    if not (PROGRAM/"requirements.txt").read_text(encoding="utf-8").strip():
        fail("requirements.txt is empty")

    validate_png(ROOT/data["icon"])

    app_text=(PROGRAM/"app.py").read_text(encoding="utf-8")
    for stale_url in (
        "https://github.com/brunonlinespace/gitten",
        "https://github.com/brunonlinespace/gitten-pad",
    ):
        if stale_url in app_text:
            fail(f"stale Gitten repository URL remains in live UI: {stale_url}")
    if EXPECTED_REPOSITORY not in app_text:
        fail("canonical Gitten repository URL missing from live About UI")
    if (PROGRAM / "github_release.py").exists() or "GitHub Releases…" in app_text or "Preview Release…" in app_text:
        fail("rejected 0.1.3 GitHub Release integration must not be present in 0.2.2")
    if 'all(mode in {"unstaged", "untracked"} for _change, mode in entries)' not in app_text:
        fail("conflicted-file/multi-select discard UI guard missing")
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
        'class PublishBranchDialog(QDialog)',
        'class NewBranchDialog(QDialog)',
        '["Branch", "Upstream", "Status"]',
        'QPushButton("Upstream…", self)',
            'self.upstream_menu.addAction("Set Upstream…")',
        'self.upstream_menu.addAction("Remove Upstream")',
        'self.push_action.triggered.connect(self.push_repository)',
        'GitRepository.first_push_args',
        'Use File → Clone Repository… to create and open a local copy.',
        'Use Repository → Remotes… to inspect or configure remotes.',
    ):
        if marker not in app_text:
            fail(f"cumulative repository/branch UI contract missing: {marker}")
    for marker in (
        'QFileSystemWatcher(self)', 'self.monitor_debounce.setInterval(350)',
        'def refresh_working_tree(self)', 'class DiffHighlighter(QSyntaxHighlighter)',
        'QAction("Stage Hunk", self)', 'QAction("Unstage Hunk", self)',
        'self.repository.stage_hunk(', 'self.repository.unstage_hunk(',
        'self.theme_menu = view_menu.addMenu("Theme")', 'self.theme = "system"',
        'data.get("appimage_theme")',
    ):
        if marker not in app_text:
            fail(f"cumulative working-changes/theme contract missing: {marker}")
    for forbidden in ("GITTEN_APPIMAGE_THEME", "GITTEN_PAD_APPIMAGE_THEME", 'addMenu("AppImage Theme")'):
        if forbidden in app_text:
            fail(f"obsolete AppImage-only theme UI/runtime remains: {forbidden}")
    for style in (PROGRAM/"assets/styles/breeze-dark.qss", PROGRAM/"assets/styles/breeze-light.qss"):
        if not style.is_file():
            fail(f"missing application-owned theme resource: {style.relative_to(ROOT)}")
    if (PROGRAM/"packaging/appimage/styles").exists():
        fail("obsolete packaging/appimage/styles directory remains")

    backend_text=(PROGRAM/"git_backend.py").read_text(encoding="utf-8")
    for marker in ('["branch", "-d", branch]', '["branch", "--set-upstream-to", remote_branch, branch]', '"--unset-upstream"', '"--set-upstream"', 'class DiffHunk:', 'def diff_hunks(', 'def stage_hunk(', 'def unstage_hunk(', '"apply", "--cached"'):
        if marker not in backend_text:
            fail(f"cumulative branch backend contract missing: {marker}")
    for forbidden in ('["branch", "-D"', '"--force"', '"--force-with-lease"'):
        if forbidden in backend_text or forbidden in app_text:
            fail(f"unauthorised force branch/push behavior found: {forbidden}")

    for marker in (
        'class GitIdentityDialog(QDialog)', 'QAction("Git Author Identity…", self)', 'Git Author Identity Required',
        'class ConflictDialog(QDialog)', 'QAction("Resolve Conflict…", self)', 'Stage as Resolved',
        'QAbstractItemView.SelectionMode.ExtendedSelection', 'self.repository.stage_many(paths)',
        'self.repository.unstage_many(paths)', 'self.repository.discard_many(changes)',
        'self.history_files = QTreeWidget(history_page)', 'QPushButton("Restore File…", history_page)',
        'QPushButton("Revert Commit…", history_page)', 'class GitWorker(QRunnable)',
        'self.thread_pool = QThreadPool(self)', 'self._run_mutation_background("Restore File"',
        'self._run_mutation_background("Revert Commit"',
    ):
        if marker not in app_text:
            fail(f"0.2.2 identity/conflict/recovery/multiselect contract missing: {marker}")
    for marker in (
        'class GitIdentity:', 'def identity(', 'def set_identity(', 'def clear_local_identity(',
        'def stage_many(', 'def unstage_many(', 'def discard_many(',
        'class ConflictStages:', 'def conflict_stages(', 'def operation_state(',
        'def continue_operation(', 'def abort_operation(', 'class CommitFile:',
        'def commit_files(', 'def show_commit_file(', 'def restore_path(', 'def revert_commit(',
    ):
        if marker not in backend_text:
            fail(f"0.2.2 backend contract missing: {marker}")


    auth_text=(PROGRAM/"github_auth.py").read_text(encoding="utf-8")
    for marker in (
        'class RemoteAuthTarget:', 'def remote_auth_target(', 'def github_login_args(',
        'def github_setup_git_args(', 'def github_status_args(', 'def github_logout_args(',
        'def sanitize_auth_output(', 'def parse_github_status(', 'def is_remote_authentication_error(',
    ):
        if marker not in auth_text:
            fail(f"0.2.2 GitHub authentication helper contract missing: {marker}")
    for marker in (
        'class RemoteAuthenticationDialog(QDialog)', 'QAction("Remote Authentication…", self)',
        'QPushButton("Sign in with Browser", self)', 'QPushButton("Check Status", self)',
        'QPushButton("Sign Out…", self)', 'QPushButton("Authenticate GitHub…", self)',
        'env.insert("GH_PROMPT_DISABLED", "1")', 'github_setup_git_args(',
        'Remote Authentication Required', 'Existing local commits and working files are unchanged',
        '("GitHub CLI", self._github_cli_version_text())',
    ):
        if marker not in app_text:
            fail(f"0.2.2 graphical remote-authentication contract missing: {marker}")
    for forbidden in ('Open Git Shell', 'password_edit', 'token_edit'):
        if forbidden in app_text:
            fail(f"shell/secret-entry UI must not be part of 0.2.2: {forbidden}")
    for marker in (
        'self.central_stack = QStackedWidget(self)',
        'QPushButton("Open Repository…", self.start_page)',
        'self.start_recent = QListWidget(recent_panel)',
        'self.start_repositories = QListWidget(repositories_panel)',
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
        'QKeySequence("Ctrl+Shift+/")',
    ):
        if marker not in app_text:
            fail(f"0.2.2 UI/UX refinement contract missing: {marker}")
    if 'self.left_tabs = QTabWidget' in app_text:
        fail("0.2.2 main workspace must not use Changes/History tabs")
    start_body = app_text.split('self.start_page = QWidget(self.central_stack)', 1)[1].split(
        'self.central_stack.addWidget(self.start_page)', 1)[0]
    if 'start_outer.addStretch' in start_body or 'start_outer.addLayout(inventories, 1)' not in start_body:
        fail("0.2.4 start-page top alignment/vertical inventory expansion contract failed")
    toolbar_body = app_text.split('    def _build_toolbar(self) -> None:', 1)[1].split('    def _rebuild_recent_menu(self) -> None:', 1)[0]
    if 'addSeparator()' in toolbar_body or 'spring.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)' not in toolbar_body:
        fail("0.2.2 repository toolbar spacing contract failed")
    for marker in (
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
        '"repositories": self.repository_registry.serialise()',
    ):
        if marker not in app_text:
            fail(f"0.2.2 registered-Repositories contract missing: {marker}")
    for marker in (
        'self.manage_repositories_action.setShortcut(QKeySequence("F9"))',
        'records = self._profile_repositories()',
        'self.exit_action = QAction("Exit", self)',
        'file_menu.addAction(self.refresh_action)\n        file_menu.addSeparator()\n        file_menu.addAction(self.exit_action)',
        'def resolve_repository(',
        'except NotGitRepositoryError as exc:',
    ):
        if marker not in app_text:
            fail(f"0.2.2 repository corrective contract missing: {marker}")
    for forbidden in ('self.repositories_menu =', 'self.repository_action_group ='):
        if forbidden in app_text:
            fail(f"0.2.6 removed Repositories submenu contract remains: {forbidden}")
    for forbidden in ('Ctrl+Alt+O', 'brand_name = QLabel("gitten", brand_widget)'):
        if forbidden in app_text:
            fail(f"0.2.2 superseded presentation remains: {forbidden}")
    # 0.2.6 surgical profile/display/toolbar/shortcut scope.
    for marker in (
        'self.profile_registry = ProfileRegistry()',
        'class ProfilesDialog(QDialog)',
        'self.profile_menu = repo_menu.addMenu("Profile")',
        'self.profile_menu.addAction("Manage Profiles…")',
        'self.brand_logo.clicked.connect(self._show_profile_menu_from_logo)',
        '"profiles": self.profile_registry.serialise()',
        '"active_profile_id": self.profile_registry.active_profile_id',
        'QAction("Display Font…", self)',
        'QAction("Word Wrap", self, checkable=True)',
        'self.remotes_action.setShortcut(QKeySequence("Ctrl+R"))',
        'self.commit_action.setShortcuts([QKeySequence("Ctrl+Enter"), QKeySequence("Ctrl+Return")])',
    ):
        if marker not in app_text:
            fail(f"0.2.6 profile/display/shortcut contract missing: {marker}")
    for marker in (
        'self.previous_profile_action.setShortcut(QKeySequence("Ctrl+Shift+Tab"))',
        'self.next_profile_action.setShortcut(QKeySequence("Ctrl+Tab"))',
        'self.profiles.ordered_profiles()',
        'self.profile_registry.ordered_profiles()',
        'self.add_to_profile_action = self.manage_menu.addAction("Add to Profile…")',
        'for sequence in action.shortcuts()',
    ):
        if marker not in app_text:
            fail(f"0.2.8 agreed corrective missing: {marker}")
    if 'QPushButton("Add Registered…"' in app_text or 'action.shortcut().toString(' in app_text:
        fail("0.2.8 superseded separate button or primary-only shortcut discovery remains")
    if 'self.remotes_action.setShortcut(QKeySequence("Ctrl+Shift+R"))' in app_text:
        fail("0.2.6 superseded Remotes shortcut remains")
    if 'self.setWindowTitle(f"{self.repository.name} — {APP_NAME} {APP_VERSION}")' not in app_text:
        fail("0.2.8 active repository titlebar missing")
    repository_menu = app_text.split('repo_menu = self.menuBar().addMenu("&Repository")', 1)[1].split(
        'changes_menu = self.menuBar().addMenu("&Changes")', 1)[0]
    required_repo_order = (
        'repo_menu.addAction(self.remotes_action)\n'
        '        repo_menu.addAction(self.branches_action)\n'
        '        repo_menu.addSeparator()\n'
        '        self.profile_menu = repo_menu.addMenu("Profile")\n'
        '        self._rebuild_profile_menu()\n'
        '        repo_menu.addSeparator()\n'
        '        repo_menu.addAction(self.identity_action)\n'
        '        repo_menu.addAction(self.authentication_action)'
    )
    if required_repo_order not in repository_menu:
        fail("0.2.6 Repository menu profile placement changed")
    ordered_toolbar = [
        'toolbar.addAction(self.open_action)',
        'toolbar.addAction(self.manage_repositories_action)',
        'toolbar.addWidget(spring)',
        'toolbar.addAction(self.refresh_action)',
        'toolbar.addAction(self.fetch_action)',
        'toolbar.addAction(self.pull_action)',
        'toolbar.addAction(self.push_action)',
    ]
    toolbar_positions = [toolbar_body.find(value) for value in ordered_toolbar]
    if any(position < 0 for position in toolbar_positions) or toolbar_positions != sorted(toolbar_positions):
        fail("0.2.6 toolbar action order changed")

    shortcuts_body = app_text.split('    def show_shortcuts(self) -> None:', 1)[1].split('    def show_terminology(self) -> None:', 1)[0]
    for marker in ('dialog.setObjectName("keyboardShortcutsDialog")', 'dialog.setModal(False)',
                   'dialog.resize(700, 560)', 'search.setPlaceholderText("Search commands or shortcuts")',
                   'category.setObjectName("keyboardShortcutsMenu")',
                   'table = QTableWidget(0, 2, dialog)', 'table.setAlternatingRowColors(True)',
                   'table.setHorizontalHeaderLabels(["Command", "Shortcut"])',
                   'shortcut_query_matches(query, tokens)', 'dialog.show()'):
        if marker not in shortcuts_body:
            fail(f"0.2.2 Nuxpad shortcut-dialog transplant missing: {marker}")
    for theme in ("dark", "light"):
        scope = PROGRAM / "assets/styles" / f"keyboard-shortcuts-{theme}.qss"
        if not scope.is_file() or "QDialog#keyboardShortcutsDialog QTableWidget" not in scope.read_text(encoding="utf-8"):
            fail(f"missing Nuxpad scoped Keyboard Shortcuts theme: {theme}")
    branch_constructor = app_text.split("class BranchDialog(QDialog):", 1)[1].split("    def selected(", 1)[0]
    if ('QPushButton("Refresh", self)' in branch_constructor or 'layout.addWidget(buttons)' in branch_constructor
            or 'row.addWidget(buttons)' not in branch_constructor
            or 'self.upstream_button.setMenu(self.upstream_menu)' not in branch_constructor):
        fail("0.2.2 Branches single-row corrective contract failed")
    for marker in ('self.previous_repository_action.setShortcuts([QKeySequence("Ctrl+Up"), QKeySequence("Ctrl+Left")])',
                   'self.next_repository_action.setShortcuts([QKeySequence("Ctrl+Down"), QKeySequence("Ctrl+Right")])',
                   '("Git Version", self._git_version_text())'):
        if marker not in app_text:
            fail(f"0.2.2 requested shortcut/runtime contract missing: {marker}")
    for marker in ('self.clone_action.setShortcut(QKeySequence("Ctrl+Shift+D"))',
                   'self.open_folder_action.setShortcut(QKeySequence("Ctrl+Shift+O"))',
                   'self.clone_action.triggered.connect(self.clone_repository)',
                   'self.open_folder_action.triggered.connect(self.open_repository_folder)',
                   'help_menu.addAction(self.runtime_action)'):
        if marker not in app_text:
            fail(f"0.2.2 action corrective missing: {marker}")
    for marker in ('self.fetch_action.setShortcut(QKeySequence("Ctrl+F"))',
                   'self.push_action.setShortcut(QKeySequence("Ctrl+P"))',
                   'self.pull_action.setShortcut(QKeySequence("Ctrl+Shift+P"))',
                   'self.stage_action.setShortcut(QKeySequence("Ctrl+S"))',
                   'self.stage_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))'):
        if marker not in app_text:
            fail(f"0.2.4 shortcut remap missing: {marker}")
    if 'self.fetch_action.setShortcut(QKeySequence("Ctrl+Shift+F"))' in app_text:
        fail("0.2.4 superseded Fetch shortcut remains")
    for marker in ('self.pull_action.triggered.connect(self.pull_repository)',
                   'def pull_repository(self) -> None:',
                   'prompt.addButton("Open Branches…", QMessageBox.ButtonRole.AcceptRole)',
                   'self.show_branches()'):
        if marker not in app_text:
            fail(f"0.2.6 actionable Pull contract missing: {marker}")
    remotes_constructor = app_text.split('class RemotesDialog(QDialog):', 1)[1].split(
        '    def selected_remote', 1)[0]
    if 'row.addWidget(buttons)' not in remotes_constructor or 'layout.addWidget(buttons)' in remotes_constructor:
        fail("0.2.6 Remotes Close button is not on the action row")
    manager_constructor = app_text.split('class RepositoriesDialog(QDialog):', 1)[1].split(
        '    def _project_text', 1)[0]
    if 'actions.addWidget(self.buttons)' not in manager_constructor or 'root.addWidget(self.buttons)' in manager_constructor:
        fail("0.2.6 Manage Repositories Open/Close buttons are not on the action row")
    if ('git_version_action' in app_text or 'def show_git_version(' in app_text
            or app_text.count('QKeySequence("Ctrl+Shift+O")') != 1
            or app_text.count('QKeySequence("Ctrl+Shift+D")') != 1):
        fail("0.2.2 redundant Git Version action or shortcut conflict")
    help_body = app_text.split('help_menu = self.menuBar().addMenu("&Help")', 1)[1].split(
        '    def _build_toolbar', 1)[0]
    expected_help = [
        "help_menu.addAction(self.documentation_action)", "help_menu.addSeparator()",
        "help_menu.addAction(self.terminology_action)", "help_menu.addAction(self.shortcuts_action)",
        "help_menu.addSeparator()", "help_menu.addAction(self.github_action)",
        "help_menu.addAction(self.issue_action)", "help_menu.addSeparator()",
        "help_menu.addAction(self.runtime_action)", "help_menu.addAction(self.about_action)",
    ]
    if [line.strip() for line in help_body.splitlines() if line.strip()] != expected_help:
        fail("0.2.2 Help menu order or separators changed")
    for marker in ('self.documentation_action.setShortcut(QKeySequence("F1"))',
                   'self.terminology_action.setShortcut(QKeySequence("Shift+F1"))',
                   'self.documentation_action.triggered.connect(self.open_documentation)',
                   'QDesktopServices.openUrl(QUrl.fromLocalFile(str(readme)))',
                   'QUrl("https://github.com/pythoine/gitten")',
                   'QUrl("https://github.com/pythoine/gitten/issues/new")'):
        if marker not in app_text:
            fail(f"0.2.2 Help action contract missing: {marker}")
    if '(str(source_root / "README.md"), ".")' not in (PROGRAM / "packaging/pyinstaller/gitten.spec").read_text(encoding="utf-8"):
        fail("0.2.2 frozen documentation missing")
    builder = (PROGRAM / "packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")
    if f'APP_VERSION="{EXPECTED_VERSION}"' not in builder:
        fail("AppImage builder version metadata is stale")
    for marker in ('Visit Online…</a>', 'name_row.addWidget(self.repo_label)',
                   'name_row.addWidget(self.repo_online_link)',
                   'self.repo_online_link.setOpenExternalLinks(False)',
                   'self.repo_online_link.linkActivated.connect(self.open_repository_online)',
                   'self._set_repository_online_link(select_remote_web_url(remotes))',
                   'url = select_remote_web_url(repo.remotes()) if repo is not None else None',
                   'self._set_repository_online_link(None)'):
        if marker not in app_text:
            fail(f"0.2.2 repository web-link contract missing: {marker}")
    if ('QApplication.instance().installEventFilter' in app_text
            or 'class RepositoryShortcutFilter(QObject):' not in app_text
            or 'if not isinstance(event, QKeyEvent):' not in app_text
            or 'view.installEventFilter(self._repository_shortcut_filter)' not in app_text):
        fail("0.2.2 repository shortcut filter must be local and type checked")
    about_body = app_text.split('    def show_about(self) -> None:', 1)[1].split('    def show_git_error', 1)[0]
    for marker in ('dialog.setModal(False)', 'dialog.setMinimumWidth(390)', 'layout.setContentsMargins(24, 22, 24, 18)', 'Friendly. Fast. Focused.', 'Built with Python and PyQt6.', 'Bruno Machado (<a href="https://github.com/brunonlinespace/">brunonlinespace</a>)'):
        if marker not in about_body:
            fail(f"0.2.2 Nuxpad About transplant missing: {marker}")
    if 'Configuration:' in about_body or '[<a href=' in about_body:
        fail("0.2.4 About dialog still contains removed Configuration or dedicated publisher line")
    for marker in ('("Configuration", str(self.runtime_paths.config_path))',
                   'name_label = QLabel(f"{label_text}:", dialog)',
                   'name_font.setBold(True)', 'form.addRow(name_label, value_label)'):
        if marker not in app_text:
            fail(f"0.2.4 Runtime presentation contract missing: {marker}")
    for marker in ('QAction("Close Repository", self)', 'def close_repository(self) -> None:', 'self.close_repository_action'):
        if marker not in app_text:
            fail(f"0.2.2 Close Repository contract missing: {marker}")
    close_body = app_text.split('    def close_repository(self) -> None:', 1)[1].split('    def refresh_repository(self) -> None:', 1)[0]
    for forbidden in ('shutil.rmtree', '.unlink(', 'os.remove(', 'git reset', 'git clean'):
        if forbidden in close_body:
            fail(f"Close Repository must be session-only, found destructive marker: {forbidden}")

    # Preserve the accepted Remote Authentication layout and single-row Branches corrective.
    for forbidden in ('primary_row = QHBoxLayout()', 'manage_row = QHBoxLayout()', 'self.details_button = QPushButton("Details ▸", self)', 'self.details_widget.setVisible(False)'):
        if forbidden in app_text:
            fail(f"0.2.2 corrective UI reversion failed: {forbidden}")
    for required in ('row = QHBoxLayout()', 'QPushButton("Check Status", self)', 'QPushButton("GitHub CLI Information", self)'):
        if required not in app_text:
            fail(f"0.2.2 restored UI contract missing: {required}")

    desktop=(PROGRAM/"packaging/appimage/gitten.desktop").read_text(encoding="utf-8")
    for marker in ("Name=gitten", "Exec=gitten %f", "Icon=gitten", "StartupWMClass=gitten", f"X-AppImage-Version={EXPECTED_VERSION}"):
        if marker not in desktop: fail(f"desktop identity mismatch: {marker}")
    if "%F" in desktop: fail("desktop entry still advertises multi-file %F")
    metainfo=(PROGRAM/"packaging/appimage/io.github.brunonlinespace.gitten.metainfo.xml").read_text(encoding="utf-8")
    for marker in ("<id>io.github.brunonlinespace.gitten</id>", "<name>gitten</name>", f'<release version="{EXPECTED_VERSION}"'):
        if marker not in metainfo: fail(f"AppStream identity/version mismatch: {marker}")

    runtime=(PROGRAM/"runtime_paths.py").read_text(encoding="utf-8")
    if 'config_root = Path.home() / ".config" / "brunonlinespace" / "gitten"' not in runtime:
        fail("Linux config identity mismatch")
    for legacy in ('"gitten-pad" / "gitten-pad.json"','"gittypad" / "gittypad.json"'):
        if legacy not in runtime: fail(f"legacy config migration path missing: {legacy}")

    app_run=(PROGRAM/"packaging/appimage/AppRun").read_text(encoding="utf-8")
    runtime=(PROGRAM/"runtime_paths.py").read_text(encoding="utf-8")
    for label, text in (("AppRun", app_run), ("builder", (PROGRAM/"packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")), ("runtime paths", runtime)):
        for forbidden in ("GITTEN_APPIMAGE_THEME", "GITTEN_PAD_APPIMAGE_THEME", "--appimage-theme", "/usr/share/gitten/styles"):
            if forbidden in text:
                fail(f"obsolete AppImage-only theme dependency in {label}: {forbidden}")
    if 'def theme_paths(self)' not in runtime or 'self.resource_root / "styles"' not in runtime:
        fail("runtime-independent application-owned theme paths missing")

    for marker in (
        "self._shutting_down = False",
        "def _prepare_shutdown(self) -> bool:",
        "self.thread_pool.waitForDone(5000)",
        "QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)",
    ):
        if marker not in app_text:
            fail(f"0.2.3 orderly Qt shutdown contract missing: {marker}")

    builder=(PROGRAM/"packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")
    for forbidden in ("sudo ", "dnf install", "pkexec", "su -c"):
        if forbidden in builder: fail(f"privileged build command found: {forbidden.strip()}")

    for path in ROOT.rglob("*.py"):
        try: ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc: fail(f"Python syntax error in {path.relative_to(ROOT)}: {exc}")

    validate_source_manifest()
    print("gitten 0.2.9 release checks: PASS")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
