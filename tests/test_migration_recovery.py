from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import ledgercore.migration as migration
from ledgercore.errors import StorageMigrationError
from ledgercore.migration import (
    DestinationPrecondition,
    Schema3MigrationJournal,
    StorageMigrationHooks,
    StorageMigrationItem,
    StorageMigrationPlan,
    execute_storage_migration,
    fingerprint_storage_directory,
    inspect_storage_migration,
    inspect_storage_migration_destination,
    recover_storage_migration,
)
from ledgercore.overrides import LedgerLocalOverrides
from ledgercore.storage_binding import StorageBinding, write_storage_binding


def _binding(project_uuid: str, mount: str, storage: str) -> StorageBinding:
    return StorageBinding(
        schema_version=1,
        layout_version=3,
        project_uuid=project_uuid,
        project_name=None,
        tool="example",
        mount=mount,
        storage=storage,  # type: ignore[arg-type]
    )


def _plan(tmp_path: Path) -> tuple[StorageMigrationPlan, Path, Path]:
    root = tmp_path / "project"
    (root / ".ledger").mkdir(parents=True)
    source = tmp_path / "source"
    source.mkdir()
    source_binding = _binding("project", "data", "external")
    write_storage_binding(source, source_binding)
    (source / "records.txt").write_text("records\n", encoding="utf-8")
    destination = tmp_path / "destination"
    destination_binding = _binding("project", "data", "user-data")
    plan = StorageMigrationPlan(
        migration_id="recovery-test-0001",
        project_uuid="project",
        items=(
            StorageMigrationItem(
                component="mount",
                tool_name="example",
                mount_name="data",
                source=source,
                destination=destination,
                source_binding=source_binding,
                destination_binding=destination_binding,
                strategy="copy",
                expected_source_fingerprint=fingerprint_storage_directory(source),
                expected_before=DestinationPrecondition("absent"),
            ),
        ),
        config_changes=LedgerLocalOverrides(3, {}),
    )
    return plan, root, source


def test_required_hooks_are_journaled_and_run_in_order(tmp_path: Path) -> None:
    plan, root, source = _plan(tmp_path)
    assert inspect_storage_migration_destination(plan.items[0]).state == "absent"
    events: list[str] = []
    hooks = StorageMigrationHooks(
        quiescence_check=lambda: events.append("quiesce"),
        validate_staged=lambda index: events.append(f"staged:{index}"),
        validate_activated=lambda index: events.append(f"activated:{index}"),
        finalize=lambda: events.append("finalize"),
        requires_staged_validation=True,
        requires_activated_validation=True,
        requires_finalization=True,
    )

    result = execute_storage_migration(plan, project_root=root, hooks=hooks)

    assert result.phase == "complete"
    assert source.exists()
    assert events == ["quiesce", "staged:0", "activated:0", "finalize"]
    journal = inspect_storage_migration(result.journal_path)
    assert isinstance(journal, Schema3MigrationJournal)
    assert journal.schema_version == 3
    assert journal.quiescence_completed is True
    assert journal.staged_validated == (0,)
    assert journal.activated_validated == (0,)
    assert journal.finalized is True
    assert journal.items[0].state == "complete"


def test_missing_required_hook_fails_before_filesystem_mutation(tmp_path: Path) -> None:
    plan, root, source = _plan(tmp_path)
    hooks = StorageMigrationHooks(requires_finalization=True)

    with pytest.raises(StorageMigrationError) as raised:
        execute_storage_migration(plan, project_root=root, hooks=hooks)

    assert raised.value.code == "STORAGE_MIGRATION_HOOK_REQUIRED"
    assert source.exists()
    assert not (root / ".ledger" / "migrations").exists()


def test_failed_finalization_can_be_inspected_and_resumed(tmp_path: Path) -> None:
    plan, root, source = _plan(tmp_path)

    def fail_finalize() -> None:
        raise RuntimeError("operator callback interrupted")

    with pytest.raises(StorageMigrationError) as raised:
        execute_storage_migration(
            plan,
            project_root=root,
            hooks=StorageMigrationHooks(
                finalize=fail_finalize, requires_finalization=True
            ),
        )
    assert raised.value.code == "STORAGE_MIGRATION_HOOK_FAILED"
    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    assessment = inspect_storage_migration(journal_path)
    assert isinstance(assessment, Schema3MigrationJournal)
    assert assessment.phase == "failed"
    assert assessment.error is not None

    dry_run = recover_storage_migration(journal_path, dry_run=True, project_root=root)
    assert dry_run.recommendation == "resume"
    recovered = recover_storage_migration(
        journal_path,
        policy="auto",
        project_root=root,
        hooks=StorageMigrationHooks(finalize=lambda: None, requires_finalization=True),
    )

    assert recovered.phase == "complete"
    assert source.exists()


def test_explicit_rollback_restores_source_layout_without_touching_source(
    tmp_path: Path,
) -> None:
    plan, root, source = _plan(tmp_path)

    with pytest.raises(StorageMigrationError):
        execute_storage_migration(
            plan,
            project_root=root,
            hooks=StorageMigrationHooks(
                finalize=lambda: (_ for _ in ()).throw(RuntimeError("stop")),
                requires_finalization=True,
            ),
        )

    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    rolled_back = recover_storage_migration(
        journal_path, policy="rollback", project_root=root
    )

    assert rolled_back.phase == "rolled-back"
    assert source.exists()
    assert not plan.items[0].destination.exists()
    assert not (root / ".ledger" / "ledger.local.toml").exists()


def test_recovery_dry_run_is_non_mutating(tmp_path: Path) -> None:
    plan, root, _ = _plan(tmp_path)
    with pytest.raises(StorageMigrationError):
        execute_storage_migration(
            plan,
            project_root=root,
            hooks=StorageMigrationHooks(
                finalize=lambda: (_ for _ in ()).throw(RuntimeError("stop")),
                requires_finalization=True,
            ),
        )
    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    before = journal_path.read_bytes()
    assessment = recover_storage_migration(
        journal_path, dry_run=True, project_root=root
    )
    assert assessment.recommendation in {"resume", "rollback", "manual-intervention"}
    assert journal_path.read_bytes() == before


def test_staged_validation_failure_can_rollback_staging(tmp_path: Path) -> None:
    plan, root, source = _plan(tmp_path)

    def reject_staged(_: int) -> None:
        raise RuntimeError("staged data rejected")

    with pytest.raises(StorageMigrationError) as raised:
        execute_storage_migration(
            plan,
            project_root=root,
            hooks=StorageMigrationHooks(
                validate_staged=reject_staged,
                requires_staged_validation=True,
            ),
        )

    assert raised.value.code == "STORAGE_MIGRATION_HOOK_FAILED"
    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    journal = inspect_storage_migration(journal_path)
    assert isinstance(journal, Schema3MigrationJournal)
    assert journal.phase == "failed"
    stage_path = journal.items[0].stage_path
    assert stage_path is not None and stage_path.exists()
    assessment = recover_storage_migration(
        journal_path, dry_run=True, project_root=root
    )
    assert assessment.rollbackable
    assert not assessment.blockers

    rolled_back = recover_storage_migration(
        journal_path, policy="rollback", project_root=root
    )

    assert rolled_back.phase == "rolled-back"
    assert not stage_path.exists()
    assert not plan.items[0].destination.exists()
    assert (source / "records.txt").read_text(encoding="utf-8") == "records\n"


def test_partial_config_switch_rollback_restores_previous_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan, root, source = _plan(tmp_path)
    config_path = root / ".ledger" / "ledger.local.toml"
    previous_content = "schema_version = 3\n# previous override\n"
    config_path.write_text(previous_content, encoding="utf-8")
    original_atomic_write = migration.atomic_write_text

    class SimulatedProcessCrash(BaseException):
        pass

    def interrupt_after_config_write(
        path: Path, content: str, *args: object, **kwargs: object
    ) -> None:
        original_atomic_write(path, content, *args, **kwargs)
        if path == config_path:
            raise SimulatedProcessCrash

    monkeypatch.setattr(migration, "atomic_write_text", interrupt_after_config_write)
    with pytest.raises(SimulatedProcessCrash):
        execute_storage_migration(plan, project_root=root)
    monkeypatch.setattr(migration, "atomic_write_text", original_atomic_write)

    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    journal = inspect_storage_migration(journal_path)
    assert isinstance(journal, Schema3MigrationJournal)
    assert journal.phase == "config-switching"
    assert journal.config_switches[0].intent_written
    assert not journal.config_switches[0].applied
    assert config_path.read_text(encoding="utf-8") != previous_content

    rolled_back = recover_storage_migration(
        journal_path, policy="rollback", project_root=root
    )

    assert rolled_back.phase == "rolled-back"
    assert config_path.read_text(encoding="utf-8") == previous_content
    assert not plan.items[0].destination.exists()
    assert (source / "records.txt").exists()


def test_cleanup_failure_is_recorded_and_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan, root, source = _plan(tmp_path)
    item = plan.items[0]
    destination = item.destination
    destination.mkdir()
    write_storage_binding(destination, item.destination_binding)
    (destination / "old.txt").write_text("old records\n", encoding="utf-8")
    before = fingerprint_storage_directory(destination)
    item = replace(
        item,
        destination_policy="replace-owned",
        expected_before=DestinationPrecondition("owned", before),
    )
    plan = replace(plan, items=(item,))
    backup = destination.with_name(f".{destination.name}.backup-{plan.migration_id}-0")
    original_rmtree = migration.shutil.rmtree

    def fail_backup_cleanup(path: str | Path, *args: object, **kwargs: object) -> None:
        if Path(path) == backup:
            raise PermissionError("backup is temporarily unavailable")
        original_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(migration.shutil, "rmtree", fail_backup_cleanup)
    with pytest.raises(StorageMigrationError) as raised:
        execute_storage_migration(plan, project_root=root)
    monkeypatch.setattr(migration.shutil, "rmtree", original_rmtree)

    assert raised.value.code == "STORAGE_MIGRATION_RECOVERY_FAILED"
    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    journal = inspect_storage_migration(journal_path)
    assert isinstance(journal, Schema3MigrationJournal)
    assert journal.phase == "failed"
    assert backup.exists()
    assert (backup / "old.txt").read_text(encoding="utf-8") == "old records\n"

    recovered = recover_storage_migration(
        journal_path, policy="auto", project_root=root
    )

    assert recovered.phase == "complete"
    assert not backup.exists()
    assert (destination / "records.txt").read_text(encoding="utf-8") == "records\n"
    assert (source / "records.txt").read_text(encoding="utf-8") == "records\n"


def test_destination_race_is_not_overwritten(tmp_path: Path) -> None:
    plan, root, source = _plan(tmp_path)
    destination = plan.items[0].destination

    def create_foreign_destination(_: int) -> None:
        destination.mkdir()
        (destination / "operator-data.txt").write_text(
            "foreign data\n", encoding="utf-8"
        )

    with pytest.raises(StorageMigrationError) as raised:
        execute_storage_migration(
            plan,
            project_root=root,
            hooks=StorageMigrationHooks(
                validate_staged=create_foreign_destination,
                requires_staged_validation=True,
            ),
        )

    assert raised.value.code == "STORAGE_MIGRATION_DESTINATION_CHANGED"
    assert (destination / "operator-data.txt").read_text(
        encoding="utf-8"
    ) == "foreign data\n"
    assert (source / "records.txt").read_text(encoding="utf-8") == "records\n"
    journal_path = root / ".ledger" / "migrations" / f"{plan.migration_id}.toml"
    assessment = recover_storage_migration(
        journal_path, dry_run=True, project_root=root
    )
    assert assessment.requires_manual_intervention
    assert assessment.blockers


def test_schema3_journal_rejects_invalid_phase(tmp_path: Path) -> None:
    plan, root, _ = _plan(tmp_path)
    result = execute_storage_migration(plan, project_root=root)
    journal_path = result.journal_path
    journal_text = journal_path.read_text(encoding="utf-8")
    assert 'phase = "complete"' in journal_text
    journal_path.write_text(
        journal_text.replace('phase = "complete"', 'phase = "interrupted"', 1),
        encoding="utf-8",
    )

    with pytest.raises(StorageMigrationError) as raised:
        inspect_storage_migration(journal_path)

    assert raised.value.code == "STORAGE_MIGRATION_JOURNAL_INVALID"
