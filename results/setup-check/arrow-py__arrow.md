# Setup notes

Project: arrow  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `pyproject.toml:46`

```sh
pip install -e ".[test]"
```

2. From `Makefile:49` (fixed: The Makefile expects a virtual environment at venv/, which is missing; creating it and installing flit resolves the '. venv/bin/activate' error.)

```sh
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq make
python3 -m venv venv && venv/bin/pip install -U flit
make build-dist
```

3. From `Makefile:26` (fixed: pre-commit requires git to be installed and the project to be a Git repository)

```sh
apt-get update && apt-get install -y git && git init .
make lint
```

4. From `pyproject.toml:1`

```sh
python -m pytest
```

## Steps that failed

None.

## Notes

- `make test` (Makefile:21) was not run: the tests already ran with `python -m pytest`.
