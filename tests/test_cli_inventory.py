from __future__ import annotations

import json

import pytest

from ledgercore.cli.inventory import CommandInventory, CommandMetadata


def test_resolves_canonical_paths_and_aliases() -> None:
    inspect = CommandMetadata(
        "task inspect",
        "Inspect a task",
        aliases=("task show",),
    )
    inventory = CommandInventory((inspect,))

    assert inventory.entries == (inspect,)
    assert inventory.resolve("task inspect") is inspect
    assert inventory.resolve("task show") is inspect
    assert inventory.resolve("missing") is None


def test_rejects_duplicate_canonical_paths() -> None:
    with pytest.raises(ValueError, match="Duplicate canonical path: task inspect"):
        CommandInventory(
            (
                CommandMetadata("task inspect", "Inspect"),
                CommandMetadata("task inspect", "Inspect again"),
            )
        )


@pytest.mark.parametrize(
    "entries",
    [
        (
            CommandMetadata("task inspect", "Inspect"),
            CommandMetadata("task show", "Show", aliases=("task inspect",)),
        ),
        (
            CommandMetadata("task inspect", "Inspect", aliases=("task show",)),
            CommandMetadata("task show", "Show"),
        ),
    ],
)
def test_rejects_aliases_that_shadow_canonical_paths(
    entries: tuple[CommandMetadata, ...],
) -> None:
    with pytest.raises(ValueError, match="Alias shadows canonical path"):
        CommandInventory(entries)


def test_rejects_duplicate_aliases() -> None:
    with pytest.raises(ValueError, match="Duplicate alias: show"):
        CommandInventory(
            (
                CommandMetadata("task inspect", "Inspect", aliases=("show",)),
                CommandMetadata("task list", "List", aliases=("show",)),
            )
        )


def test_human_table_omits_deprecated_commands() -> None:
    inventory = CommandInventory(
        (
            CommandMetadata("task inspect", "Inspect a task"),
            CommandMetadata("task old", "Old command", deprecated=True),
        )
    )

    assert inventory.human_table() == f"  {'task inspect':40s} Inspect a task"


def test_json_inventory_includes_every_command_and_metadata() -> None:
    entries = (
        CommandMetadata(
            "task inspect",
            "Inspect a task",
            audience="agent",
            effect="ledger-write",
            aliases=("task show",),
        ),
        CommandMetadata(
            "task old",
            "Old command",
            deprecated=True,
            replacement="task inspect",
        ),
    )
    inventory = CommandInventory(entries)

    assert json.loads(inventory.to_json()) == {
        "commands": [entry.as_mapping() for entry in entries]
    }
