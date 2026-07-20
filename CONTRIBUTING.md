# Contributing

## Dev setup

```bash
uv sync --extra dev
# or
pip install -e ".[dev]"
```

## Commands

```bash
pytest -q            # run tests
ruff check .         # lint
mypy citechunk       # type check (strict)
```

## Zero runtime dependencies

Code under `citechunk/` may import only the Python standard library. Optional
integrations (LangChain, LlamaIndex, ...) live behind extras in
`pyproject.toml` and must use lazy imports so the core package never requires
them.

## Tests

Every change is expected to come with tests. Tests are plain pytest functions
in `tests/` — keep them simple, no heavy fixtures.

## Releases

1. Bump `version` in `pyproject.toml` and add a `CHANGELOG.md` entry.
2. Tag `vX.Y.Z` and push the tag.
3. The release workflow builds the package and publishes to PyPI via trusted
   publishing.
