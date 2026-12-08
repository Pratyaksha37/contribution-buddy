# Sample projects

Five small projects with known setup errors, used to test the Setup Helper (FR-09).

| Project | Known error | Expected result |
| --- | --- | --- |
| py-missing-make | `make` is not installed in the image | fixed: install make |
| py-missing-pytest | pytest is not declared | fixed: pip install pytest |
| py-undeclared-yaml | tests import yaml, which is not declared | fixed: pip install pyyaml |
| node-lock-mismatch | package-lock.json does not match package.json | fixed: npm install instead of npm ci |
| py-needs-database | tests need a PostgreSQL server | failed, with the reason recorded |
