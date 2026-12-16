# gitten
# Copyright (C) 2026 Bruno Machado
# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent registered-repository inventory adapted from the Desk registry model."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class RepositoryRecord:
    repository_id: str
    name: str
    folder: Path


class RepositoryRegistry:
    """Keep a lightweight persistent list without scanning inactive repositories."""

    SCHEMA_VERSION = 1

    def __init__(self) -> None:
        self._repositories: list[RepositoryRecord] = []
        self._active_repository_id = ""

    @staticmethod
    def _normalise_folder(folder: str | Path) -> Path:
        return Path(folder).expanduser().resolve(strict=False)

    @staticmethod
    def _default_name(folder: Path) -> str:
        return folder.name.strip() or "Repository"

    @property
    def repositories(self) -> tuple[RepositoryRecord, ...]:
        return tuple(self._repositories)

    @property
    def active_repository_id(self) -> str:
        return self._active_repository_id

    def load(self, raw: object, active_repository_id: object = "") -> None:
        repositories: list[RepositoryRecord] = []
        seen_ids: set[str] = set()
        seen_folders: set[Path] = set()
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                repository_id = str(item.get("id", "")).strip()
                folder_text = str(item.get("folder", "")).strip()
                name = str(item.get("name", "")).strip()
                if not repository_id or not folder_text or repository_id in seen_ids:
                    continue
                folder = self._normalise_folder(folder_text)
                if folder in seen_folders:
                    continue
                repositories.append(
                    RepositoryRecord(
                        repository_id,
                        name or self._default_name(folder),
                        folder,
                    )
                )
                seen_ids.add(repository_id)
                seen_folders.add(folder)
        self._repositories = repositories
        requested = str(active_repository_id or "").strip()
        self._active_repository_id = requested if self.get(requested) else ""

    def serialise(self) -> list[dict[str, str]]:
        return [
            {"id": item.repository_id, "name": item.name, "folder": str(item.folder)}
            for item in self._repositories
        ]

    def get(self, repository_id: str) -> RepositoryRecord | None:
        return next((item for item in self._repositories if item.repository_id == repository_id), None)

    def find_folder(self, folder: str | Path) -> RepositoryRecord | None:
        normalised = self._normalise_folder(folder)
        return next((item for item in self._repositories if item.folder == normalised), None)

    def add_folder(self, folder: str | Path, name: str = "") -> RepositoryRecord:
        normalised = self._normalise_folder(folder)
        existing = self.find_folder(normalised)
        if existing is not None:
            return existing
        item = RepositoryRecord(
            uuid4().hex,
            name.strip() or self._default_name(normalised),
            normalised,
        )
        self._repositories.append(item)
        return item

    def rename(self, repository_id: str, name: str) -> bool:
        cleaned = name.strip()
        if not cleaned:
            return False
        for index, item in enumerate(self._repositories):
            if item.repository_id == repository_id:
                self._repositories[index] = RepositoryRecord(item.repository_id, cleaned, item.folder)
                return True
        return False

    def relink(self, repository_id: str, folder: str | Path) -> bool:
        normalised = self._normalise_folder(folder)
        duplicate = self.find_folder(normalised)
        if duplicate is not None and duplicate.repository_id != repository_id:
            return False
        for index, item in enumerate(self._repositories):
            if item.repository_id == repository_id:
                self._repositories[index] = RepositoryRecord(item.repository_id, item.name, normalised)
                return True
        return False

    def remove(self, repository_id: str) -> bool:
        if repository_id == self._active_repository_id:
            return False
        original = len(self._repositories)
        self._repositories = [item for item in self._repositories if item.repository_id != repository_id]
        return len(self._repositories) != original

    def set_active(self, repository_id: str) -> bool:
        if not repository_id:
            self._active_repository_id = ""
            return True
        if self.get(repository_id) is None:
            return False
        self._active_repository_id = repository_id
        return True
