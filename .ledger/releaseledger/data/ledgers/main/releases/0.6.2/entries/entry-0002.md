---
schema_version: 2
object_type: release_entry
versioning:
  schema_version: 1
  revision: 1
entry_id: entry-0002
release_version: 0.6.2
kind: fixed
summary:
  Fixed MigrationLock runtime permissions and failed-acquisition descriptor
  cleanup
status: accepted
audience: null
scopes: []
source_refs:
  - git:83c93bb3c07c392e20a90369d9dd332f3708198b
paths:
  - ledgercore/migration.py
  - tests/test_migration.py
  - .gitignore
issues: []
prs: []
sources: []
contributors: []
breaking: false
internal: false
order: 2
---

MigrationLock now creates its runtime lock with private POSIX permissions, replaces stale diagnostics only after lock acquisition, and closes the opened descriptor when acquisition fails.
