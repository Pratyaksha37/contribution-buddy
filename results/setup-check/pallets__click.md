# Setup notes

Project: click  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `pyproject.toml:1`

```sh
pip install -e .
```

2. From `pyproject.toml:25` (fixed: The '--group' flag is not a valid pip option; installing the project's optional 'dev' extras (e.g., via -e .[dev]) correctly pulls development dependencies.)

```sh
pip install --upgrade pip setuptools wheel
pip install -e .[dev]
```

3. From `.github/workflows/pre-commit.yaml:27` (fixed: pre-commit needs Git, which isn’t installed, causing the FatalError.)

```sh
pip install uv
apt-get update && apt-get install -y git
uv run --locked --no-default-groups --group pre-commit pre-commit run --show-diff-on-failure --color=always --all-files
```

4. From `pyproject.toml:83` (fixed: Python module 'pytest' was missing.)

```sh
pip install pytest
python -m pytest
```

## Steps that failed

None.
