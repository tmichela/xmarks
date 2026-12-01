# Contributing and testing

## Development environment

Create a Python 3.11 or later environment, then install the test and documentation extras from the source root.

```sh
python -m pip install -e '.[test,docs]'
python -m pytest
```

The test extra includes scipy, h5netcdf and h5py to exercise both NetCDF3 and HDF5-backed NetCDF. Engine-specific tests skip when their engine is missing. To develop the metadata layer without the I/O dependencies, install pytest separately.

## Documentation

The documentation is Markdown with a MkDocs configuration at `mkdocs.yml`. Preview or build the site from the source root:

```sh
mkdocs serve
mkdocs build --strict
```

Markdown pages can also be read directly in the repository. The generated `site/` directory is a build product and is not required for the Python package. Update API examples and reference tables when changing implementation. The diagrams are explanatory SVG illustrations, not screenshots from a working plotting adapter.

The canonical JSON Schema lives at `src/xmarks/xmarks-v1.schema.json`. The copies in `docs/assets/` are included so the website can serve standalone downloads. After an intentional schema or example change, synchronize them:

```sh
cp src/xmarks/xmarks-v1.schema.json docs/assets/
cp examples/xmarks-*.json docs/assets/
```

A test checks that these copies match the originals.

## Source layout

```text
src/xmarks/
    __init__.py                       public exports
    api.py                            xarray metadata and fluent builder
    _validation.py                    normalization and semantic validation
    xmarks-v1.schema.json             normative structural schema
    py.typed                          typing marker
examples/                             runnable examples and JSON fixtures
tests/                                package and documentation tests
docs/                                 documentation sources and assets
mkdocs.yml                            navigation and build configuration
```

## Implementation guidelines

- Keep `api.py` and `_validation.py` independent of rendering libraries. Do not compute data values to validate annotation coordinates.
- Preserve metadata on validation failure. Normalize supported inputs before schema validation, then check semantic constraints.
- Add positive and negative tests for new annotation behavior. Test round trips, Dataset isolation and attribute-only mutations.
- Keep labels plain text and avoid arbitrary expressions or serialized Python objects.

## Packaging

Run `uv build --no-sources` to build the source distribution and wheel in `dist/`. The source distribution includes the docs, examples and tests. The wheel installs the library and its schema.

For the first PyPI release, register a pending Trusted Publisher for `xmarks` with the GitHub repository owner and name, workflow filename `publish.yml`, and environment `pypi`. Create the matching `pypi` environment in GitHub. See the [PyPI setup guide](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).

Publish a GitHub Release for the commit containing the intended version in `pyproject.toml`. The workflow builds both distributions, checks the schema in the installed wheel, and uploads the artifacts to PyPI with `uv publish`.

No license has been assigned to the draft package. Select a license, maintainer metadata and repository URLs before public release; do not assume that distribution of this draft establishes a public open-source license.
