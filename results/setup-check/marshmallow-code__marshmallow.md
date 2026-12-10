# Setup notes

Project: marshmallow  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `pyproject.toml:1`

```sh
pip install -e .
```

2. From `pyproject.toml:33` (fixed: The '--group' flag is not a valid pip option; installing the project's optional 'dev' extras (e.g., via -e .[dev]) correctly pulls development dependencies.)

```sh
pip install --upgrade pip setuptools wheel
pip install -e .[dev]
```

3. From `pyproject.toml:150` (fixed: Python module 'simplejson' was missing.)

```sh
pip install pytest
pip install simplejson
python -m pytest
```

## Steps that failed

None.
