# Contributing to shop

Thanks for helping!

## Pull requests

- Every pull request must include tests for the code it changes.
- Please add a changelog entry in `CHANGELOG.md` under "Unreleased".
- Commit messages must follow [Conventional Commits](https://www.conventionalcommits.org/), for example `fix: handle empty carts`.
- Sign off every commit (`git commit -s`) to agree to the Developer Certificate of Origin.
- Code must be formatted with Ruff before you open a pull request.
- Be kind in reviews.

## AI tools

If you used AI tools such as ChatGPT or Copilot, you must say so in the PR description and check every line yourself.

## Development

```sh
pip install -e ".[dev]"
python -m pytest
```
