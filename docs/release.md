# Release process

This document describes how to build, validate, and publish a `ledgercore`
release. The release gate is the clean-wheel smoke test in
[`scripts/smoke_wheel.py`](../scripts/smoke_wheel.py) executed against a
wheel installed in a fresh virtualenv.

## Prerequisites

Install build and validation tools:

```bash
python -m pip install -e ".[dev,docs,release]"
# or, for an existing development and documentation environment:
python -m pip install -e ".[release]"
```

## Changelog

Release notes are managed in the project's Releaseledger store with the separately installed `releaseledger` CLI, not edited directly in the generated Markdown. After updating the appropriate release and entry records, run:

```bash
releaseledger changelog build --all
```

For a reviewed planned release that should appear under `## [Unreleased]`, add `--unreleased-version VERSION`.

The command writes to `docs/changelog.md`, as configured in `.ledger/releaseledger/config.toml`.

`ledgercore` uses `hatch-vcs` for versioning. Installing or building the
project generates a gitignored `ledgercore/_version.py` that exposes
`ledgercore.__version__`; do not commit that file. Direct source-tree imports
fall back to `0.0.0+unknown` when the generated module is absent.
The checked-in `ledgercore/_version.pyi` declares the generated module's typed API and is included in the wheel.
Keep it committed. Strict mypy uses it when the generated `_version.py` is absent.

## Pre-release checklist

1. Ensure all tests pass:

   ```bash
   python -m pytest -q
   ```

2. Ensure lint is clean:

   ```bash
   python -m ruff check .
   ```

3. Ensure type checking passes in a pristine source tree. The generated
   `_version.py` is removed first so the documented source-tree fallback is
   actually exercised:

   ```bash
   rm -f ledgercore/_version.py
   python -m mypy ledgercore
   ```

4. Ensure formatting and documentation are clean. The Sphinx build no longer
   requires network access; `sphinx.ext.intersphinx` is disabled because no
   cross-project Python references are used yet.

   ```bash
   python -m ruff format --check .
   python -m sphinx -W -b html docs docs/_build/html
   ```

5. Ensure all four example scripts run from the source tree:

   ```bash
   PYTHONPATH=. python examples/frontmatter.py
   PYTHONPATH=. python examples/refs.py
   PYTHONPATH=. python examples/storage.py
   PYTHONPATH=. python examples/uuid_ids.py
   ```

## Building

```bash
python -m build
```

Builds from a non-git source archive are supported when the intended version
is provided explicitly. Use a placeholder for repeatable local runs:

```bash
SETUPTOOLS_SCM_PRETEND_VERSION=X.Y.Z python -m build
```

This produces `dist/ledgercore-<version>.tar.gz` and
`dist/ledgercore-<version>-py3-none-any.whl`.

## Validating the distribution

```bash
python -m twine check dist/*
```

## Smoke testing (required release gate)

Install the built wheel into a clean virtualenv and run the release smoke
script. The script exercises a representative slice of the public API so that
packaging regressions (missing modules, lost data files, broken imports)
surface before publishing. Use a writable location for the venv; on some
platforms `/tmp` is not writable. Run the script from a working directory
that does not shadow the installed package:

```bash
smoke_dir="$(pwd)/.smoke"
rm -rf "$smoke_dir"
python -m venv "$smoke_dir"
"$smoke_dir/bin/python" -m pip install "$(echo dist/*.whl)"
"$smoke_dir/bin/python" scripts/smoke_wheel.py
```

The script must print `ledgercore <version> smoke test passed` and exit 0. The
source-tree smoke test (`tests/test_smoke_wheel_source.py`) covers the same
`main()` function and must also pass in CI.

## Artifact content verification

Verify the wheel and sdist ship the `LICENSE` file, the `py.typed` marker,
and the generated `ledgercore/_version.py`:

```bash
python - <<'PY'
import glob, tarfile, zipfile

wheel = glob.glob("dist/*.whl")[0]
sdist = glob.glob("dist/*.tar.gz")[0]

with zipfile.ZipFile(wheel) as archive:
    names = archive.namelist()
    assert any(name.endswith("LICENSE") for name in names)
    assert "ledgercore/_version.py" in names
    assert "ledgercore/py.typed" in names

with tarfile.open(sdist) as archive:
    names = archive.getnames()
    assert any(name.endswith("/LICENSE") for name in names)
    assert any(name.endswith("/ledgercore/_version.py") for name in names)
    assert any(name.endswith("/ledgercore/py.typed") for name in names)

print("artifact check passed")
PY
```

## Publishing

```bash
python -m twine upload dist/*
```

## Version policy

`ledgercore` is pre-1.0. Patch releases preserve the current minor API and may
add backward-compatible APIs and fixes. Minor releases may intentionally evolve
existing public APIs before 1.0; such changes require changelog and migration
guidance. The 0.6.0 release adds the schema-3 storage migration safeguards and
validation improvements documented in the changelog.
