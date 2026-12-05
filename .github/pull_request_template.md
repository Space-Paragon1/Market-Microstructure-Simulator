## What this changes and why

<!-- One change per pull request. Link the issue it addresses, if there is one. -->

## Checklist

- [ ] Tests cover the change, and `pytest --cov` passes.
- [ ] `ruff check .`, `ruff format --check .` and `mypy` pass.
- [ ] Docs and docstrings are updated; `mkdocs build --strict` passes.
- [ ] `CHANGELOG.md` has a line under "Unreleased", if users can see the change.
- [ ] If the public API changed: the snapshot in `tests/test_public_api.py` and a page in `docs/reference/` are updated, and any rename keeps the old name with a deprecation warning.
- [ ] If simulated output changed: the golden digests in `tests/test_sim_determinism.py` are updated, the changelog says so, and the numbers in the README and docs are regenerated.
