from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from jsonschema import Draft202012Validator

from xarray_plot_annotations import (
    ATTR_NAME, AnnotationError, annotate, clear_annotations, get_annotations,
    schema, set_annotations, validate_annotations,
)


@pytest.fixture
def image():
    return xr.DataArray(np.zeros((8, 8)), dims=("y", "x"), name="image", attrs={"units": "counts"})


def test_all_primitives(image):
    a = annotate(image)
    assert a.rule("x", 2, id="r", label="Peak", stroke_color="#FF0000") is a
    (a.band("y", (1, 2), fill_opacity=0.2)
     .point(("x", "y"), (2, 3), marker="cross")
     .segment(("x", "y"), (1, 1), (2, 3))
     .arrow(("x", "y"), (2, 3), (3, 5), head_size=12)
     .rectangle(("x", "y"), ((1, 2), (3, 4)))
     .ellipse(("x", "y"), (3, 4), (2, 1), angle_deg=20)
     .circle(("x", "y"), (3, 4), 2)
     .polygon(("x", "y"), [(1, 1), (3, 1), (2, 3)])
     .polyline(("x", "y"), [(1, 1), (2, 2), (3, 1)])
     .text(("x", "y"), (2, 3), "Feature", label_style={"offset": (3, 4)}))
    assert [a["type"] for a in a.document["annotations"]] == ["rule", "band", "point", "segment", "arrow", "rectangle", "ellipse", "ellipse", "polygon", "polyline", "text"]
    assert a.document["annotations"][7]["radii"] == [2, 2]
    assert image.attrs["units"] == "counts"
    assert isinstance(image.attrs[ATTR_NAME], str)
    assert json.loads(image.attrs[ATTR_NAME]) == a.document
    Draft202012Validator(schema()).validate(a.document)


def test_data_and_coords_unchanged(image):
    before = image.copy(deep=True)
    annotate(image).rule("x", 1000)
    after = image.copy(deep=False)
    clear_annotations(after)
    xr.testing.assert_identical(before, after)
    assert ATTR_NAME in image.attrs


def test_dataset_selection(image):
    ds = xr.Dataset({"image": image, "other": image.copy()})
    annotate(ds, variable="image").rule("$value", 1)
    assert get_annotations(ds, variable="image")["annotations"][0]["coord"] == "$value"
    assert ATTR_NAME not in ds.attrs and ATTR_NAME not in ds.other.attrs
    with pytest.raises(AnnotationError, match="requires variable"):
        annotate(ds)
    with pytest.raises(AnnotationError, match="requires variable"):
        annotate(ds, variable="missing")
    with pytest.raises(AnnotationError, match="only valid"):
        annotate(image, variable="image")


def test_aux_coordinate_and_value():
    da = xr.DataArray([1., 2.], dims="i", coords={"energy": ("i", [1.5, 2.5])})
    annotate(da).point(("energy", "$value"), (1.5, 1.))
    validate_annotations(get_annotations(da), da)


def test_remove_and_clear(image):
    a = annotate(image).rule("x", 1, id="a").rule("y", 2)
    document = a.document
    document["annotations"].clear()
    assert len(a.document["annotations"]) == 2
    a.remove("a")
    assert len(a.document["annotations"]) == 1
    with pytest.raises(KeyError):
        a.remove("a")
    a.clear()
    assert a.document == {"version": 1, "annotations": []}
    assert ATTR_NAME not in image.attrs


def test_invalid_update_is_atomic(image):
    a = annotate(image).rule("x", 1, id="first")
    original = image.attrs[ATTR_NAME]
    with pytest.raises(AnnotationError, match="duplicate annotation id"):
        a.rule("x", 2, id="first")
    with pytest.raises(AnnotationError, match="unknown coordinate"):
        a.extend([{"type": "rule", "coord": "x", "value": 3}, {"type": "rule", "coord": "z", "value": 4}])
    assert image.attrs[ATTR_NAME] == original


@pytest.mark.parametrize("annotation", [
    {"type": "rule", "coord": "x", "value": np.nan},
    {"type": "rule", "coord": "x", "value": np.inf},
    {"type": "rule", "coord": "x", "value": True},
    {"type": "rule", "coord": "x", "value": 1, "style": {"stroke_color": "red"}},
    {"type": "rule", "coord": "x", "value": 1, "style": {"fill_color": "#FF0000"}},
    {"type": "rule", "coord": "x", "value": 1, "style": {"stroke_width": -1}},
    {"type": "rule", "coord": "x", "value": 1, "label_style": {"font_size": 12}},
    {"type": "rule", "coord": "x", "value": 1, "label": ""},
    {"type": "rule", "coord": "z", "value": 1},
    {"type": "rule", "coord": "x", "value": "2026-01-01T00:00:00Z"},
    {"type": "band", "coord": "x", "range": [2, 1]},
    {"type": "band", "coord": "x", "range": [2, 2]},
    {"type": "point", "coords": ["x", "x"], "at": [1, 2]},
    {"type": "point", "coords": ["x", "y"], "at": [1, 2, 3]},
    {"type": "rectangle", "coords": ["x", "y"], "bounds": [[2, 1], [1, 2]]},
    {"type": "ellipse", "coords": ["x", "y"], "center": [1, 2], "radii": [0, 3]},
    {"type": "arrow", "coords": ["x", "y"], "start": [1, 2], "end": [1, 2]},
    {"type": "polygon", "coords": ["x", "y"], "vertices": [[1, 1], [2, 2], [3, 3]]},
    {"type": "polygon", "coords": ["x", "y"], "vertices": [[1, 1], [3, 3], [1, 3], [3, 1]]},
    {"type": "polygon", "coords": ["x", "y"], "vertices": [[1, 1], [3, 1], [2, 1], [2, 3]]},
    {"type": "polyline", "coords": ["x", "y"], "vertices": [[1, 2], [1, 2]]},
    {"type": "text", "coords": ["x", "y"], "at": [1, 2]},
])
def test_invalid_annotations(image, annotation):
    with pytest.raises(AnnotationError):
        annotate(image).add(annotation)
    assert ATTR_NAME not in image.attrs


def test_closed_polygon(image):
    annotate(image).polygon(("x", "y"), [(1, 1), (3, 1), (2, 3), (1, 1)])


def test_numpy_inputs(image):
    annotate(image).point(np.array(["x", "y"]), np.array([np.float32(1.5), 2]), size=np.int64(12))
    assert get_annotations(image)["annotations"][0]["at"] == [1.5, 2.0]


def test_datetimes():
    da = xr.DataArray([1, 2], dims="time", coords={"time": np.array(["2026-01-01", "2026-01-02"], dtype="datetime64[ns]")})
    a = annotate(da)
    a.rule("time", np.datetime64("2026-01-01"))
    a.rule("time", datetime(2026, 1, 1))
    a.band("time", np.array(["2026-01-01T00:00:00.000000001", "2026-01-01T00:00:00.000000002"], dtype="datetime64[ns]"))
    a.point(("time", "$value"), (datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=2))), 1))
    assert a.document["annotations"][0]["value"] == "2026-01-01T00:00:00Z"
    assert a.document["annotations"][1]["value"] == "2026-01-01T00:00:00Z"
    assert a.document["annotations"][2]["range"][0].endswith(".000000001Z")
    with pytest.raises(AnnotationError, match="strictly increasing"):
        a.band("time", ["2026-01-01T01:00:00+01:00", "2026-01-01T00:00:00Z"])
    with pytest.raises(AnnotationError, match="ellipses require"):
        a.ellipse(("time", "$value"), (1, 2), (3, 4))
    with pytest.raises(AnnotationError, match="requires RFC 3339"):
        a.rule("time", 1)
    for value in [np.datetime64("NaT"), "2026-02-30T00:00:00Z", "2026-01-01T00:00:00", "2026-01-01T00:00:00+25:00"]:
        with pytest.raises(AnnotationError):
            a.rule("time", value)


def test_duration():
    da = xr.DataArray([1, 2], dims="delay", coords={"delay": np.array([-1, 2], dtype="timedelta64[ns]")})
    a = annotate(da).band("delay", [np.timedelta64(-5, "ns"), timedelta(microseconds=1)])
    assert a.document["annotations"][0]["range"] == [-5e-9, 1e-6]
    with pytest.raises(AnnotationError, match="calendar"):
        a.rule("delay", np.timedelta64(1, "M"))
    with pytest.raises(AnnotationError, match="ellipses require"):
        a.ellipse(("delay", "$value"), (0, 0), (1, 1))


def test_categorical():
    da = xr.DataArray([1, 2], dims="channel", coords={"channel": ["a", "b"]})
    with pytest.raises(AnnotationError, match="unsupported dtype"):
        annotate(da).rule("channel", 1)


def test_stale_coordinate_read():
    da = xr.DataArray([1, 2], dims="x", coords={"energy": ("x", [1, 2])})
    annotate(da).rule("energy", 1)
    da = da.drop_vars("energy")
    assert len(get_annotations(da)["annotations"]) == 1
    with pytest.raises(AnnotationError, match="unknown coordinate"):
        get_annotations(da, validate_coords=True)


@pytest.mark.parametrize("raw", ["not JSON", "{}", "null", 1, '{"version": 2, "annotations": []}', '{"version": 1, "version": 1, "annotations": []}', '{"version": 1, "annotations": [{"type":"rule","coord":"x","value":NaN}]}'])
def test_corrupt_metadata(image, raw):
    image.attrs[ATTR_NAME] = raw
    with pytest.raises(AnnotationError):
        get_annotations(image)
    with pytest.raises(AnnotationError):
        annotate(image).rule("x", 1)
    assert image.attrs[ATTR_NAME] == raw
    clear_annotations(image)
    assert get_annotations(image)["annotations"] == []


@pytest.mark.parametrize("name", ["spectrum", "image"])
def test_original_examples(name, image):
    document = json.loads((Path(__file__).parents[1] / "examples" / f"plot-annotations-{name}.json").read_text())
    da = image if name == "image" else xr.DataArray([1, 2], dims="energy", coords={"energy": [9.5, 12.]})
    set_annotations(da, document)
    assert get_annotations(da) == document


@pytest.mark.parametrize("engine,module", [("scipy", "scipy"), ("h5netcdf", "h5netcdf")])
def test_netcdf_roundtrip(image, tmp_path, engine, module):
    pytest.importorskip(module)
    annotate(image).rule("x", 1, label="Peak \u03b1 \u00b5m")
    p = tmp_path / "sample.nc"
    options = {"engine": engine}
    if engine == "h5netcdf":
        options["group"] = "results/image"
    image.to_netcdf(p, **options)
    with xr.open_dataarray(p, **options) as loaded:
        assert get_annotations(loaded, validate_coords=True) == get_annotations(image)
        xr.testing.assert_identical(loaded, image)


def test_schema_is_detached():
    doc = schema()
    Draft202012Validator.check_schema(doc)
    doc.clear()
    assert schema()["title"]


def test_style_merge(image):
    a = annotate(image).rule("x", 1, style={"stroke_color": "#FFFFFF"}, stroke_dash="dashed")
    assert a.document["annotations"][0]["style"] == {"stroke_color": "#FFFFFF", "stroke_dash": "dashed"}
    with pytest.raises(AnnotationError, match="duplicate style"):
        a.rule("x", 1, style={"stroke_width": 2}, stroke_width=3)
