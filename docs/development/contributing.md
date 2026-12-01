# Contributing and testing

## Development environment

From the source root, create a Python 3.10+ environment, then install the test and documentation extras:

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

The canonical JSON Schema lives at `src/xarray_plot_annotations/plot-annotations-v1.schema.json`. The copies in `docs/assets/` are included so the website can serve standalone downloads. After an intentional schema or example change, synchronize them:

```sh
cp src/xarray_plot_annotations/plot-annotations-v1.schema.json docs/assets/
cp examples/plot-annotations-*.json docs/assets/
```

A test checks that these copies match the originals.

## Source layout

```text
src/xarray_plot_annotations/
    __init__.py                       public exports
    api.py                            xarray metadata and fluent builder
    _validation.py                    normalization and semantic validation
    plot-annotations-v1.schema.json   normative structural schema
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
- Treat incompatible schema changes as a new document version, with migration tests. Maintain existing v1 interpretation for valid documents.
- Keep labels plain text and avoid arbitrary expressions or serialized Python objects.

## Packaging

Install the build frontend (`python -m pip install build`), then build distributions using `python -m build`. The source distribution includes the docs, examples and tests; the wheel installs the Python library and its schema. The documentation site is built separately. Check a fresh wheel installation before releasing.

No license has been assigned to the draft package. Select a license, maintainer metadata and repository URLs before public release; do not assume that distribution of this draft establishes a public open-source license.
