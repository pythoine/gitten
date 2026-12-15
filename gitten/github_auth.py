# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Provider-aware remote authentication helpers used by the Qt front end.

No secret is read or stored by gitten.  GitHub credentials remain owned by
GitHub CLI / the operating-system credential store and normal Git helpers.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True, slots=True)
class RemoteAuthTarget:
    url: str
    host: str
    protocol: str
    provider: str

    @property
    def supports_gui_auth(self) -> bool:
        return self.provider == "GitHub" and self.protocol == "https"


@dataclass(frozen=True, slots=True)
class GitHubAuthStatus:
    authenticated: bool
    login: str = ""
    protocol: str = ""
    detail: str = ""


def github_cli_path() -> str:
    """Return the GitHub CLI executable from PATH, or an empty string."""
    return shutil.which("gh") or ""


def remote_auth_target(url: str) -> RemoteAuthTarget | None:
    """Describe the authentication host/protocol for a remote URL.

    Supports normal URLs plus Git's SCP-style ``user@host:path`` syntax.
    Local filesystem remotes intentionally return ``None``.
    """
    raw = url.strip()
    if not raw:
        return None
    if "://" in raw:
        parsed = urlparse(raw)
        if not parsed.hostname:
            return None
        scheme = parsed.scheme.lower()
        protocol = "https" if scheme in {"http", "https"} else ("ssh" if scheme in {"ssh", "git+ssh"} else scheme)
        host = parsed.hostname.lower()
    else:
        # Git SCP syntax: [user@]host:path.  Avoid treating Windows paths as remotes.
        if re.match(r"^[A-Za-z]:[\\/]", raw) or raw.startswith(("/", "./", "../", "~")):
            return None
        match = re.match(r"^(?:[^@/:]+@)?([^/:]+):.+$", raw)
        if not match:
            return None
        host = match.group(1).lower()
        protocol = "ssh"
    provider = "GitHub" if host == "github.com" else "Other Git host"
    return RemoteAuthTarget(raw, host, protocol, provider)


def github_login_args(host: str, protocol: str = "https") -> list[str]:
    """Arguments for a browser-based GitHub CLI login without terminal prompts."""
    selected = "ssh" if protocol == "ssh" else "https"
    args = ["auth", "login", "--hostname", host, "--git-protocol", selected, "--web"]
    if selected == "ssh":
        # Authentication is still browser-based; do not create/upload SSH keys implicitly.
        args.append("--skip-ssh-key")
    return args


def github_setup_git_args(host: str) -> list[str]:
    return ["auth", "setup-git", "--hostname", host]


def github_status_args(host: str) -> list[str]:
    # --no-refresh keeps a simple status check from silently mutating credentials.
    return ["auth", "status", "--hostname", host, "--active", "--no-refresh"]


def github_logout_args(host: str, login: str) -> list[str]:
    args = ["auth", "logout", "--hostname", host]
    if login.strip():
        args += ["--user", login.strip()]
    return args


def sanitize_auth_output(text: str) -> str:
    """Remove lines that could expose credentials before showing CLI output in the GUI."""
    safe: list[str] = []
    for line in text.splitlines():
        lowered = line.lower().strip()
        if lowered.startswith("- token:") or lowered.startswith("token:"):
            safe.append("Token: [hidden]")
            continue
        safe.append(line)
    return "\n".join(safe).strip()


def parse_github_status(text: str, returncode: int) -> GitHubAuthStatus:
    detail = sanitize_auth_output(text)
    login = ""
    protocol = ""
    account = re.search(r"\baccount\s+([^\s(]+)", detail, flags=re.IGNORECASE)
    if account:
        login = account.group(1).strip()
    proto = re.search(r"Git operations protocol:\s*([^\s]+)", detail, flags=re.IGNORECASE)
    if proto:
        protocol = proto.group(1).strip().lower()
    authenticated = returncode == 0 and bool(login or re.search(r"logged in", detail, flags=re.IGNORECASE))
    return GitHubAuthStatus(authenticated, login, protocol, detail)


def is_remote_authentication_error(text: str) -> bool:
    lowered = text.lower()
    markers = (
        "authentication failed",
        "invalid username or token",
        "password authentication is not supported",
        "could not read username",
        "terminal prompts disabled",
    )
    return any(marker in lowered for marker in markers)
