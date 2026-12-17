#!/usr/bin/env python3
"""Release smoke test for a built ledgercore wheel.

Run after ``python -m build`` from the repository root, in a Python
environment where the built wheel has been installed (for example a clean
virtualenv):

    python -m venv .smoke
    .smoke/bin/python -m pip install dist/*.whl
    .smoke/bin/python scripts/smoke_wheel.py

The script exercises a representative slice of the public API so that
packaging regressions (missing modules, lost data files, broken imports)
surface before publishing. It is intentionally dependency-free beyond
ledgercore itself.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from ledgercore import (
    LedgerUuidResourceRef,
    Uuid7IdFormat,
    __version__,
    load_ledger_project,
    resolve_ledger_layout,
    uuid7,
)
from ledgercore.errors import IdFormatError
from ledgercore.frontmatter import render_front_matter_text, split_front_matter_text
from ledgercore.ids import LedgerIdFormat
from ledgercore.jsonl import load_jsonl_object_map, write_jsonl_objects
from ledgercore.layout import PlatformRoots
from ledgercore.refs import parse_resource_ref, parse_uuid_resource_ref
from ledgercore.time import utc_now_iso


def main() -> int:
    # Version is exposed at runtime via the build-generated _version.py.
    assert isinstance(__version__, str) and __version__, __version__

    fmt = LedgerIdFormat(prefix="task")
    assert fmt.format(1) == "task-0001"
    assert fmt.parse("task-0001") == 1
    assert fmt.is_valid("task-0001")
    assert not fmt.is_valid("task-0000")

    value = uuid7()
    assert value.version == 7
    ids = Uuid7IdFormat(prefix="task")
    task_id = ids.format(value)
    assert ids.parse(task_id) == value
    uuid_ref = LedgerUuidResourceRef(ledger="tl", kind="task", resource_uuid=value)
    assert uuid_ref.global_ref == f"tl:{task_id}"
    assert parse_uuid_resource_ref(uuid_ref.file_ref).global_ref == uuid_ref.global_ref

    ref = parse_resource_ref("tl:task-0001")
    assert ref.global_ref == "tl:task-0001"
    try:
        parse_resource_ref("tl:task-0000")
    except IdFormatError:
        pass
    else:  # pragma: no cover - defensive
        raise AssertionError("tl:task-0000 should be rejected")

    # Minimal front matter must round-trip YAML-significant scalars safely.
    hazards = ["- item", "*alias", "~", "no", "2026-06-13"]
    text = render_front_matter_text(
        {"id": "task-0001", "flags": hazards},
        "# Body\n",
        scalar_style="minimal",
    )
    meta, body = split_front_matter_text(text, preserve_yaml_timestamps_as_strings=True)
    assert meta["id"] == "task-0001"
    assert meta["flags"] == hazards
    assert body == "# Body\n"

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "rows.jsonl"
        write_jsonl_objects(path, [{"id": "a", "v": 1}, {"id": "b", "v": 2}])
        result = load_jsonl_object_map(path, key="id")
        assert not result.issues
        assert set(result.rows_by_key) == {"a", "b"}

        project_root = Path(d) / "project"
        manifest_dir = project_root / ".ledger"
        manifest_dir.mkdir(parents=True)
        (manifest_dir / "ledger.toml").write_text(
            """schema_version = 3

[project]
uuid = "081c7c05-2d10-42b7-9b37-3d814c2f400a"
name = "ledgercore-smoke"

[ledgers.taskledger.mounts.data]
storage = "project"

[ledgers.taskledger.mounts.indexes]
storage = "cache"
""",
            encoding="utf-8",
        )
        project = load_ledger_project(project_root)
        layout = resolve_ledger_layout(
            project.locator,
            project.manifest,
            "taskledger",
            local_overrides=project.local_overrides,
            platform_roots=PlatformRoots(
                user_data=Path(d) / "platform-data",
                user_cache=Path(d) / "platform-cache",
            ),
        )
        assert (
            layout.tool_config_path
            == (project_root / ".ledger" / "taskledger" / "config.toml").resolve()
        )
        assert (
            layout.mounts["data"].path
            == (project_root / ".ledger" / "taskledger" / "data").resolve()
        )
        assert layout.mounts["indexes"].path.is_relative_to(
            (Path(d) / "platform-cache").resolve()
        )

    assert utc_now_iso().endswith("Z")

    print(f"ledgercore {__version__} smoke test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
