from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import ledgercore.storage_binding as storage_binding
from ledgercore.config import LedgerProjectLocator
from ledgercore.errors import StorageBindingError
from ledgercore.layout import PlatformRoots, resolve_ledger_layout
from ledgercore.manifest import parse_ledger_manifest_v3
from ledgercore.storage_binding import (
    StorageBinding,
    initialize_external_store,
    initialize_storage_binding,
    read_storage_binding,
    storage_binding_from_mapping,
    storage_binding_to_mapping,
    validate_external_store,
    validate_ledger_layout_storage,
    validate_storage_binding,
    write_storage_binding,
)

UUID = "081c7c05-2d10-42b7-9b37-3d814c2f400a"


def test_binding_markers_validate_project_and_external_storage(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / ".ledger").mkdir(parents=True)
    initialize_external_store(tmp_path / "ledger")
    locator = LedgerProjectLocator(
        project,
        project / ".ledger",
        project / ".ledger/ledger.toml",
        project / ".ledger/ledger.local.toml",
        "canonical",
    )
    manifest = parse_ledger_manifest_v3(
        {
            "schema_version": 3,
            "project": {"uuid": UUID},
            "ledgers": {
                "taskledger": {
                    "mounts": {
                        "config-data": {"storage": "project"},
                        "data": {"storage": "external", "root": "../ledger"},
                    }
                }
            },
        }
    )
    layout = resolve_ledger_layout(
        locator,
        manifest,
        "taskledger",
        platform_roots=PlatformRoots(tmp_path / "data", tmp_path / "cache"),
    )
    initialize_storage_binding(layout.mounts["data"])
    assert read_storage_binding(layout.mounts["data"].path).mount == "data"
    report = validate_ledger_layout_storage(layout)
    assert report.valid


def _sample_binding(**overrides: object) -> StorageBinding:
    defaults = {
        "schema_version": 1,
        "layout_version": 3,
        "project_uuid": UUID,
        "project_name": "example",
        "tool": "taskledger",
        "mount": "data",
        "storage": "external",
    }
    defaults.update(overrides)
    return StorageBinding(**defaults)  # type: ignore[arg-type]


def test_mapping_roundtrip_preserves_all_fields() -> None:
    binding = _sample_binding()
    mapping = storage_binding_to_mapping(binding)
    restored = storage_binding_from_mapping(mapping, source="test")
    assert restored == binding


def test_mapping_roundtrip_external_to_user_data() -> None:
    source = _sample_binding(storage="external")
    dest = _sample_binding(storage="user-data")
    s_map = storage_binding_to_mapping(source)
    d_map = storage_binding_to_mapping(dest)
    assert s_map["storage"] == "external"
    assert d_map["storage"] == "user-data"
    assert storage_binding_from_mapping(s_map, source="test") == source
    assert storage_binding_from_mapping(d_map, source="test") == dest


def test_mapping_project_name_none_omitted_and_restored() -> None:
    binding = _sample_binding(project_name=None)
    mapping = storage_binding_to_mapping(binding)
    assert "project_name" not in mapping
    restored = storage_binding_from_mapping(mapping, source="test")
    assert restored.project_name is None


def test_mapping_nonnull_project_name_preserved() -> None:
    binding = _sample_binding(project_name="my-project")
    mapping = storage_binding_to_mapping(binding)
    assert mapping["project_name"] == "my-project"
    restored = storage_binding_from_mapping(mapping, source="test")
    assert restored.project_name == "my-project"


def test_mapping_rejects_missing_required_field() -> None:
    binding = _sample_binding()
    mapping = storage_binding_to_mapping(binding)
    del mapping["project_uuid"]
    with pytest.raises(StorageBindingError):
        storage_binding_from_mapping(mapping, source="test")


def test_mapping_rejects_invalid_storage() -> None:
    binding = _sample_binding()
    mapping = storage_binding_to_mapping(binding)
    mapping["storage"] = "invalid-kind"
    with pytest.raises(StorageBindingError):
        storage_binding_from_mapping(mapping, source="test")


def test_mapping_rejects_invalid_schema_layout() -> None:
    binding = _sample_binding()
    mapping = storage_binding_to_mapping(binding)
    mapping["schema_version"] = 99
    with pytest.raises(StorageBindingError):
        storage_binding_from_mapping(mapping, source="test")


def test_marker_roundtrip_uses_mapping_helpers_for_optional_project_name(
    tmp_path: Path,
) -> None:
    marker = tmp_path / ".ledger-project.toml"
    binding = _sample_binding(project_name="named-project")

    write_storage_binding(marker, binding)

    assert read_storage_binding(marker) == binding


def test_mapping_rejects_non_table() -> None:
    with pytest.raises(StorageBindingError):
        storage_binding_from_mapping([], source="test")  # type: ignore[arg-type]


def _resolved_mount(path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        path=path,
        project_uuid=UUID,
        tool="taskledger",
        name="data",
        storage="external",
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", True),
        ("layout_version", 2),
        ("project_uuid", ""),
        ("project_name", ""),
        ("tool", ""),
        ("mount", ""),
        ("storage", "workspace"),
    ],
)
def test_mapping_rejects_invalid_binding_fields(field: str, value: object) -> None:
    mapping = storage_binding_to_mapping(_sample_binding())
    mapping[field] = value

    with pytest.raises(StorageBindingError):
        storage_binding_from_mapping(mapping, source="test")


@pytest.mark.parametrize("storage", ["repository", "workspace", "user-cache"])
def test_mapping_rejects_legacy_storage_classes(storage: str) -> None:
    mapping = storage_binding_to_mapping(_sample_binding())
    mapping["storage"] = storage

    with pytest.raises(StorageBindingError, match="unsupported storage"):
        storage_binding_from_mapping(mapping, source="test")


def test_initialize_binding_rejects_conflicting_owner_without_overwrite(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "existing"
    destination.mkdir()
    conflicting = _sample_binding(project_uuid="another-project")
    write_storage_binding(destination, conflicting)
    marker = destination / ".ledger-project.toml"
    marker_before = marker.read_bytes()
    mount = _resolved_mount(destination)

    with pytest.raises(StorageBindingError, match="belongs to another location"):
        initialize_storage_binding(mount, require_empty=False)

    assert marker.read_bytes() == marker_before
    report = validate_storage_binding(mount, expected=_sample_binding())
    assert not report.valid
    assert report.binding == conflicting
    assert report.reason is not None and "binding mismatch" in report.reason


def test_initialize_binding_rejects_nonempty_unbound_directory(tmp_path: Path) -> None:
    destination = tmp_path / "unbound"
    destination.mkdir()
    (destination / "records.txt").write_text("records\n", encoding="utf-8")

    with pytest.raises(StorageBindingError, match="non-empty and unbound"):
        initialize_storage_binding(_resolved_mount(destination))


def test_read_binding_wraps_malformed_toml(tmp_path: Path) -> None:
    marker = tmp_path / ".ledger-project.toml"
    marker.write_text("schema_version = [", encoding="utf-8")

    with pytest.raises(StorageBindingError, match="unable to read") as raised:
        read_storage_binding(marker)

    assert raised.value.__cause__ is not None


def test_write_binding_wraps_atomic_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = tmp_path / ".ledger-project.toml"
    failure = OSError("read-only storage root")

    def fail_write(*args: object, **kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(storage_binding, "atomic_write_text", fail_write)

    with pytest.raises(StorageBindingError, match="unable to write") as raised:
        write_storage_binding(marker, _sample_binding())

    assert raised.value.__cause__ is failure


def test_platform_root_file_error_is_wrapped(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / ".ledger").mkdir(parents=True)
    platform_data = tmp_path / "platform-data"
    platform_data.write_text("not a directory", encoding="utf-8")
    locator = LedgerProjectLocator(
        project,
        project / ".ledger",
        project / ".ledger/ledger.toml",
        project / ".ledger/ledger.local.toml",
        "canonical",
    )
    manifest = parse_ledger_manifest_v3(
        {
            "schema_version": 3,
            "project": {"uuid": UUID},
            "ledgers": {"taskledger": {"mounts": {"data": {"storage": "user-data"}}}},
        }
    )
    layout = resolve_ledger_layout(
        locator,
        manifest,
        "taskledger",
        platform_roots=PlatformRoots(platform_data, tmp_path / "platform-cache"),
    )

    with pytest.raises(StorageBindingError) as raised:
        initialize_storage_binding(layout.mounts["data"])

    assert isinstance(raised.value.__cause__, OSError)
    assert platform_data.read_text(encoding="utf-8") == "not a directory"


def test_read_binding_propagates_unexpected_parser_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = tmp_path / ".ledger-project.toml"
    marker.write_text("schema_version = 1\n", encoding="utf-8")

    def fail_parse(*args: object, **kwargs: object) -> StorageBinding:
        raise RuntimeError("internal binding parser error")

    monkeypatch.setattr(storage_binding, "_parse_binding", fail_parse)
    with pytest.raises(RuntimeError, match="internal binding parser error"):
        read_storage_binding(marker)


def test_validate_external_store_wraps_malformed_toml(tmp_path: Path) -> None:
    marker = tmp_path / ".ledger-store.toml"
    marker.write_text("schema_version = [", encoding="utf-8")

    with pytest.raises(
        StorageBindingError, match="unable to read external store marker"
    ) as raised:
        validate_external_store(tmp_path)

    assert raised.value.__cause__ is not None


def test_validate_external_store_rejects_invalid_identity(tmp_path: Path) -> None:
    marker = tmp_path / ".ledger-store.toml"
    marker.write_text('schema_version = 2\nkind = "other"\n', encoding="utf-8")

    with pytest.raises(StorageBindingError, match="has invalid identity"):
        validate_external_store(tmp_path)
