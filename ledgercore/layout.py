"""Typed Ledger-family project layout parsing and resolution."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from ledgercore._legacy_layout_v2 import (
    LedgerLocalConfig,
    LedgerMount,
    LedgerProjectManifest,
    LedgerRegistration,
    ToolConfigDefinition,
    _check_locator_consistency,
    _freeze_mapping,
    _require_safe_segment,
    derive_checkout_id,
    parse_ledger_local_config,
    parse_ledger_project_manifest,
    resolve_ledger_layout,
)
from ledgercore.config import LedgerProjectLocator
from ledgercore.errors import LedgerLayoutError

StorageClass = Literal["repository", "workspace", "cache"]
StorageScope = Literal["project", "checkout"]
ConfigLocation = Literal["project", "workspace"]
StorageResolutionSource = Literal[
    "repository",
    "explicit",
    "environment",
    "local-root",
    "local-provider",
    "manifest-default",
]


@dataclass(frozen=True)
class PlatformRoots:
    user_data: Path
    user_cache: Path


@dataclass(frozen=True)
class ResolvedMount:
    name: str
    storage: StorageClass
    scope: StorageScope | None
    scoped_root: Path
    path: Path
    source: StorageResolutionSource
    root: Path | None = None
    binding_path: Path | None = None
    project_uuid: str | None = None
    tool: str | None = None


@dataclass(frozen=True)
class ResolvedLedgerLayout:
    ledger_name: str
    project_uuid: str
    project_root: Path
    config_root: Path
    manifest_path: Path
    local_config_path: Path
    tool_config_path: Path | None
    checkout_id: str | None
    mounts: Mapping[str, ResolvedMount]
    config_binding_path: Path | None = None


def _resolve_schema3_layout(
    locator: LedgerProjectLocator,
    manifest: Any,
    ledger_name: str,
    *,
    local_overrides: object | None,
    cache_root: Path | None,
    checkout_id: str | None,
    environ: Mapping[str, str] | None,
    platform_roots: PlatformRoots | None,
) -> ResolvedLedgerLayout:
    from platformdirs import user_cache_path, user_data_path

    from ledgercore.manifest import (
        LedgerLocalOverrides,
        apply_ledger_local_overrides,
    )
    from ledgercore.storage_paths import (
        derive_cache_mount_path,
        derive_external_mount_path,
        derive_project_mount_path,
        derive_tool_config_path,
        derive_user_data_mount_path,
        resolve_external_root,
    )
    from ledgercore.storage_paths import (
        derive_checkout_id as derive_schema3_checkout_id,
    )

    if locator.is_legacy:
        raise LedgerLayoutError(
            "legacy project locators support discovery only; resolve from "
            "canonical .ledger/ledger.toml"
        )
    _check_locator_consistency(locator)
    project_root = locator.project_root.resolve(strict=False)
    config_root = locator.config_root.resolve(strict=False)
    registration = manifest.ledgers.get(ledger_name)
    if registration is None:
        raise LedgerLayoutError(f"unknown ledger registration: {ledger_name}")
    overrides = local_overrides
    if overrides is None:
        overrides = LedgerLocalOverrides(schema_version=3, ledgers=_freeze_mapping({}))
    effective = apply_ledger_local_overrides(manifest, overrides)  # type: ignore[arg-type]
    effective_registration = effective[ledger_name]
    env = os.environ if environ is None else environ
    roots = platform_roots or PlatformRoots(
        user_data=Path(user_data_path("ledgerwerk", appauthor=False)),
        user_cache=Path(user_cache_path("ledgerwerk", appauthor=False)),
    )
    cache_base = (cache_root or roots.user_cache).resolve(strict=False)
    needs_checkout = any(
        mount.storage == "cache" for mount in effective_registration.mounts.values()
    )
    selected_checkout = None
    if needs_checkout:
        selected_checkout = (
            checkout_id
            or env.get("LEDGER_CHECKOUT_ID")
            or derive_schema3_checkout_id(project_root)
        )
        selected_checkout = _require_safe_segment(selected_checkout, "checkout_id")
    resolved_mounts: dict[str, ResolvedMount] = {}
    for mount_name, mount in effective_registration.mounts.items():
        if mount.storage == "project":
            root = (project_root / ".ledger" / ledger_name).resolve(strict=False)
            path = derive_project_mount_path(project_root, ledger_name, mount_name)
            scope: StorageScope = "project"
        elif mount.storage == "external":
            assert mount.external_root is not None
            root = resolve_external_root(mount.external_root, project_root=project_root)
            path = derive_external_mount_path(
                mount.external_root,
                ledger_name,
                manifest.project_uuid,
                mount_name,
                project_root=project_root,
            )
            scope = "project"
        elif mount.storage == "user-data":
            root = roots.user_data.resolve(strict=False)
            path = derive_user_data_mount_path(
                root,
                ledger_name,
                manifest.project_uuid,
                mount_name,
            )
            scope = "project"
        else:
            if selected_checkout is None:
                raise LedgerLayoutError("cache resolution requires a checkout ID")
            root = cache_base
            path = derive_cache_mount_path(
                root,
                ledger_name,
                manifest.project_uuid,
                selected_checkout,
                mount_name,
            )
            scope = "checkout"
        source = cast(Any, mount.source)
        resolved_mounts[mount_name] = ResolvedMount(
            name=mount_name,
            storage=cast(Any, mount.storage),
            scope=scope,
            scoped_root=root,
            path=path,
            source=source,
            root=root,
            binding_path=path / ".ledger-project.toml",
            project_uuid=manifest.project_uuid,
            tool=ledger_name,
        )
    config_path = derive_tool_config_path(project_root, ledger_name)
    return ResolvedLedgerLayout(
        ledger_name=ledger_name,
        project_uuid=manifest.project_uuid,
        project_root=project_root,
        config_root=config_root,
        manifest_path=locator.manifest_path.resolve(strict=False),
        local_config_path=locator.local_config_path.resolve(strict=False),
        tool_config_path=config_path,
        checkout_id=selected_checkout,
        mounts=_freeze_mapping(resolved_mounts),
        config_binding_path=config_path.parent / ".ledger-project.toml",
    )


__all__ = [
    "ConfigLocation",
    "LedgerLocalConfig",
    "LedgerMount",
    "LedgerProjectManifest",
    "LedgerRegistration",
    "PlatformRoots",
    "ResolvedLedgerLayout",
    "ResolvedMount",
    "StorageClass",
    "StorageResolutionSource",
    "StorageScope",
    "ToolConfigDefinition",
    "derive_checkout_id",
    "parse_ledger_local_config",
    "parse_ledger_project_manifest",
    "resolve_ledger_layout",
]
