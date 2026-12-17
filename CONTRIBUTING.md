# Contributing to ledgercore

Thank you for your interest in contributing to `ledgercore`.

## Setup

Python 3.11 or newer is required.

Clone the repository and install with dev dependencies:

```bash
git clone https://github.com/ledgerwerk/ledgercore.git
cd ledgercore
python -m pip install -e ".[dev]"
```

## Running tests

```bash
python -m pytest -q
```

All tests must pass before submitting a change.

## Linting

```bash
python -m ruff check .
```

Ruff is configured in `pyproject.toml`. Fix any reported issues before submitting.

## Type checking

```bash
python -m mypy ledgercore
```

The project uses strict mypy. There should be no errors.

## Making changes

- Runtime dependencies are PyYAML, platformdirs, tomlkit, and uuid6.
- Keep this package library-only; the separate Releaseledger CLI handles release management.
- Do not couple to `taskledger`, `archledger`, or any product-specific package.
- Declare runtime dependency changes in `pyproject.toml` and update README's requirements list.
- Add tests for new functionality.
- Record user-facing changes in Releaseledger and rebuild generated `docs/changelog.md` with `releaseledger changelog build --all`. Add `--unreleased-version VERSION` when a reviewed planned release should appear under `Unreleased`. Do not edit the generated file directly.
- Run all checks before opening a pull request.

## Building

Install the build tools from the release extra:

```bash
python -m pip install -e ".[release]"
```

```bash
python -m build
python -m twine check dist/*
```

## Pull request checklist

- [ ] Tests pass (`python -m pytest -q`).
- [ ] Lint passes (`python -m ruff check .`).
- [ ] Type checking passes (`python -m mypy ledgercore`).
- [ ] Build succeeds (`python -m build`).
- [ ] Twine check passes (`python -m twine check dist/*`).
- [ ] Releaseledger entries updated and `docs/changelog.md` rebuilt if applicable.

## License

By contributing, you agree that your contributions will be licensed under the
Apache-2.0 license.
