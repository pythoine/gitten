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

    def ordered_repositories(self) -> tuple[RepositoryRecord, ...]:
        """Alphabetical presentation/navigation; never reorder the persisted register."""
        return tuple(sorted(self._repositories, key=lambda record: (record.name.casefold(), record.repository_id)))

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


@dataclass(frozen=True, slots=True)
class ProfileRecord:
    profile_id: str
    name: str
    repository_ids: tuple[str, ...]


class ProfileRegistry:
    """Persist named repository sets and their last open repository by stable ID."""

    SCHEMA_VERSION = 2

    def __init__(self) -> None:
        self._profiles: list[ProfileRecord] = []
        self._active_profile_id = ""
        self._last_repository_ids: dict[str, str] = {}

    @property
    def profiles(self) -> tuple[ProfileRecord, ...]:
        return tuple(self._profiles)

    def ordered_profiles(self) -> tuple[ProfileRecord, ...]:
        """Presentation/cycling order only; storage and membership remain unchanged."""
        return tuple(sorted(self._profiles, key=lambda profile: (profile.name.casefold(), profile.profile_id)))

    @property
    def active_profile_id(self) -> str:
        return self._active_profile_id

    def load(self, raw: object, active_profile_id: object = "",
             last_repository_ids: object = None) -> None:
        profiles: list[ProfileRecord] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                profile_id = str(item.get("id", "")).strip()
                name = str(item.get("name", "")).strip()
                repositories = item.get("repositories", [])
                if (not profile_id or not name or profile_id in seen_ids
                        or name.casefold() in seen_names or not isinstance(repositories, list)):
                    continue
                repository_ids: list[str] = []
                seen_repositories: set[str] = set()
                for repository_id in repositories:
                    value = str(repository_id).strip()
                    if value and value not in seen_repositories:
                        repository_ids.append(value)
                        seen_repositories.add(value)
                profiles.append(ProfileRecord(profile_id, name, tuple(repository_ids)))
                seen_ids.add(profile_id)
                seen_names.add(name.casefold())
        self._profiles = profiles
        requested = str(active_profile_id or "").strip()
        self._active_profile_id = requested if self.get(requested) else ""
        self._last_repository_ids = {}
        if isinstance(last_repository_ids, dict):
            for scope, repository_id in last_repository_ids.items():
                if isinstance(scope, str) and isinstance(repository_id, str):
                    self.remember_repository(scope, repository_id)

    def serialise(self) -> list[dict[str, object]]:
        return [
            {
                "id": item.profile_id,
                "name": item.name,
                "repositories": list(item.repository_ids),
            }
            for item in self._profiles
        ]

    def get(self, profile_id: str) -> ProfileRecord | None:
        return next((item for item in self._profiles if item.profile_id == profile_id), None)

    def add(self, name: str) -> ProfileRecord | None:
        cleaned = name.strip()
        if not cleaned or cleaned.casefold() == "all repositories" or any(
                item.name.casefold() == cleaned.casefold() for item in self._profiles):
            return None
        item = ProfileRecord(uuid4().hex, cleaned, ())
        self._profiles.append(item)
        return item

    def rename(self, profile_id: str, name: str) -> bool:
        cleaned = name.strip()
        if not cleaned or cleaned.casefold() == "all repositories":
            return False
        if any(item.profile_id != profile_id and item.name.casefold() == cleaned.casefold()
               for item in self._profiles):
            return False
        for index, item in enumerate(self._profiles):
            if item.profile_id == profile_id:
                self._profiles[index] = ProfileRecord(item.profile_id, cleaned, item.repository_ids)
                return True
        return False

    def remove(self, profile_id: str) -> bool:
        original = len(self._profiles)
        self._profiles = [item for item in self._profiles if item.profile_id != profile_id]
        changed = len(self._profiles) != original
        if changed:
            self._last_repository_ids.pop(profile_id, None)
            if self._active_profile_id == profile_id:
                self._active_profile_id = ""
        return changed

    def set_active(self, profile_id: str) -> bool:
        if not profile_id:
            self._active_profile_id = ""
            return True
        if self.get(profile_id) is None:
            return False
        self._active_profile_id = profile_id
        return True

    def set_membership(self, profile_id: str, repository_id: str, included: bool) -> bool:
        for index, item in enumerate(self._profiles):
            if item.profile_id != profile_id:
                continue
            repository_ids = list(item.repository_ids)
            if included and repository_id not in repository_ids:
                repository_ids.append(repository_id)
            elif not included and repository_id in repository_ids:
                repository_ids.remove(repository_id)
                if self._last_repository_ids.get(profile_id) == repository_id:
                    self._last_repository_ids.pop(profile_id, None)
            else:
                return False
            self._profiles[index] = ProfileRecord(item.profile_id, item.name, tuple(repository_ids))
            return True
        return False

    def prune_repository_ids(self, valid_repository_ids: set[str]) -> bool:
        changed = False
        for index, item in enumerate(self._profiles):
            filtered = tuple(repository_id for repository_id in item.repository_ids
                             if repository_id in valid_repository_ids)
            if filtered != item.repository_ids:
                self._profiles[index] = ProfileRecord(item.profile_id, item.name, filtered)
                changed = True
        for scope, repository_id in tuple(self._last_repository_ids.items()):
            if repository_id not in valid_repository_ids or not self.contains(repository_id, scope):
                del self._last_repository_ids[scope]
                changed = True
        return changed

    def contains(self, repository_id: str, profile_id: str | None = None) -> bool:
        scope = self._active_profile_id if profile_id is None else profile_id
        if not scope:
            return True
        profile = self.get(scope)
        return profile is not None and repository_id in profile.repository_ids

    def scoped_repositories(self, registry: RepositoryRegistry) -> tuple[RepositoryRecord, ...]:
        return tuple(record for record in registry.ordered_repositories() if self.contains(record.repository_id))

    def remember_repository(self, profile_id: str, repository_id: str) -> bool:
        if profile_id and self.get(profile_id) is None:
            return False
        if not repository_id:
            self._last_repository_ids.pop(profile_id, None)
            return True
        if not self.contains(repository_id, profile_id):
            return False
        self._last_repository_ids[profile_id] = repository_id
        return True

    def remembered_repository(self, profile_id: str | None = None) -> str:
        scope = self._active_profile_id if profile_id is None else profile_id
        return self._last_repository_ids.get(scope, "")

    def serialise_last_repositories(self) -> dict[str, str]:
        return dict(self._last_repository_ids)

    def scoped_recent_paths(self, registry: RepositoryRegistry, paths: list[str]) -> list[str]:
        if not self._active_profile_id:
            return list(paths)
        # Use stable registry identities, but preserve the existing path-based MRU order.
        folders = {str(record.folder) for record in self.scoped_repositories(registry)}
        return [path for path in paths if path in folders]

    def active_repository_ids(self) -> set[str] | None:
        """Return None for the implicit All Repositories profile."""
        profile = self.get(self._active_profile_id)
        return None if profile is None else set(profile.repository_ids)
