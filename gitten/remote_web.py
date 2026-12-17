# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only browser destination selection for the active Git repository."""
from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from urllib.parse import unquote, urlsplit, urlunsplit

from gitten.git_backend import Remote


# SSH alone does not establish the existence or URL of a repository web UI.
# Only infer HTTPS destinations for hosts with known public repository routes.
_WEB_SSH_HOSTS = frozenset(("github.com", "gitlab.com", "bitbucket.org", "codeberg.org"))
_SCP_REMOTE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[A-Za-z0-9.-]+):(?P<path>.+)$")


def _unsafe_text(value: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch in '\\<>' for ch in value)


def _web_host(host: str) -> str | None:
    if ":" in host:
        try:
            return f"[{ipaddress.IPv6Address(host)}]"
        except ValueError:
            return None
    if not re.fullmatch(r"[a-z0-9.-]+", host) or any(not label for label in host.split(".")):
        return None
    return host


def remote_web_url(remote_url: str) -> str | None:
    """Convert a web-capable clone URL into a credential-free browser URL.

    HTTP(S) remotes retain their scheme, host, port and repository path.
    Recognised public SSH/Git hosts use their canonical HTTPS route. Local
    locations, unsupported schemes and ambiguous SSH web hosts are omitted.
    No network request is performed.
    """
    raw = remote_url.strip()
    if not raw or _unsafe_text(raw):
        return None
    port = None
    try:
        if "://" in raw:
            parsed = urlsplit(raw)
            host = (parsed.hostname or "").lower()
            scheme = parsed.scheme.lower()
            path = parsed.path
            port = parsed.port
            if scheme in {"ssh", "git+ssh", "git"}:
                if host not in _WEB_SSH_HOSTS or port not in (None, 22 if scheme != "git" else 9418):
                    return None
                scheme, port = "https", None
            elif scheme not in {"http", "https"}:
                return None
        else:
            match = _SCP_REMOTE.fullmatch(raw)
            if match is None:
                return None
            host = match["host"].lower()
            if host not in _WEB_SSH_HOSTS:
                return None
            scheme, path = "https", "/" + match["path"].lstrip("/")
        netloc = _web_host(host)
    except (ValueError, UnicodeError):
        return None
    if not netloc or not path.startswith("/") or "?" in path or "#" in path:
        return None
    path = path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4].rstrip("/")
    segments = path[1:].split("/")
    if not segments or (host in _WEB_SSH_HOSTS and len(segments) < 2):
        return None
    for segment in segments:
        decoded = unquote(segment)
        if (decoded in {"", ".", ".."} or "/" in decoded or _unsafe_text(decoded)):
            return None
    if port is not None:
        netloc += f":{port}"
    # Deliberately reconstruct from hostname/path; never retain credentials,
    # clone query parameters or fragments in a desktop/tooltip destination.
    return urlunsplit((scheme, netloc, path, "", ""))


def select_remote_web_url(remotes: Iterable[Remote]) -> str | None:
    """Prefer origin, otherwise use a sole unambiguous online destination."""
    candidates = set()
    for remote in remotes:
        url = remote_web_url(remote.fetch_url) or remote_web_url(remote.push_url)
        if url is None:
            continue
        if remote.name == "origin":
            return url
        candidates.add(url)
    return next(iter(candidates)) if len(candidates) == 1 else None
