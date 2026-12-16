# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small command-line Git backend used by the Qt front end."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(RuntimeError):
    """A Git command could not be completed."""


class NotGitRepositoryError(GitError):
    """Git confirmed the selected path is not within a repository."""


@dataclass(frozen=True, slots=True)
class Change:
    path: str
    index_status: str
    worktree_status: str
    original_path: str | None = None

    @property
    def untracked(self) -> bool:
        return self.index_status == "?" and self.worktree_status == "?"

    @property
    def ignored(self) -> bool:
        return self.index_status == "!" and self.worktree_status == "!"

    @property
    def staged(self) -> bool:
        return not self.untracked and not self.ignored and self.index_status != " "

    @property
    def unstaged(self) -> bool:
        return not self.untracked and not self.ignored and self.worktree_status != " "

    @property
    def conflicted(self) -> bool:
        return (
            "U" in (self.index_status, self.worktree_status)
            or (self.index_status, self.worktree_status)
            in {("A", "A"), ("D", "D")}
        )


@dataclass(frozen=True, slots=True)
class CommitSummary:
    oid: str
    short_oid: str
    author: str
    date: str
    subject: str


@dataclass(frozen=True, slots=True)
class Remote:
    name: str
    fetch_url: str
    push_url: str


@dataclass(frozen=True, slots=True)
class BranchInfo:
    name: str
    current: bool
    upstream: str | None
    ahead: int
    behind: int

    @property
    def status_text(self) -> str:
        if self.upstream is None:
            return "No upstream"
        if self.ahead and self.behind:
            return f"{self.ahead} ahead, {self.behind} behind"
        if self.ahead:
            return f"{self.ahead} ahead"
        if self.behind:
            return f"{self.behind} behind"
        return "Up to date"


@dataclass(frozen=True, slots=True)
class RemoteBranch:
    name: str
    remote: str
    branch: str


@dataclass(frozen=True, slots=True)
class DiffHunk:
    """One Git-generated unified-diff hunk plus the file header needed to apply it."""
    header: str
    patch: str


@dataclass(frozen=True, slots=True)
class GitIdentity:
    name: str
    email: str
    name_source: str
    email_source: str
    local_name: str
    local_email: str
    global_name: str
    global_email: str

    @property
    def configured(self) -> bool:
        return bool(self.name.strip() and self.email.strip())


@dataclass(frozen=True, slots=True)
class CommitFile:
    status: str
    path: str
    original_path: str | None = None


@dataclass(frozen=True, slots=True)
class ConflictStages:
    path: str
    base: str | None
    ours: str | None
    theirs: str | None


class GitRepository:
    """Thin, deliberately unsurprising wrapper around the system git executable."""

    def __init__(self, root: str | Path, git_executable: str | None = None) -> None:
        self.git_executable = git_executable or shutil.which("git") or ""
        if not self.git_executable:
            raise GitError("Git is not installed or is not available on PATH.")
        self.root = self.discover(root, self.git_executable)

    @staticmethod
    def discover(path: str | Path, git_executable: str | None = None) -> Path:
        git = git_executable or shutil.which("git")
        if not git:
            raise GitError("Git is not installed or is not available on PATH.")
        candidate = Path(path).expanduser().resolve()
        if not candidate.exists():
            raise GitError(f"The selected path does not exist: {candidate}")
        working_directory = candidate.parent if candidate.is_file() else candidate
        proc = subprocess.run(
            [git, "-C", str(working_directory), "rev-parse", "--show-toplevel"],
            # Stable diagnostic for distinguishing a plain directory from other Git failures.
            env={**os.environ, "LC_ALL": "C"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            message = proc.stderr.strip() or "The selected folder is not inside a Git repository."
            if message.startswith("fatal: not a git repository"):
                raise NotGitRepositoryError(message)
            raise GitError(message)
        return Path(proc.stdout.strip()).resolve()

    @classmethod
    def init(cls, path: str | Path) -> "GitRepository":
        git = shutil.which("git")
        if not git:
            raise GitError("Git is not installed or is not available on PATH.")
        root = Path(path).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [git, "-C", str(root), "init", "--initial-branch=main"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            raise GitError(proc.stderr.strip() or "git init failed")
        return cls(root, git)

    @classmethod
    def clone(cls, repository: str, destination: str | Path) -> "GitRepository":
        git = shutil.which("git")
        if not git:
            raise GitError("Git is not installed or is not available on PATH.")
        source = repository.strip()
        if not source:
            raise GitError("Enter a repository to clone.")
        target = Path(destination).expanduser().resolve()
        env = os.environ.copy()
        env.setdefault("LC_ALL", "C.UTF-8")
        env["GIT_TERMINAL_PROMPT"] = "0"
        proc = subprocess.run(
            [git, "clone", source, str(target)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
            env=env,
        )
        if proc.returncode != 0:
            detail = proc.stderr.strip() or proc.stdout.strip() or "git clone failed"
            raise GitError(detail)
        return cls(target, git)

    def _run(
        self,
        args: list[str],
        *,
        check: bool = True,
        timeout: int = 30,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.setdefault("LC_ALL", "C.UTF-8")
        proc = subprocess.run(
            [self.git_executable, "-C", str(self.root), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=env,
        )
        if check and proc.returncode != 0:
            command = "git " + " ".join(args)
            detail = proc.stderr.strip() or proc.stdout.strip() or f"exit status {proc.returncode}"
            raise GitError(f"{command}\n\n{detail}")
        return proc

    @property
    def name(self) -> str:
        return self.root.name or str(self.root)

    def branch(self) -> str:
        symbolic = self._run(["symbolic-ref", "--quiet", "--short", "HEAD"], check=False)
        if symbolic.returncode == 0 and symbolic.stdout.strip():
            return symbolic.stdout.strip()
        head = self._run(["rev-parse", "--short", "HEAD"], check=False)
        return head.stdout.strip() if head.returncode == 0 else "(no commits)"

    def branch_summary(self) -> str:
        proc = self._run(["status", "--short", "--branch"], check=False)
        first = proc.stdout.splitlines()[0].strip() if proc.stdout else ""
        return first.removeprefix("## ") or self.branch()

    def status(self) -> list[Change]:
        proc = self._run(
            ["-c", "core.quotepath=false", "status", "--porcelain=v1", "-z", "--untracked-files=normal"]
        )
        records = proc.stdout.split("\0")
        changes: list[Change] = []
        index = 0
        while index < len(records):
            record = records[index]
            index += 1
            if not record or len(record) < 3:
                continue
            x, y = record[0], record[1]
            path = record[3:] if len(record) >= 4 else ""
            original: str | None = None
            if x in {"R", "C"} and index < len(records):
                original = records[index] or None
                index += 1
            changes.append(Change(path, x, y, original))
        return changes

    def diff(self, change: Change, mode: str) -> str:
        if mode == "untracked" or change.untracked:
            target = self.root / change.path.rstrip("/")
            if target.is_dir():
                return f"Untracked directory: {change.path}\n\nStage it to inspect its files individually."
            if not target.exists():
                return "The untracked file no longer exists."
            proc = self._run(
                ["diff", "--no-index", "--no-ext-diff", "--", os.devnull, str(target)],
                check=False,
            )
            return proc.stdout or proc.stderr or f"Untracked file: {change.path}"
        args = ["diff", "--no-ext-diff"]
        if mode == "staged":
            args.append("--cached")
        args += ["--", change.path]
        proc = self._run(args, check=False)
        return proc.stdout or proc.stderr or "No textual diff is available for this selection."

    @staticmethod
    def _split_diff_hunks(patch: str) -> list[DiffHunk]:
        lines = patch.splitlines(keepends=True)
        starts = [index for index, line in enumerate(lines) if line.startswith("@@ ") or line.startswith("@@-") or line.startswith("@@@")]
        if not starts:
            return []
        prefix = "".join(lines[:starts[0]])
        if not prefix.startswith("diff --git "):
            return []
        hunks: list[DiffHunk] = []
        for number, start in enumerate(starts):
            end = starts[number + 1] if number + 1 < len(starts) else len(lines)
            body = "".join(lines[start:end])
            header = lines[start].rstrip("\r\n")
            hunks.append(DiffHunk(header, prefix + body))
        return hunks

    def diff_hunks(self, change: Change, mode: str) -> list[DiffHunk]:
        if change.conflicted or change.untracked or mode not in {"unstaged", "staged"}:
            return []
        args = ["diff", "--no-ext-diff"]
        if mode == "staged":
            args.append("--cached")
        args += ["--", change.path]
        proc = self._run(args, check=False)
        return self._split_diff_hunks(proc.stdout if proc.returncode in {0, 1} else "")

    def _apply_index_patch(self, patch: str, *, reverse: bool = False) -> None:
        if not patch.strip():
            raise GitError("The selected diff hunk is empty.")
        args = [self.git_executable, "-C", str(self.root), "apply", "--cached", "--recount"]
        if reverse:
            args.append("--reverse")
        args.append("-")
        env = os.environ.copy()
        env.setdefault("LC_ALL", "C.UTF-8")
        proc = subprocess.run(
            args, input=patch, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", timeout=30, check=False, env=env,
        )
        if proc.returncode != 0:
            detail = proc.stderr.strip() or proc.stdout.strip() or f"exit status {proc.returncode}"
            raise GitError(f"git apply hunk\n\n{detail}")

    def stage_hunk(self, hunk: DiffHunk) -> None:
        self._apply_index_patch(hunk.patch)

    def unstage_hunk(self, hunk: DiffHunk) -> None:
        self._apply_index_patch(hunk.patch, reverse=True)

    def git_dir(self) -> Path:
        proc = self._run(["rev-parse", "--git-dir"])
        value = Path(proc.stdout.strip())
        return value.resolve() if value.is_absolute() else (self.root / value).resolve()

    def status_signature(self) -> tuple[tuple[str, str, str, str | None], ...]:
        return tuple((c.path, c.index_status, c.worktree_status, c.original_path) for c in self.status())

    @staticmethod
    def _normalise_paths(paths: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for value in paths:
            path = value.strip()
            if path and path not in seen:
                seen.add(path)
                result.append(path)
        if not result:
            raise GitError("Select at least one path.")
        return result

    def stage(self, path: str) -> None:
        self.stage_many([path])

    def stage_many(self, paths: list[str]) -> None:
        selected = self._normalise_paths(paths)
        self._run(["add", "--", *selected])

    def stage_all(self) -> None:
        self._run(["add", "-A"])

    def unstage(self, path: str) -> None:
        self.unstage_many([path])

    def unstage_many(self, paths: list[str]) -> None:
        selected = self._normalise_paths(paths)
        proc = self._run(["restore", "--staged", "--", *selected], check=False)
        if proc.returncode != 0:
            self._run(["reset", "HEAD", "--", *selected])

    def unstage_all(self) -> None:
        proc = self._run(["restore", "--staged", ":/"], check=False)
        if proc.returncode != 0:
            self._run(["reset", "HEAD"])

    def discard(self, change: Change) -> None:
        if change.conflicted:
            raise GitError("Discard is unavailable for conflicted paths. Resolve the conflict explicitly instead.")
        if change.untracked:
            args = ["clean", "-f"]
            if change.path.endswith("/"):
                args.append("-d")
            args += ["--", change.path]
            self._run(args)
            return
        self._run(["restore", "--worktree", "--", change.path])

    def discard_many(self, changes: list[Change]) -> None:
        if not changes:
            raise GitError("Select at least one change.")
        if any(change.conflicted for change in changes):
            raise GitError("Discard is unavailable for conflicted paths. Resolve conflicts explicitly instead.")
        tracked = [change.path for change in changes if not change.untracked]
        if tracked:
            self._run(["restore", "--worktree", "--", *self._normalise_paths(tracked)])
        for change in changes:
            if change.untracked:
                args = ["clean", "-f"]
                if change.path.endswith("/"):
                    args.append("-d")
                args += ["--", change.path]
                self._run(args)

    @staticmethod
    def is_identity_error(error: object) -> bool:
        text = str(error).lower()
        return any(marker in text for marker in (
            "author identity unknown",
            "unable to auto-detect email address",
            "please tell me who you are",
        ))

    def _config_value(self, key: str, *, scope: str | None = None, show_origin: bool = False) -> tuple[str, str]:
        args = ["config"]
        if scope == "local":
            args.append("--local")
        elif scope == "global":
            args.append("--global")
        if show_origin:
            args.append("--show-origin")
        args.extend(["--get", key])
        proc = self._run(args, check=False)
        if proc.returncode != 0:
            return ("", "")
        value = proc.stdout.strip()
        if not show_origin:
            return (value, "")
        origin, sep, configured = value.partition("\t")
        if not sep:
            parts = value.split(None, 1)
            if len(parts) == 2:
                origin, configured = parts
            else:
                return (value, "")
        return (configured.strip(), origin.strip())

    def identity(self) -> GitIdentity:
        name, name_source = self._config_value("user.name", show_origin=True)
        email, email_source = self._config_value("user.email", show_origin=True)
        local_name, _ = self._config_value("user.name", scope="local")
        local_email, _ = self._config_value("user.email", scope="local")
        global_name, _ = self._config_value("user.name", scope="global")
        global_email, _ = self._config_value("user.email", scope="global")
        return GitIdentity(name, email, name_source, email_source, local_name, local_email, global_name, global_email)

    def set_identity(self, name: str, email: str, *, scope: str) -> None:
        name = name.strip()
        email = email.strip()
        if not name:
            raise GitError("Enter a Git user name.")
        if not email:
            raise GitError("Enter a Git email address.")
        if scope not in {"local", "global"}:
            raise GitError("Identity scope must be local or global.")
        flag = "--local" if scope == "local" else "--global"
        self._run(["config", flag, "user.name", name])
        self._run(["config", flag, "user.email", email])

    def clear_local_identity(self) -> None:
        self._run(["config", "--local", "--unset-all", "user.name"], check=False)
        self._run(["config", "--local", "--unset-all", "user.email"], check=False)

    def commit(self, message: str) -> str:
        message = message.strip()
        if not message:
            raise GitError("Enter a commit message first.")
        proc = self._run(["commit", "-m", message], timeout=120)
        return (proc.stdout or proc.stderr).strip()

    def history(self, limit: int = 100) -> list[CommitSummary]:
        proc = self._run(
            [
                "log",
                f"--max-count={max(1, min(limit, 500))}",
                "--date=short",
                "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%s%x1e",
            ],
            check=False,
        )
        if proc.returncode != 0:
            return []
        commits: list[CommitSummary] = []
        for record in proc.stdout.split("\x1e"):
            record = record.strip("\n\r")
            if not record:
                continue
            fields = record.split("\x1f", 4)
            if len(fields) == 5:
                commits.append(CommitSummary(*fields))
        return commits

    def show_commit(self, oid: str) -> str:
        proc = self._run(
            ["show", "--no-ext-diff", "--format=fuller", "--stat", "--patch", oid],
            check=False,
        )
        return proc.stdout or proc.stderr or "No commit details available."

    def commit_files(self, oid: str) -> list[CommitFile]:
        oid = oid.strip()
        if not oid:
            raise GitError("Select a commit.")
        proc = self._run(["diff-tree", "--root", "--no-commit-id", "--name-status", "-r", "-z", oid])
        fields = proc.stdout.split("\0")
        result: list[CommitFile] = []
        index = 0
        while index < len(fields):
            status = fields[index].strip()
            index += 1
            if not status or index >= len(fields):
                continue
            path = fields[index]
            index += 1
            original: str | None = None
            if status.startswith(("R", "C")) and index < len(fields):
                original = path
                path = fields[index]
                index += 1
            result.append(CommitFile(status, path, original))
        return result

    def show_commit_file(self, oid: str, path: str) -> str:
        proc = self._run(
            ["show", "--no-ext-diff", "--format=fuller", "--patch", oid, "--", path],
            check=False,
        )
        return proc.stdout or proc.stderr or "No commit details available for this file."

    def restore_path(self, path: str, *, source: str = "HEAD") -> None:
        path = path.strip()
        source = source.strip()
        if not path:
            raise GitError("Select a path to restore.")
        if not source:
            raise GitError("Select a source commit.")
        self._run(["restore", "--source", source, "--worktree", "--", path])

    def revert_commit(self, oid: str) -> str:
        oid = oid.strip()
        if not oid:
            raise GitError("Select a commit to revert.")
        proc = self._run(["-c", "core.editor=true", "revert", "--no-edit", oid], timeout=120)
        return (proc.stdout or proc.stderr).strip()

    def conflict_stages(self, path: str) -> ConflictStages:
        path = path.strip()
        if not path:
            raise GitError("Select a conflicted path.")
        def read(stage: int) -> str | None:
            proc = self._run(["show", f":{stage}:{path}"], check=False)
            return proc.stdout if proc.returncode == 0 else None
        return ConflictStages(path, read(1), read(2), read(3))

    def operation_state(self) -> str | None:
        git_dir = self.git_dir()
        if (git_dir / "MERGE_HEAD").exists():
            return "merge"
        if (git_dir / "CHERRY_PICK_HEAD").exists():
            return "cherry-pick"
        if (git_dir / "REVERT_HEAD").exists():
            return "revert"
        if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
            return "rebase"
        return None

    def continue_operation(self) -> None:
        state = self.operation_state()
        if state is None:
            raise GitError("No supported Git operation is waiting to continue.")
        command = {
            "merge": ["-c", "core.editor=true", "merge", "--continue"],
            "cherry-pick": ["-c", "core.editor=true", "cherry-pick", "--continue"],
            "revert": ["-c", "core.editor=true", "revert", "--continue"],
            "rebase": ["-c", "core.editor=true", "rebase", "--continue"],
        }[state]
        self._run(command, timeout=120)

    def abort_operation(self) -> None:
        state = self.operation_state()
        if state is None:
            raise GitError("No supported Git operation is active.")
        command = {
            "merge": ["merge", "--abort"],
            "cherry-pick": ["cherry-pick", "--abort"],
            "revert": ["revert", "--abort"],
            "rebase": ["rebase", "--abort"],
        }[state]
        self._run(command, timeout=120)

    def remotes(self) -> list[Remote]:
        proc = self._run(["remote"])
        result: list[Remote] = []
        for name in (line.strip() for line in proc.stdout.splitlines()):
            if not name:
                continue
            fetch = self._run(["remote", "get-url", name], check=False)
            push = self._run(["remote", "get-url", "--push", name], check=False)
            fetch_url = fetch.stdout.strip() if fetch.returncode == 0 else ""
            push_url = push.stdout.strip() if push.returncode == 0 else ""
            result.append(Remote(name, fetch_url, push_url))
        return result

    def add_remote(self, name: str, url: str) -> None:
        name = name.strip()
        url = url.strip()
        if not name:
            raise GitError("Enter a remote name.")
        if not url:
            raise GitError("Enter a remote URL.")
        self._run(["remote", "add", name, url])

    def set_remote_url(self, name: str, url: str) -> None:
        name = name.strip()
        url = url.strip()
        if not name:
            raise GitError("Select a remote.")
        if not url:
            raise GitError("Enter a remote URL.")
        self._run(["remote", "set-url", name, url])

    def remove_remote(self, name: str) -> None:
        name = name.strip()
        if not name:
            raise GitError("Select a remote.")
        self._run(["remote", "remove", name])

    def branches(self) -> list[str]:
        proc = self._run(["for-each-ref", "--format=%(refname:short)", "refs/heads/"])
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    def remote_branches(self) -> list[RemoteBranch]:
        proc = self._run(
            ["for-each-ref", "--format=%(refname:short)%00%(symref)", "refs/remotes/"]
        )
        result: list[RemoteBranch] = []
        for line in proc.stdout.splitlines():
            name, _, symref = line.partition("\0")
            name = name.strip()
            if not name or symref.strip() or "/" not in name:
                continue
            remote, branch = name.split("/", 1)
            result.append(RemoteBranch(name, remote, branch))
        return result

    def branch_upstream(self, branch: str | None = None) -> str | None:
        target = (branch or self.branch()).strip()
        if not target or target == "(no commits)":
            return None
        proc = self._run(
            ["for-each-ref", "--format=%(upstream:short)", f"refs/heads/{target}"],
            check=False,
        )
        value = proc.stdout.strip() if proc.returncode == 0 else ""
        return value or None

    def branch_ahead_behind(self, branch: str | None = None) -> tuple[int, int]:
        target = (branch or self.branch()).strip()
        upstream = self.branch_upstream(target)
        if not upstream:
            return (0, 0)
        proc = self._run(["rev-list", "--left-right", "--count", f"{target}...{upstream}"], check=False)
        if proc.returncode != 0:
            return (0, 0)
        fields = proc.stdout.strip().split()
        if len(fields) != 2:
            return (0, 0)
        try:
            return int(fields[0]), int(fields[1])
        except ValueError:
            return (0, 0)

    def branch_infos(self) -> list[BranchInfo]:
        current = self.branch()
        result: list[BranchInfo] = []
        for name in self.branches():
            upstream = self.branch_upstream(name)
            ahead, behind = self.branch_ahead_behind(name) if upstream else (0, 0)
            result.append(BranchInfo(name, name == current, upstream, ahead, behind))
        return result

    def switch_branch(self, branch: str) -> None:
        branch = branch.strip()
        if not branch:
            raise GitError("Select a local branch.")
        self._run(["switch", branch])

    def create_branch(self, branch: str, start_point: str | None = None) -> None:
        branch = branch.strip()
        if not branch:
            raise GitError("Enter a branch name.")
        args = ["switch", "-c", branch]
        if start_point and start_point.strip():
            args.append(start_point.strip())
        self._run(args)

    def rename_branch(self, old_name: str, new_name: str) -> None:
        old_name = old_name.strip()
        new_name = new_name.strip()
        if not old_name:
            raise GitError("Select a local branch.")
        if not new_name:
            raise GitError("Enter a new branch name.")
        self._run(["branch", "-m", old_name, new_name])

    def delete_branch(self, branch: str) -> None:
        branch = branch.strip()
        if not branch:
            raise GitError("Select a local branch.")
        if branch == self.branch():
            raise GitError("The currently checked-out branch cannot be deleted.")
        self._run(["branch", "-d", branch])

    def set_upstream(self, branch: str, remote_branch: str) -> None:
        branch = branch.strip()
        remote_branch = remote_branch.strip()
        if not branch:
            raise GitError("Select a local branch.")
        if not remote_branch:
            raise GitError("Select a remote branch.")
        available = {item.name for item in self.remote_branches()}
        if remote_branch not in available:
            raise GitError(f"Remote branch not found: {remote_branch}")
        self._run(["branch", "--set-upstream-to", remote_branch, branch])

    def unset_upstream(self, branch: str) -> None:
        branch = branch.strip()
        if not branch:
            raise GitError("Select a local branch.")
        if self.branch_upstream(branch) is None:
            raise GitError(f"Branch '{branch}' has no upstream.")
        self._run(["branch", "--unset-upstream", branch])

    @staticmethod
    def first_push_args(local_branch: str, remote: str, remote_branch: str, *, set_upstream: bool = True) -> list[str]:
        local_branch = local_branch.strip()
        remote = remote.strip()
        remote_branch = remote_branch.strip()
        if not local_branch:
            raise GitError("No current local branch is available to push.")
        if not remote:
            raise GitError("Select a remote.")
        if not remote_branch:
            raise GitError("Enter a remote branch name.")
        args = ["push"]
        if set_upstream:
            args.append("--set-upstream")
        args.extend([remote, f"{local_branch}:{remote_branch}"])
        return args

    def git_version(self) -> str:
        proc = subprocess.run(
            [self.git_executable, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        return (proc.stdout or proc.stderr).strip()
