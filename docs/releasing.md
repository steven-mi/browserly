# Releasing

Releases are published to PyPI as **`browserly-py`** (the import name and the command stay `browserly`; the plain name
`browserly` belongs to an unrelated project). A release is one button.

## Cutting a release

1. Open **Actions → Release → Run workflow** on the `main` branch.
2. Enter the version as `X.Y.Z` (it must be higher than the current one) and run it.
   Tick **Dry run** first if you want to see it pass without publishing anything.

That is all. The workflow:

1. checks the version is valid, the tag `vX.Y.Z` is free and PyPI does not already have it;
2. sets the version in `python/browserly/__init__.py` and `extension/manifest.json`;
3. runs the test suite and builds the wheel and sdist (`twine check`), plus a zip of the extension;
4. publishes to PyPI;
5. commits `Release vX.Y.Z` to `main`, tags it, and creates the GitHub release with generated notes, the wheel, the
   sdist and the extension zip.

Everything that can fail runs before anything is published. A version on PyPI can never be reused, so if a release
turns out to be bad, yank it on PyPI and release the next version.

You can also run the version step locally: `python scripts/bump_version.py 0.2.0` (add `--check` to only validate).
Versions are plain `X.Y.Z` because Chrome's manifest format does not allow pre-release suffixes.

## One-time setup

1. **PyPI trusted publisher.** On pypi.org, add a *pending publisher* (Account settings, Publishing) with:
   project `browserly-py`, owner `steven-mi`, repository `browserly`, workflow `release.yml`, environment `pypi`.
   No API token is needed or stored.
2. **GitHub environment.** In the repository settings create an environment named `pypi`. Add required reviewers if you
   want an approval click before each publish.
3. **If `main` is protected** (pull requests required), the workflow cannot push the version commit with the default
   token. Either let `github-actions[bot]` bypass the rule, or add a repository secret `RELEASE_TOKEN`: a fine-grained
   personal access token with *Contents: read and write* on this repository. The workflow uses it automatically.
4. Optional: rehearse on test.pypi.org by pointing a copy of the workflow's publish step at it.

## If a release fails part-way

- **Before publishing** (version, tests, build): nothing was changed. Fix the cause and run it again.
- **Publishing failed**: nothing was committed or tagged. Run it again with the same version.
- **Published, but pushing to `main` failed** (main moved during the run, or protection blocked it): the version is on
  PyPI. The error message says what to do: put the version in the two files, merge, tag `vX.Y.Z` and create the release.
  Avoid merging to `main` while a release is running; the workflow allows only one release at a time.

## What is in the wheel

- The SDK (`browserly`), the CLI (`browserly.cli`) and the native host (`browserly.host`).
- The extension at `browserly/_extension/`. `setup.py` copies `extension/` into the wheel at build time; `browserly install`
  copies it on to `~/.browserly/extension`.

## The extension itself

PyPI users load the extension unpacked. A Chrome Web Store listing would remove that step: upload the
`browserly-extension-<version>.zip` from the GitHub release. The extension ID is pinned by the `key` in `manifest.json`,
so the native host registration stays valid. (The store assigns its own key on upload; if the store ID differs from the
pinned one, users need `browserly install --extension-id <store id>`.)
