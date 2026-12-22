# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative, recoverable relocation of self-contained Git repositories.

No Git mutation, overwrite, or deletion of the source before verified copying
and a successful registry commit. A journal names all recovery paths.
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from gitten.git_backend import GitRepository


class RelocationError(RuntimeError):
    pass


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _rename_exclusive(source: Path, destination: Path) -> None:
    """Atomic no-replace rename; fail closed on unsupported platforms/filesystems."""
    if sys.platform == "win32":
        os.rename(source, destination)  # Windows rename fails if destination exists.
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise RelocationError("Atomic no-overwrite rename is unavailable on this system.")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    elif sys.platform == "darwin":
        rename = getattr(libc, "renamex_np", None)
        if rename is None:
            raise RelocationError("Atomic no-overwrite rename is unavailable on this system.")
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(os.fsencode(source), os.fsencode(destination), 4)  # RENAME_EXCL
    else:
        raise RelocationError("Atomic no-overwrite rename is unavailable on this platform.")
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


def _identity(path: Path) -> tuple[int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino


def _sync_directory(path: Path) -> None:
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _mount_guard(root: Path) -> None:
    # Linux mountinfo also catches same-device bind mounts missed by ismount.
    if os.path.ismount(root):
        raise RelocationError(f"A mounted directory cannot be relocated: {root}")
    if sys.platform.startswith("linux"):
        try:
            lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        except OSError:
            return  # individual directories are also checked during traversal
        for line in lines:
            fields = line.split()
            if len(fields) < 5:
                continue
            mount = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4]))
            if mount == root or root in mount.parents:
                raise RelocationError(f"A mount or bind mount is inside the repository: {mount}")


def _git(root: Path, *args: str) -> bytes:
    proc = subprocess.run(
        [shutil.which("git") or "git", "-C", str(root), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}, timeout=30,
    )
    if proc.returncode:
        raise RelocationError(proc.stderr.decode(errors="replace").strip() or "Git validation failed.")
    return proc.stdout


def _validate_git(root: Path) -> None:
    """Do not relocate a linked worktree, submodule, or non-self-contained Git dir."""
    overrides = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                 "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_COUNT",
                 "GIT_CONFIG_PARAMETERS", "GIT_QUARANTINE_PATH")
    if any(os.environ.get(key) for key in overrides):
        raise RelocationError("Git environment overrides are active. Relocation requires normal repository discovery.")
    gitdir = root / ".git"
    if gitdir.is_symlink() or not gitdir.is_dir():
        raise RelocationError("Only repositories with a real, self-contained .git directory can be relocated.")
    if GitRepository.discover(root) != root:
        raise RelocationError("The registered folder is not the exact repository root.")
    actual = Path(os.fsdecode(_git(root, "rev-parse", "--absolute-git-dir").rstrip(b"\r\n"))).resolve()
    common = Path(os.fsdecode(_git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip(b"\r\n"))).resolve()
    if actual != gitdir or common != gitdir:
        raise RelocationError("External or shared Git metadata is not supported for automatic relocation.")
    for path in ("worktrees", "modules", "objects/info/alternates", "objects/info/http-alternates",
                 "rebase-merge", "rebase-apply", "sequencer", "MERGE_HEAD", "CHERRY_PICK_HEAD",
                 "REVERT_HEAD", "BISECT_START"):
        if _exists(gitdir / path):
            raise RelocationError(f"Repository has linked, external, or in-progress Git state: .git/{path}")
    if _exists(root / ".gitmodules") or any(
            entry.startswith(b"160000 ") for entry in _git(root, "ls-files", "--stage", "-z").split(b"\0")):
        raise RelocationError("Repositories with submodules require manual relocation and relinking.")
    keys = _git(root, "config", "--local", "--no-includes", "--name-only", "--list").decode(errors="replace").splitlines()
    if any(key.lower() == "core.worktree" or key.lower().startswith(("include.", "includeif."))
           for key in keys):
        raise RelocationError("Path-dependent local Git configuration requires manual relocation.")
    if sum(line.startswith(b"worktree ") for line in _git(root, "worktree", "list", "--porcelain").splitlines()) != 1:
        raise RelocationError("Repositories with linked worktrees require manual relocation.")


def _attrs(path: Path) -> tuple[tuple[str, bytes], ...]:
    if not hasattr(os, "listxattr"):
        return ()
    try:
        names = os.listxattr(path, follow_symlinks=False)
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP)):
            return ()
        raise
    return tuple((name, os.getxattr(path, name, follow_symlinks=False)) for name in sorted(names))


def _file_digest(path: Path, before: os.stat_result) -> str:
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        current = os.fstat(stream.fileno())
        if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
            raise RelocationError(f"File changed during verification: {path}")
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
        after = os.fstat(stream.fileno())
        if (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                before.st_size, before.st_mtime_ns, before.st_ctime_ns):
            raise RelocationError(f"File changed during verification: {path}")
    return h.hexdigest()


def _tree(root: Path, *, verify: bool) -> dict[str, tuple]:
    """Check topology; for a cross-device transfer also hash every file and metadata."""
    _mount_guard(root)
    if root.is_symlink() or not root.is_dir():
        raise RelocationError(f"Repository directory is unavailable: {root}")
    root_device = root.lstat().st_dev
    entries: dict[str, tuple] = {}
    hardlinks: dict[tuple[int, int], list[str]] = {}
    link_counts: dict[tuple[int, int], int] = {}

    def visit(path: Path) -> None:
        info = path.lstat()
        rel = path.relative_to(root).as_posix()
        in_git = rel == ".git" or rel.startswith(".git/")
        mode = info.st_mode
        if (getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                and not stat.S_ISLNK(mode)):
            raise RelocationError(f"Filesystem junction or reparse point cannot be relocated: {path}")
        if info.st_dev != root_device or (stat.S_ISDIR(mode) and os.path.ismount(path)):
            raise RelocationError(f"A mounted directory is inside the repository: {path}")
        if rel != ".git" and path.name == ".git":
            raise RelocationError(f"Nested Git repository or submodule: {path}")
        if in_git and path.name.endswith(".lock"):
            raise RelocationError(f"Git lock present; close other Git operations first: {path}")
        metadata = (stat.S_IMODE(mode), info.st_uid, info.st_gid, info.st_mtime_ns, _attrs(path)) if verify else ()
        if stat.S_ISLNK(mode):
            if in_git:
                raise RelocationError(f"Symbolic link in Git metadata: {path}")
            target = os.readlink(path)
            resolved = (path.parent / target).resolve(strict=False)
            if (not Path(target).is_absolute() and not resolved.is_relative_to(root)
                    or Path(target).is_absolute() and resolved.is_relative_to(root)):
                raise RelocationError(f"Relocation would change a path-dependent symbolic link: {path}")
            if verify:
                entries[rel] = ("link", metadata, target)
        elif stat.S_ISDIR(mode):
            if verify:
                entries[rel] = ("dir", metadata)
            for child in sorted(path.iterdir(), key=lambda p: p.name):
                visit(child)
            if verify and path.lstat().st_mtime_ns != info.st_mtime_ns:
                raise RelocationError(f"Directory changed during verification: {path}")
        elif stat.S_ISREG(mode):
            if verify:
                key = (info.st_dev, info.st_ino)
                group = hardlinks.setdefault(key, [])
                group.append(rel)
                link_counts[key] = info.st_nlink
                entries[rel] = ("file", metadata, info.st_size, _file_digest(path, info), group[0])
        else:
            raise RelocationError(f"Special filesystem entry cannot be moved safely: {path}")

    visit(root)
    if verify and any(len(group) != link_counts[key] for key, group in hardlinks.items()):
        raise RelocationError("A file is hard-linked outside this repository; cross-device move refused.")
    return entries


def _copy_tree(source: Path, destination: Path) -> None:
    hardlinks: dict[tuple[int, int], Path] = {}

    def copy_file(src, dst):
        info = os.lstat(src)
        if not stat.S_ISREG(info.st_mode):
            raise RelocationError(f"Source changed during copying: {src}")
        key = (info.st_dev, info.st_ino)
        if key in hardlinks:
            os.link(hardlinks[key], dst)
        else:
            shutil.copy2(src, dst, follow_symlinks=False)
            with open(dst, "rb") as stream:
                os.fsync(stream.fileno())
            hardlinks[key] = Path(dst)
        return dst

    shutil.copytree(source, destination, symlinks=True, copy_function=copy_file)
    # File data and directory entries must be durable before any source cleanup.
    for folder, directories, _ in os.walk(destination, topdown=False, followlinks=False):
        _sync_directory(Path(folder))
    _sync_directory(destination.parent)


class RelocationTransaction:
    """Move, persist registration in the caller, then finish source cleanup."""

    def __init__(self, source: Path, destination: Path, journal: Path, repository_id: str) -> None:
        self.source = source
        self.destination = destination
        self.journal = journal
        self.repository_id = repository_id
        token = uuid4().hex
        self.copy = destination.parent / f".gitten-relocation-{token}-copy"
        self.backup = source.parent / f".gitten-relocation-{token}-original"
        self._source_identity: tuple[int, int] | None = None
        self._destination_identity: tuple[int, int] | None = None
        self._snapshot: dict[str, tuple] | None = None
        self._journal_owned = False
        self._journal_identity: tuple[int, int] | None = None
        self._backed_up = False
        self._moved = False
        self._cross = False
        self.source_restored = True

    def recovery_text(self) -> str:
        return (f"Original: {self.source}\nDestination: {self.destination}\n"
                f"Temporary copy: {self.copy}\nOriginal backup: {self.backup}\n"
                f"Recovery record: {self.journal}\n\n"
                "Do not delete any remaining copies until you have checked their contents. "
                "Use Relink Folder… to point the registration at the correct repository if necessary.")

    def _begin(self) -> None:
        src, dst = self.source, self.destination
        if not src.is_dir() or src.is_symlink() or src.resolve() != src:
            raise RelocationError("The registered repository folder is unavailable or has changed.")
        if not dst.parent.is_dir() or dst.parent.resolve() != dst.parent or _exists(dst):
            raise RelocationError("Choose an existing destination parent with no folder of this name.")
        if src == dst or src in dst.parents or dst in src.parents:
            raise RelocationError("The destination must be outside the original repository.")
        if any(_exists(p / ".git") for p in (dst.parent, *dst.parent.parents)):
            raise RelocationError("The destination is inside another Git repository.")
        if any(_exists(p / ".git") for p in src.parents):
            raise RelocationError("Nested Git repositories require manual relocation.")
        _validate_git(src)
        _tree(src, verify=False)
        self._source_identity = _identity(src)
        self.journal.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {key: str(getattr(self, key)) for key in ("source", "destination", "copy", "backup")}
        payload.update(repository_id=self.repository_id, pid=os.getpid())
        # Exclusive creation also prevents overlapping relocations from two instances.
        fd = os.open(self.journal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self._journal_owned = True
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            self._journal_identity = (info.st_dev, info.st_ino)
            json.dump(payload, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        _sync_directory(self.journal.parent)

    def move(self) -> None:
        try:
            self._begin()
            if _identity(self.source) != self._source_identity:
                raise RelocationError("The source has changed.")
            try:
                _rename_exclusive(self.source, self.destination)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                self._cross = True
                self._move_cross_device()
            else:
                self._moved = True
                self.source_restored = False
                self._destination_identity = self._source_identity
                if _identity(self.destination) != self._source_identity:
                    raise RelocationError("The moved directory has changed identity.")
                _validate_git(self.destination)
                _sync_directory(self.destination.parent)
                _sync_directory(self.source.parent)
        except Exception as exc:
            try:
                self.rollback()
            except Exception as rollback:
                raise RelocationError(f"{exc}\n\nRollback incomplete: {rollback}\n\n{self.recovery_text()}") from exc
            detail = f"\n\n{self.recovery_text()}" if self._journal_owned else ""
            raise RelocationError(f"{exc}{detail}") from exc

    def _move_cross_device(self) -> None:
        self._snapshot = _tree(self.source, verify=True)
        _copy_tree(self.source, self.copy)
        if _tree(self.copy, verify=True) != self._snapshot or _tree(self.source, verify=True) != self._snapshot:
            raise RelocationError("Copy verification failed or the source changed during copying.")
        _validate_git(self.copy)
        if _identity(self.source) != self._source_identity:
            raise RelocationError("The source directory changed during copying.")
        _rename_exclusive(self.source, self.backup)
        self._backed_up = True
        self.source_restored = False
        if _identity(self.backup) != self._source_identity or _tree(self.backup, verify=True) != self._snapshot:
            raise RelocationError("The original changed before relocation could be committed.")
        self._destination_identity = _identity(self.copy)
        _rename_exclusive(self.copy, self.destination)
        self._moved = True
        _validate_git(self.destination)
        _sync_directory(self.destination.parent)
        _sync_directory(self.source.parent)

    def _clear_journal(self) -> None:
        if self._journal_owned:
            if _identity(self.journal) != self._journal_identity:
                raise RelocationError("The recovery record changed while the transaction was running.")
            self.journal.unlink()
            self._journal_owned = False

    def rollback(self) -> None:
        """Before registry commit: restore original; never delete an uncertain copy."""
        if self._cross:
            if self._backed_up:
                if _identity(self.backup) != self._source_identity:
                    raise RelocationError("The original backup has changed identity.")
                _rename_exclusive(self.backup, self.source)
                self._backed_up = False
                self.source_restored = True
            # A failed copy or a published destination is retained for inspection.
            if self._moved or _exists(self.copy) or _exists(self.backup):
                return
        elif self._moved:
            if _identity(self.destination) != self._source_identity:
                raise RelocationError("The destination has changed identity.")
            _rename_exclusive(self.destination, self.source)
            self._moved = False
            self.source_restored = True
        self._clear_journal()

    def finish(self, config_path: Path) -> str | None:
        """After successful registry commit: verify again, then remove backup only."""
        try:
            # The caller has committed the registration. Flush it before removing the original.
            with config_path.open("rb") as stream:
                data = json.load(stream)
                if not any(isinstance(record, dict)
                           and record.get("id") == self.repository_id
                           and record.get("folder") == str(self.destination)
                           for record in data.get("repositories", [])):
                    raise RelocationError("The persisted registration does not point to the relocated repository.")
                os.fsync(stream.fileno())
            _sync_directory(config_path.parent)
            if self._cross:
                if (_identity(self.backup) != self._source_identity
                        or _identity(self.destination) != self._destination_identity
                        or _tree(self.backup, verify=True) != self._snapshot
                        or _tree(self.destination, verify=True) != self._snapshot):
                    raise RelocationError("The original or relocated copy changed after verification.")
                shutil.rmtree(self.backup)
                self._backed_up = False
                _sync_directory(self.source.parent)
            self._clear_journal()
            return None
        except Exception as exc:
            return f"Relocation was registered, but cleanup needs attention: {exc}\n\n{self.recovery_text()}"
