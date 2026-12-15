#!/usr/bin/env python3
"""Static source-release checks for gitten 0.1.1."""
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
EXPECTED_VERSION = "0.1.1"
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
    for path in (ROOT/"README.md", ROOT/"LICENSE", ROOT/"requirements.txt", PROGRAM/"__init__.py", PROGRAM/"app.py", PROGRAM/"git_backend.py", PROGRAM/"runtime_paths.py", PROGRAM/"github_auth.py", PROGRAM/"assets/icons/gitten.png"):
        if not path.is_file(): fail(f"missing required file: {path.relative_to(ROOT)}")
    for path in (ROOT/"main.py", PROGRAM/"tools/release_check.py", PROGRAM/"packaging/fedora/build-appimage.sh", PROGRAM/"packaging/fedora/test-appimage.sh", PROGRAM/"packaging/appimage/AppRun", PROGRAM/"portable/run-gitten.sh"):
        if path.stat().st_mode & 0o111 == 0:
            fail(f"required executable bit missing: {path.relative_to(ROOT)}")
    if (PROGRAM/"LICENSE").exists() or (PROGRAM/"requirements.txt").exists() or (PROGRAM/"docs/README.md").exists():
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
    if not (ROOT/"requirements.txt").read_text(encoding="utf-8").strip():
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
        'class PublishBranchDialog(QDialog)',
        'class NewBranchDialog(QDialog)',
        '["Branch", "Upstream", "Status"]',
        'QPushButton("Set Upstream…", self)',
        'QPushButton("Remove Upstream", self)',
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
            fail(f"0.1.1 identity/conflict/recovery/multiselect contract missing: {marker}")
    for marker in (
        'class GitIdentity:', 'def identity(', 'def set_identity(', 'def clear_local_identity(',
        'def stage_many(', 'def unstage_many(', 'def discard_many(',
        'class ConflictStages:', 'def conflict_stages(', 'def operation_state(',
        'def continue_operation(', 'def abort_operation(', 'class CommitFile:',
        'def commit_files(', 'def show_commit_file(', 'def restore_path(', 'def revert_commit(',
    ):
        if marker not in backend_text:
            fail(f"0.1.1 backend contract missing: {marker}")


    auth_text=(PROGRAM/"github_auth.py").read_text(encoding="utf-8")
    for marker in (
        'class RemoteAuthTarget:', 'def remote_auth_target(', 'def github_login_args(',
        'def github_setup_git_args(', 'def github_status_args(', 'def github_logout_args(',
        'def sanitize_auth_output(', 'def parse_github_status(', 'def is_remote_authentication_error(',
    ):
        if marker not in auth_text:
            fail(f"0.1.1 GitHub authentication helper contract missing: {marker}")
    for marker in (
        'class RemoteAuthenticationDialog(QDialog)', 'QAction("Remote Authentication…", self)',
        'QPushButton("Sign in with Browser", self)', 'QPushButton("Check Status", self)',
        'QPushButton("Sign Out…", self)', 'QPushButton("Authenticate GitHub…", self)',
        'env.insert("GH_PROMPT_DISABLED", "1")', 'github_setup_git_args(',
        'Remote Authentication Required', 'Existing local commits and working files are unchanged',
        '("GitHub CLI", self._github_cli_version_text())',
    ):
        if marker not in app_text:
            fail(f"0.1.1 graphical remote-authentication contract missing: {marker}")
    for forbidden in ('Open Git Shell', 'password_edit', 'token_edit'):
        if forbidden in app_text:
            fail(f"shell/secret-entry UI must not be part of 0.1.1: {forbidden}")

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

    builder=(PROGRAM/"packaging/fedora/build-appimage.sh").read_text(encoding="utf-8")
    for forbidden in ("sudo ", "dnf install", "pkexec", "su -c"):
        if forbidden in builder: fail(f"privileged build command found: {forbidden.strip()}")

    for path in ROOT.rglob("*.py"):
        try: ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc: fail(f"Python syntax error in {path.relative_to(ROOT)}: {exc}")

    validate_source_manifest()
    print("gitten 0.1.1 release checks: PASS")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
