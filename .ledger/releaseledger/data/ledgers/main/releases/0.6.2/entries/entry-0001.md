---
schema_version: 2
object_type: release_entry
versioning:
  schema_version: 1
  revision: 4
entry_id: entry-0001
release_version: 0.6.2
kind: added
summary:
  Added RFC 9562 UUIDv7 generation, prefixed IDs, and cross-ledger resource
  references for independently allocated records
status: accepted
audience: null
scopes: []
source_refs:
  - tl:task-0020
  - git:99cb9445acd6c0f8b9c1f230b88eeda87504c6c9
  - git:339d96e3e239caedc198f02fb01c7f2e1dc107ad
paths:
  - ledgercore/uuids.py
  - ledgercore/ids.py
  - ledgercore/refs.py
  - ledgercore/__init__.py
  - ledgercore/migration.py
  - pyproject.toml
  - tests/test_uuids.py
  - tests/test_ids.py
  - tests/test_refs.py
  - tests/test_init_facade.py
  - tests/test_migration.py
  - examples/uuid_ids.py
  - scripts/smoke_wheel.py
  - README.md
  - docs/api.md
  - docs/references.md
  - ARCHITECTURE.md
issues: []
prs: []
sources: []
contributors: []
breaking: false
internal: false
order: 1
---

The additive UUIDv7 API is thread-safe within a process, preserves numeric ID and reference compatibility, exposes timestamp extraction, supports canonical local, global, and file-safe forms for downstream tools such as Taskledger, and uses UUIDv7 for new compact storage migration IDs while retaining historical journals
