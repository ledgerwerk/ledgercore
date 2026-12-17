# ledgercore documentation

Welcome to the `ledgercore` documentation.

`ledgercore` is a small, typed Python library for projects that store structured
records as files. It provides reusable primitives for atomic writes, YAML front
matter, deterministic JSON/YAML storage, safe relative paths, config discovery,
numeric IDs, and cross-ledger references.

## Installation

```bash
pip install ledgercore
```

Requirements: Python 3.11+. Runtime dependencies: PyYAML, platformdirs, tomlkit, and uuid6.

## Quick start

See the [project README](https://github.com/ledgerwerk/ledgercore#readme) for a
hands-on introduction.

## Documentation index

```{toctree}
:caption: Contents
:maxdepth: 2

api
references
storage
release
changelog
```
