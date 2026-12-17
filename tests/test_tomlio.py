from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import ledgercore.tomlio as tomlio
from ledgercore.errors import LedgerLayoutError, TomlConfigError
from ledgercore.manifest import (
    LedgerLocalOverrides,
    MountOverride,
    parse_ledger_manifest_v3,
)
from ledgercore.tomlio import (
    read_ledger_local_config,
    read_ledger_manifest,
    write_ledger_local_config,
    write_ledger_manifest,
)

UUID = "081c7c05-2d10-42b7-9b37-3d814c2f400a"


def test_manifest_and_local_config_round_trip(tmp_path: Path) -> None:
    manifest = parse_ledger_manifest_v3(
        {
            "schema_version": 3,
            "project": {"uuid": UUID, "name": "example"},
            "ledgers": {
                "taskledger": {
                    "mounts": {
                        "data": {"storage": "external", "root": "../ledger"},
                        "indexes": {"storage": "cache"},
                    }
                }
            },
        }
    )
    path = tmp_path / "ledger.toml"
    write_ledger_manifest(path, manifest)
    assert path.read_text(encoding="utf-8").endswith("\n")
    assert read_ledger_manifest(path).project_uuid == UUID

    overrides = LedgerLocalOverrides(
        3, {"taskledger": {"data": MountOverride(storage="user-data")}}
    )
    local_path = tmp_path / "ledger.local.toml"
    write_ledger_local_config(local_path, overrides)
    assert read_ledger_local_config(local_path, base=manifest) == overrides


def _sample_manifest(*, name: str = "example", root: str = "../ledger"):
    return parse_ledger_manifest_v3(
        {
            "schema_version": 3,
            "project": {"uuid": UUID, "name": name},
            "ledgers": {
                "taskledger": {
                    "mounts": {"data": {"storage": "external", "root": root}}
                }
            },
        }
    )


@pytest.mark.parametrize("reader", ["manifest", "local"])
@pytest.mark.parametrize("contents", ["schema_version = [", None])
def test_readers_wrap_malformed_and_missing_files(
    reader: str, contents: str | None, tmp_path: Path
) -> None:
    path = tmp_path / "malformed.toml"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")

    with pytest.raises(
        TomlConfigError, match="Unable to read TOML configuration"
    ) as raised:
        if reader == "manifest":
            read_ledger_manifest(path)
        else:
            read_ledger_local_config(path, base=_sample_manifest())

    assert raised.value.__cause__ is not None
    assert str(path) in str(raised.value)


def test_readers_preserve_schema_validation_errors(tmp_path: Path) -> None:
    manifest_path = tmp_path / "ledger.toml"
    manifest_path.write_text("schema_version = 3\n", encoding="utf-8")

    with pytest.raises(LedgerLayoutError, match="project must be a table"):
        read_ledger_manifest(manifest_path)

    local_path = tmp_path / "ledger.local.toml"
    local_path.write_text(
        'schema_version = 3\n[ledgers.other.mounts.data]\nstorage = "user-data"\n',
        encoding="utf-8",
    )
    with pytest.raises(LedgerLayoutError, match="unknown tool"):
        read_ledger_local_config(local_path, base=_sample_manifest())


def test_writers_reject_non_schema3_models(tmp_path: Path) -> None:
    manifest_path = tmp_path / "ledger.toml"
    with pytest.raises(TomlConfigError, match="writers emit schema version 3 only"):
        write_ledger_manifest(
            manifest_path, replace(_sample_manifest(), schema_version=2)
        )
    assert not manifest_path.exists()

    local_path = tmp_path / "ledger.local.toml"
    with pytest.raises(TomlConfigError, match="writers emit schema version 3 only"):
        write_ledger_local_config(local_path, LedgerLocalOverrides(2, {}))
    assert not local_path.exists()


def test_writers_wrap_atomic_write_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = OSError("read-only directory")

    def fail_write(path: Path, text: str) -> None:
        raise failure

    monkeypatch.setattr(tomlio, "atomic_write_text", fail_write)

    with pytest.raises(
        TomlConfigError, match="Unable to write TOML configuration"
    ) as raised:
        write_ledger_manifest(tmp_path / "ledger.toml", _sample_manifest())
    assert raised.value.__cause__ is failure

    with pytest.raises(
        TomlConfigError, match="Unable to write TOML configuration"
    ) as raised:
        write_ledger_local_config(
            tmp_path / "ledger.local.toml", LedgerLocalOverrides(3, {})
        )
    assert raised.value.__cause__ is failure


def test_writers_preserve_comments_when_updating_existing_files(tmp_path: Path) -> None:
    manifest_path = tmp_path / "ledger.toml"
    manifest_path.write_text(
        "# keep manifest note\n"
        "schema_version = 3\n\n"
        "[project]\n"
        "# keep project note\n"
        f'uuid = "{UUID}"\n'
        'name = "old name"\n\n'
        "[ledgers.taskledger.mounts.data]\n"
        "# keep mount note\n"
        'storage = "external"\n'
        'root = "../old-ledger"\n',
        encoding="utf-8",
    )
    write_ledger_manifest(
        manifest_path, _sample_manifest(name="new name", root="../new-ledger")
    )
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "# keep manifest note" in manifest_text
    assert "# keep project note" in manifest_text
    assert "# keep mount note" in manifest_text
    assert 'name = "new name"' in manifest_text
    assert 'root = "../new-ledger"' in manifest_text

    local_path = tmp_path / "ledger.local.toml"
    local_path.write_text(
        "# keep local note\n"
        "schema_version = 3\n\n"
        "[ledgers.taskledger.mounts.data]\n"
        "# keep local mount note\n"
        'storage = "external"\n'
        'root = "../old-ledger"\n',
        encoding="utf-8",
    )
    overrides = LedgerLocalOverrides(
        3, {"taskledger": {"data": MountOverride(storage="user-data")}}
    )
    write_ledger_local_config(local_path, overrides)
    local_text = local_path.read_text(encoding="utf-8")
    assert "# keep local note" in local_text
    assert "# keep local mount note" in local_text
    assert 'storage = "user-data"' in local_text
    assert "root =" not in local_text


@pytest.mark.parametrize("reader", ["manifest", "local"])
def test_readers_wrap_non_mapping_document_roots(
    reader: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "document.toml"
    path.write_text("test input", encoding="utf-8")
    monkeypatch.setattr(tomlio, "parse", lambda _: [])

    with pytest.raises(TomlConfigError, match="Invalid") as raised:
        if reader == "manifest":
            read_ledger_manifest(path)
        else:
            read_ledger_local_config(path, base=_sample_manifest())

    assert raised.value.__cause__ is not None


@pytest.mark.parametrize("reader", ["manifest", "local"])
def test_readers_propagate_unexpected_parser_errors(
    reader: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "ledger.toml"
    path.write_text("schema_version = 3\n", encoding="utf-8")

    def fail_parser(*args: object, **kwargs: object) -> object:
        raise RuntimeError("internal parser error")

    parser_name = (
        "parse_ledger_project_manifest"
        if reader == "manifest"
        else "parse_ledger_local_overrides_v3"
    )
    monkeypatch.setattr(tomlio, parser_name, fail_parser)

    with pytest.raises(RuntimeError, match="internal parser error"):
        if reader == "manifest":
            read_ledger_manifest(path)
        else:
            read_ledger_local_config(path, base=_sample_manifest())


@pytest.mark.parametrize("writer", ["manifest", "local"])
def test_writers_leave_malformed_existing_toml_untouched(
    writer: str, tmp_path: Path
) -> None:
    path = tmp_path / "malformed.toml"
    path.write_text("[unclosed", encoding="utf-8")
    original = path.read_bytes()

    with pytest.raises(TomlConfigError, match="Unable to read TOML configuration"):
        if writer == "manifest":
            write_ledger_manifest(path, _sample_manifest())
        else:
            write_ledger_local_config(path, LedgerLocalOverrides(3, {}))

    assert path.read_bytes() == original
