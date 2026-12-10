# Setup notes

Project: attrs  
Sandbox image: `python:3.12-slim`  
Written by contribution-buddy on 2026-12-08.

Every step under "Steps that worked" was re-run in a fresh sandbox and passed.

## Steps that worked

1. From `.github/CONTRIBUTING.md:85` (fixed: The project reads its version from Git, and Git was not installed.)

```sh
pip install uv
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git
uv sync --python=$(cat .python-version-default)
```

2. From `.github/CONTRIBUTING.md:94` (fixed: The '--group' option does not exist; use the extras syntax '[dev]' to install development dependencies.)

```sh
pip install -e .[dev]
```

3. From `pyproject.toml:172` (After the fix (Python module 'hypothesis' was missing), the tests ran: 1417 passed, 3 failed. These failures happen before any change of yours.)

```sh
pip install pytest
pip install hypothesis
python -m pytest
```

   Tests that already fail (not caused by you):

   - `tests/test_packaging.py::test_import_star[attrs-root]`
   - `tests/test_packaging.py::TestLegacyMetadataHack::test_version_info[attr]`
   - `tests/test_packaging.py::TestLegacyMetadataHack::test_version_info[attrs]`

## Steps that failed

None.
