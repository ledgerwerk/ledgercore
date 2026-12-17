"""Deterministic storage fingerprints used by migration planning and recovery."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from ledgercore.errors import StorageMigrationError


@dataclass(frozen=True, slots=True)
class StorageFingerprint:
    algorithm: Literal["sha256-tree-v1", "sha256-file-v1"]
    digest: str
    file_count: int
    total_bytes: int

    @property
    def encoded(self) -> str:
        """Return a portable encoded representation: 'algorithm:digest'."""
        return f"{self.algorithm}:{self.digest}"

    def to_mapping(self) -> dict[str, object]:
        """Return the stable journal representation of this fingerprint."""
        return {
            "algorithm": self.algorithm,
            "digest": self.digest,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> StorageFingerprint:
        """Parse a fingerprint and reject malformed journal values."""
        algorithm = value.get("algorithm")
        digest = value.get("digest")
        file_count = value.get("file_count")
        total_bytes = value.get("total_bytes")
        if (
            algorithm not in {"sha256-tree-v1", "sha256-file-v1"}
            or not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or isinstance(file_count, bool)
            or not isinstance(file_count, int)
            or file_count < 0
            or isinstance(total_bytes, bool)
            or not isinstance(total_bytes, int)
            or total_bytes < 0
        ):
            raise StorageMigrationError(
                "invalid storage fingerprint",
                code="STORAGE_MIGRATION_JOURNAL_INVALID",
            )
        return cls(cast(Any, algorithm), digest, file_count, total_bytes)


@dataclass(frozen=True, slots=True)
class StorageFingerprintEntry:
    relative_path: str
    kind: Literal["file", "directory"]
    sha256: str | None
    size: int | None


def _inventory_storage_directory(
    path: Path,
    *,
    ignored_relative_paths: frozenset[str] = frozenset({".ledger-project.toml"}),
) -> tuple[StorageFingerprintEntry, ...]:
    """Build a diagnostic inventory of a directory tree.

    Returns entries in POSIX-relative lexical order. Rejects symlinks
    and special files. Ignores the root .ledger-project.toml marker.
    """
    if not path.exists():
        raise StorageMigrationError(f"fingerprint target {path} does not exist")
    if path.is_symlink() or not path.is_dir():
        raise StorageMigrationError(
            f"fingerprint target {path} is not a regular directory"
        )
    entries: list[StorageFingerprintEntry] = []
    _walk_directory_for_inventory(path, path, entries, ignored_relative_paths)
    return tuple(entries)


def _walk_directory_for_inventory(
    root: Path,
    current: Path,
    entries: list[StorageFingerprintEntry],
    ignored_relative_paths: frozenset[str],
) -> None:
    """Recursively walk and collect directory/file entries."""
    children: list[Path] = []
    for child in current.iterdir():
        children.append(child)
    # POSIX-relative lexical order (case-sensitive)
    children.sort(key=lambda p: p.name)
    for child in children:
        rel = child.relative_to(root).as_posix()
        if current == root and child.name in ignored_relative_paths:
            continue
        if child.is_symlink():
            raise StorageMigrationError(f"fingerprint refuses symlink {child}")
        if child.is_dir():
            entries.append(
                StorageFingerprintEntry(
                    relative_path=rel,
                    kind="directory",
                    sha256=None,
                    size=None,
                )
            )
            _walk_directory_for_inventory(root, child, entries, ignored_relative_paths)
        elif child.is_file():
            raw = child.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            entries.append(
                StorageFingerprintEntry(
                    relative_path=rel,
                    kind="file",
                    sha256=digest,
                    size=len(raw),
                )
            )
        else:
            raise StorageMigrationError(f"fingerprint refuses special file {child}")


def fingerprint_storage_directory(
    path: Path,
    *,
    algorithm: str = "sha256",
    ignored_relative_paths: frozenset[str] = frozenset({".ledger-project.toml"}),
) -> StorageFingerprint:
    """Compute a deterministic sha256-tree-v1 fingerprint of a directory.

    The canonical stream encodes:
        D\\0<relative_path>\\0 for directories
        F\\0<relative_path>\\0<size>\\0<sha256>\\0 for files

    Paths are in POSIX relative form. Entries are sorted in POSIX-relative
    lexical order. Symlinks and special files are rejected.
    """
    if algorithm != "sha256":
        raise StorageMigrationError(
            f"unsupported fingerprint algorithm {algorithm!r}",
            code="STORAGE_MIGRATION_INVALID_ARGUMENT",
        )
    entries = _inventory_storage_directory(
        path, ignored_relative_paths=ignored_relative_paths
    )
    hasher = hashlib.sha256()
    file_count = 0
    total_bytes = 0
    for entry in entries:
        if entry.kind == "directory":
            hasher.update(f"D\0{entry.relative_path}\0".encode())
        else:
            assert entry.sha256 is not None
            assert entry.size is not None
            hasher.update(
                f"F\0{entry.relative_path}\0{entry.size}\0{entry.sha256}\0".encode()
            )
            file_count += 1
            total_bytes += entry.size
    return StorageFingerprint(
        algorithm="sha256-tree-v1",
        digest=hasher.hexdigest(),
        file_count=file_count,
        total_bytes=total_bytes,
    )


def fingerprint_storage_file(
    path: Path, *, algorithm: str = "sha256"
) -> StorageFingerprint:
    """Compute a deterministic sha256-file-v1 fingerprint of a regular file.

    The canonical representation is path-independent:
        F\\0<size>\\0<content-sha256>
    """
    if algorithm != "sha256":
        raise StorageMigrationError(
            f"unsupported fingerprint algorithm {algorithm!r}",
            code="STORAGE_MIGRATION_INVALID_ARGUMENT",
        )
    if not path.exists():
        raise StorageMigrationError(f"fingerprint target {path} does not exist")
    if path.is_symlink() or not path.is_file():
        raise StorageMigrationError(f"fingerprint target {path} is not a regular file")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    hasher = hashlib.sha256()
    hasher.update(f"F\\0{len(raw)}\\0{digest}".encode())
    return StorageFingerprint(
        algorithm="sha256-file-v1",
        digest=hasher.hexdigest(),
        file_count=1,
        total_bytes=len(raw),
    )
