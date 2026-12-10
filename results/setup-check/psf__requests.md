# Setup notes

Project: requests  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `pyproject.toml:5`

```sh
pip install -e .
```

2. From `requirements-dev.txt:1`

```sh
pip install -r requirements-dev.txt
```

3. From `.github/workflows/lint.yml:24` (fixed: pre-commit needs Git to operate, and Git is not installed in the container.)

```sh
pip install pre-commit
apt-get update && apt-get install -y git
pre-commit run --show-diff-on-failure --color=always --all-files
```

4. From `pyproject.toml:111` (The tests ran: 615 passed, 4 failed. These failures happen before any change of yours.)

```sh
python -m pytest
```

   Tests that already fail (not caused by you):

   - `tests/test_requests.py::TestTimeout::test_connect_timeout[timeout0]`
   - `tests/test_requests.py::TestTimeout::test_connect_timeout[timeout1]`
   - `tests/test_requests.py::TestTimeout::test_total_timeout_connect[timeout0]`
   - `tests/test_requests.py::TestTimeout::test_total_timeout_connect[timeout1]`

## Steps that failed

None.

## Notes

- `make test` (Makefile:4) was not run: the tests already ran with `python -m pytest`.
