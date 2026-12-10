# Setup notes

Project: more-itertools  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `pyproject.toml:5`

```sh
pip install -e .
```

2. From `pyproject.toml:1` (fixed: Python module 'pytest' was missing.)

```sh
pip install pytest
python -m pytest
```

## Steps that failed

None.

## Notes

- `make check` (Makefile:10) was not run: the tests already ran with `python -m pytest`.
