# Setup notes

Project: rich  
Sandbox image: `python:3.15-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `CONTRIBUTING.md:26` (fixed: The tool 'uv' was not installed.)

```sh
pip install uv
uv sync
```

2. From `CONTRIBUTING.md:85`

```sh
uv run mypy -p rich --no-incremental
```

3. From `CONTRIBUTING.md:64`

```sh
uv run pytest --cov-report term-missing --cov=rich tests/ -vv
```

## Steps that failed

None.

## Notes

- `make test` (CONTRIBUTING.md:58) was not run: the tests already ran with `uv run pytest --cov-report term-missing --cov=rich tests/ -vv`.
