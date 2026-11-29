# Releasing

Releases are published to PyPI as **`browserly-py`** (the import name and the command stay `browserly`; the plain name
`browserly` belongs to an unrelated project). Pushing a version tag does everything: build, check, publish to PyPI,
and create a GitHub release with the wheel, the sdist and a zip of the extension.

## One-time setup

1. **PyPI trusted publisher.** On pypi.org, add a *pending publisher* (Account settings, Publishing) with:
   project `browserly-py`, owner `steven-mi`, repository `browserly`, workflow `release.yml`, environment `pypi`.
   No API token is needed or stored.
2. **GitHub environment.** In the repository settings create an environment named `pypi`. Add required reviewers if you
   want a manual approval before each publish.
3. Optional: do the same on test.pypi.org first and point a copy of the workflow at it to rehearse.

## Cutting a release

1. Pick the version and change it in **both** places (a test and the release workflow fail if they differ):
   - `python/browserly/__init__.py`: `__version__`
   - `extension/manifest.json`: `version`
2. Run the tests: `pip install -e '.[dev]' && pytest`.
3. Check the build locally if you like:

   ```bash
   python -m build && twine check dist/*
   ```

4. Merge to `main`, then tag and push:

   ```bash
   git tag v0.1.0 && git push origin v0.1.0
   ```

5. Watch the *Release* workflow. When it finishes, `pip install browserly-py==0.1.0` works.

A version on PyPI can never be reused. If something is wrong, yank it on PyPI and release the next version.

## What is in the wheel

- The SDK (`browserly`), the CLI (`browserly.cli`) and the native host (`browserly.host`).
- The extension at `browserly/_extension/`. `setup.py` copies `extension/` into the wheel at build time; `browserly install`
  copies it on to `~/.browserly/extension`.

## The extension itself

PyPI users load the extension unpacked. A Chrome Web Store listing would remove that step: upload the
`browserly-extension-<version>.zip` from the GitHub release. The extension ID is pinned by the `key` in `manifest.json`,
so the native host registration stays valid. (The store assigns its own key on upload; if the store ID differs from the
pinned one, users need `browserly install --extension-id <store id>`.)
