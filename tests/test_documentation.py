"""Keep the documentation examples and downloadable format files in sync."""
import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import xarray as xr

from xmarks import get_annotations

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def test_documented_schema_and_examples_match():
    canonical = ROOT / "src/xmarks/xmarks-v1.schema.json"
    assert (DOCS / "assets" / canonical.name).read_bytes() == canonical.read_bytes()
    for path in (ROOT / "examples").glob("*.json"):
        assert (DOCS / "assets" / path.name).read_bytes() == path.read_bytes()


def test_documentation_local_links_and_svg():
    pages = [ROOT / "README.md", *DOCS.rglob("*.md")]
    for page in pages:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            if "://" in link or link.startswith("#"):
                continue
            assert (page.parent / link.split("#", 1)[0]).exists(), (page, link)
    for path in (DOCS / "assets").glob("*.svg"):
        assert ET.parse(path).getroot().tag.endswith("}svg")
    nav = re.findall(r":\s+([^\s]+\.md)\s*$", (ROOT / "mkdocs.yml").read_text(), re.MULTILINE)
    assert set(nav) == {p.relative_to(DOCS).as_posix() for p in DOCS.rglob("*.md")}


def _python_blocks(path):
    return re.findall(r"^```python\n(.*?)^```\s*$", path.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)


@pytest.mark.parametrize("path", [ROOT / "README.md", *sorted(DOCS.rglob("*.md"))], ids=lambda p: str(p.relative_to(ROOT)))
def test_documentation_python_examples(path, tmp_path, monkeypatch):
    blocks = _python_blocks(path)
    if not blocks:
        pytest.skip("no executable Python examples")
    monkeypatch.chdir(tmp_path)
    namespace = {"__name__": "__main__"}
    for index, code in enumerate(blocks):
        if "# Requires h5netcdf and h5py" in code and not (importlib.util.find_spec("h5netcdf") and importlib.util.find_spec("h5py")):
            continue
        if "# Requires scipy" in code and not importlib.util.find_spec("scipy"):
            continue
        # Run checked-in examples in the shared namespace used by each page.
        exec(compile(code, f"{path.name}:example-{index + 1}", "exec"), namespace)  # noqa: S102


def test_persistence_hdf5_without_scipy_example(tmp_path, monkeypatch):
    pytest.importorskip("h5netcdf")
    pytest.importorskip("h5py")
    monkeypatch.chdir(tmp_path)
    path = DOCS / "tutorials" / "persistence.md"
    namespace = {"__name__": "__main__"}
    for code in _python_blocks(path):
        if "# Requires scipy" not in code:
            # Run the checked-in tutorial and retain its dataset for assertions.
            exec(compile(code, str(path), "exec"), namespace)  # noqa: S102

    for name in ("spectrum", "image"):
        expected = get_annotations(namespace["ds"][name])
        assert expected["annotations"]
        with xr.open_dataarray("results.h5", engine="h5netcdf", group=f"results/{name}") as restored:
            assert get_annotations(restored, validate_coords=True) == expected
