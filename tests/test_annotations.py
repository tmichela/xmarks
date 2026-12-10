import json
from collections import UserList
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from jsonschema import Draft202012Validator

from xmarks import (
    ATTR_NAME,
    AnnotationError,
    annotate,
    clear_annotations,
    get_annotations,
    schema,
    set_annotations,
    validate_annotations,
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
    {"type": "rule", "coord": "x", "value": 1, "label_style": {"side": "negative"}},
    {"type": "rule", "coord": "x", "value": 1, "label": ""},
    {"type": "rule", "coord": "z", "value": 1},
    {"type": "rule", "coord": "x", "value": "2026-01-01T00:00:00Z"},
    {"type": "band", "coord": "x", "range": [2, 1]},
    {"type": "band", "coord": "x", "range": [2, 2]},
    {"type": "point", "coords": ["x", "x"], "at": [1, 2]},
    {"type": "point", "coords": ["x", "y"], "at": [1, 2, 3]},
    {"type": "point", "coords": ["x", "y"], "at": [1, 2], "label_style": {"position": "top"}},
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


@pytest.fixture
def temporal_plane():
    return xr.DataArray([[1.0]], dims=("time", "delay"), coords={
        "time": np.array(["2026-01-01"], dtype="datetime64[ns]"),
        "delay": np.array([0], dtype="timedelta64[ns]"),
    })


@pytest.mark.parametrize(("value", "seconds"), [
    (np.timedelta64(1, "as"), 1e-18),
    (np.timedelta64(2**62, "m"), 60 * 2**62),
    (np.timedelta64(-4, "3D"), -12 * 86400),
    (np.timedelta64(2**62, "W"), 2**62 * 7 * 86400),
    (np.timedelta64(3, "5ps"), 15e-12),
    (np.timedelta64(-3, "fs"), -3e-15),
    (np.timedelta64(7, "as"), 7e-18),
])
def test_numpy_duration_seconds(temporal_plane, value, seconds):
    annotate(temporal_plane).rule("delay", value)
    stored = get_annotations(temporal_plane, validate_coords=True)["annotations"][0]
    assert stored["value"] == pytest.approx(seconds, rel=1e-15, abs=0)


def test_pandas_duration_index_scalars():
    da = xr.DataArray([0, 0], dims="lag", coords={"lag": np.array([1, 2], dtype="m8[ns]")})
    first, second = da.indexes["lag"]
    annotate(da).rule("lag", first).band("lag", [first, second])
    rule, band = get_annotations(da, validate_coords=True)["annotations"]
    assert rule["value"] == 1e-9
    assert band["range"] == [1e-9, 2e-9]


@pytest.mark.parametrize(("value", "utc"), [
    (datetime(2026, 1, 1, tzinfo=timezone(timedelta(seconds=30))),
     "2025-12-31T23:59:30Z"),
    (pd.Timestamp("2026-01-01T00:00:00.123456789+05:30"),
     "2025-12-31T18:30:00.123456789Z"),
    (pd.Timestamp("2025-12-31T23:59:30.123456789Z").tz_convert(timezone(timedelta(seconds=30))),
     "2025-12-31T23:59:30.123456789Z"),
    (np.datetime64(3, "5ns"), "1970-01-01T00:00:00.000000015Z"),
])
def test_timestamp_instant_and_precision(temporal_plane, value, utc):
    annotate(temporal_plane).rule("time", value)
    stored = get_annotations(temporal_plane, validate_coords=True)["annotations"][0]
    assert pd.Timestamp(stored["value"]) == pd.Timestamp(utc)


@pytest.mark.parametrize(("value", "utc"), [
    (np.datetime64(2**62, "4ns"), "2554-07-21T23:34:33.709551616Z"),
    (np.datetime64(-(2**62), "4ns"), "1385-06-12T00:25:26.290448384Z"),
    (np.datetime64(-1, "ps"), "1969-12-31T23:59:59.999999999999Z"),
], ids=["positive-4ns", "negative-4ns", "negative-picosecond"])
def test_numpy_timestamp_exact_utc(temporal_plane, value, utc):
    annotate(temporal_plane).rule("time", value)
    stored = get_annotations(temporal_plane, validate_coords=True)["annotations"][0]
    assert stored["value"] == utc


@pytest.mark.parametrize("value", [
    np.datetime64("0000", "Y"),
    np.datetime64("10000", "Y"),
    np.datetime64(2**62, "4Y"),
    np.datetime64(-(2**62), "4M"),
], ids=["year-zero", "year-10000", "huge-multiplied-years", "huge-multiplied-months"])
def test_numpy_timestamp_rejects_out_of_range_year(temporal_plane, value):
    with pytest.raises(AnnotationError):
        annotate(temporal_plane).rule("time", value)


@pytest.mark.parametrize("coords", [("time", "delay"), ("delay", "time")])
def test_mixed_temporal_rectangle(temporal_plane, coords):
    # The lower corner's local date is later but its UTC instant is 1 ns earlier.
    times = [pd.Timestamp("2026-01-01T00:00:00+01:00"),
             np.datetime64("2025-12-31T23:00:00.000000001")]
    delays = [timedelta(seconds=-2), np.timedelta64(3, "s")]
    columns = {"time": times, "delay": delays}
    bounds = list(zip(columns[coords[0]], columns[coords[1]]))
    rectangle = {"type": "rectangle", "coords": coords, "bounds": bounds}
    doc = {"version": 1, "annotations": [rectangle]}
    validate_annotations(doc)
    set_annotations(temporal_plane, doc)
    stored = get_annotations(temporal_plane, validate_coords=True)["annotations"][0]
    assert stored["coords"] == list(coords)
    time_axis = coords.index("time")
    assert [pd.Timestamp(p[time_axis]) for p in stored["bounds"]] == [
        pd.Timestamp("2025-12-31T23:00:00Z"), pd.Timestamp("2025-12-31T23:00:00.000000001Z"),
    ]
    assert [p[coords.index("delay")] for p in stored["bounds"]] == [-2, 3]

    original = temporal_plane.attrs[ATTR_NAME]
    for axis in (0, 1):
        reversed_bounds = [list(p) for p in bounds]
        reversed_bounds[0][axis], reversed_bounds[1][axis] = bounds[1][axis], bounds[0][axis]
        with pytest.raises(AnnotationError):
            annotate(temporal_plane).rectangle(coords, reversed_bounds)
        assert temporal_plane.attrs[ATTR_NAME] == original


@pytest.mark.parametrize("coords", [("delay", "$value"), ("$value", "delay")])
def test_duration_in_mixed_numeric_plane(temporal_plane, coords):
    duration = pd.Timedelta(5, unit="ns")
    values = {"delay": duration, "$value": 2}
    position = [values[coord] for coord in coords]
    builder = annotate(temporal_plane).point(coords, position)
    stored = builder.document["annotations"][0]["at"]
    assert stored[coords.index("delay")] == pytest.approx(5e-9, rel=1e-15, abs=0)
    assert stored[coords.index("$value")] == 2
    original = temporal_plane.attrs[ATTR_NAME]
    with pytest.raises(AnnotationError):
        builder.point(coords, position[::-1])
    assert temporal_plane.attrs[ATTR_NAME] == original


@pytest.mark.parametrize("annotation", [
    {"type": "rule", "coord": "x", "value": 1, "label": date(2026, 1, 1)},
    {"type": "rule", "coord": "x", "value": 1, "id": np.datetime64("2026-01-01")},
    {"type": "rule", "coord": date(2026, 1, 1), "value": 1},
    {"type": "rule", "coord": "x", "value": 1, "style": {"stroke_width": timedelta(seconds=1)}},
    {"type": "text", "coords": ["x", "y"], "at": [1, 2], "label": "peak",
     "label_style": {"offset": [0, pd.Timedelta(seconds=1)]}},
    {"type": "ellipse", "coords": ["x", "y"], "center": [0, 0], "radii": [1, np.timedelta64(1, "s")]},
    {"type": "ellipse", "coords": ["x", "y"], "center": [0, 0], "radii": [1, 1],
     "angle_deg": timedelta(seconds=1)},
    {"type": "ellipse", "coords": ["x", "y"], "center": [timedelta(seconds=1), 0], "radii": [1, 1]},
], ids=["label", "id", "coord", "stroke-width", "label-offset", "radius", "angle", "ellipse-center"])
@pytest.mark.parametrize("with_target", [False, True])
def test_temporal_input_in_wrong_field(image, annotation, with_target):
    # A timestamp-like name really exists, so coordinate resolution alone cannot reject the date.
    image = image.assign_coords({"2026-01-01T00:00:00Z": 0})
    document = {"version": 1, "annotations": [annotation]}
    with pytest.raises(AnnotationError):
        validate_annotations(document, image if with_target else None)


@pytest.mark.parametrize(("coord", "value"), [
    ("$value", timedelta(seconds=1)),
    ("time", np.timedelta64(1, "ns")),
    ("delay", date(2026, 1, 1)),
    ("time", pd.NaT),
    ("delay", np.timedelta64("NaT")),
    ("delay", np.timedelta64(2, "3Y")),
])
def test_invalid_temporal_replacement_is_atomic(temporal_plane, coord, value):
    annotate(temporal_plane).rule("delay", 0, id="original")
    original = temporal_plane.attrs[ATTR_NAME]
    replacement = {"version": 1, "annotations": [
        {"type": "rule", "coord": "delay", "value": 2},
        {"type": "rule", "coord": coord, "value": value},
    ]}
    with pytest.raises(AnnotationError):
        set_annotations(temporal_plane, replacement)
    assert temporal_plane.attrs[ATTR_NAME] == original


def test_general_sequences(image):
    coords = UserList(["x", "y"])
    points = UserList([range(2), range(2, 4)])
    line = {"type": "polyline", "coords": coords, "vertices": points}
    document = {"version": 1, "annotations": UserList([line])}
    validate_annotations(document)
    set_annotations(image, document)
    annotate(image).point(coords, range(4, 6))
    assert get_annotations(image)["annotations"] == [
        {"type": "polyline", "coords": ["x", "y"], "vertices": [[0, 1], [2, 3]]},
        {"type": "point", "coords": ["x", "y"], "at": [4, 5]},
    ]


def test_fully_unmasked_positions(image):
    bounds = np.ma.array([[0, 1], [2, 3]], mask=False)
    builder = annotate(image).rectangle(("x", "y"), bounds).band("x", range(2))
    rectangle, band = builder.document["annotations"]
    assert rectangle["bounds"] == [[0, 1], [2, 3]]
    assert band["range"] == [0, 1]


@pytest.mark.parametrize("position", [
    bytes([1, 2]), bytearray([1, 2]), memoryview(bytes([1, 2])),
    np.ma.array([1, 2], mask=[False, True]), [0, np.ma.masked],
    [0, np.ma.array(2, mask=True)],
], ids=["bytes", "bytearray", "memoryview", "masked-array", "masked-element", "masked-scalar"])
def test_invalid_container_extend_is_atomic(image, position):
    builder = annotate(image).rule("x", 1, id="original")
    original = image.attrs[ATTR_NAME]
    with pytest.raises(AnnotationError):
        builder.extend([
            {"type": "rule", "coord": "x", "value": 2},
            {"type": "point", "coords": ["x", "y"], "at": position},
        ])
    assert image.attrs[ATTR_NAME] == original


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
def test_example_documents(name, image):
    document = json.loads((Path(__file__).parents[1] / "examples" / f"xmarks-{name}.json").read_text())
    da = image if name == "image" else xr.DataArray([1, 2], dims="energy", coords={"energy": [9.5, 12.]})
    set_annotations(da, document)
    assert get_annotations(da) == document


@pytest.mark.parametrize("engine,module", [("scipy", "scipy"), ("h5netcdf", "h5netcdf")])
def test_netcdf_roundtrip(image, tmp_path, engine, module):
    pytest.importorskip(module)
    (annotate(image)
     .rule("x", 1, label="Peak \u03b1 \u00b5m", label_style={"frame_edge": "start", "side": "negative"})
     .point(("x", "y"), (2, 3), label="Center", label_style={"position": "top-left"}))
    p = tmp_path / "sample.nc"
    options = {"engine": engine}
    if engine == "h5netcdf":
        options["group"] = "results/image"
    image.to_netcdf(p, **options)
    with xr.open_dataarray(p, **options) as loaded:
        assert get_annotations(loaded, validate_coords=True) == get_annotations(image)
        xr.testing.assert_identical(loaded, image)


def test_annotation_storage_key(image):
    image.attrs["plot_annotations"] = "unrelated metadata"
    assert get_annotations(image)["annotations"] == []
    annotate(image).rule("x", 1)
    assert json.loads(image.attrs["xmarks"]) == get_annotations(image)
    clear_annotations(image)
    assert "xmarks" not in image.attrs
    assert image.attrs["plot_annotations"] == "unrelated metadata"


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


def test_label_placement_metadata(image):
    a = (annotate(image)
         .rule("x", 1, label="Edge", label_style={"side": "negative", "color": "#FF0000"})
         .band("y", (1, 2), label="Window", label_style={"frame_edge": "start"})
         .point(("x", "y"), (2, 3), label="Peak", label_style={"position": "bottom-right", "offset": (1, 2)})
         .text(("x", "y"), (3, 4), "Detector", label_style={"position": "top", "font_size": 14}))
    assert [item["label_style"] for item in a.document["annotations"]] == [
        {"side": "negative", "color": "#FF0000"},
        {"frame_edge": "start"},
        {"position": "bottom-right", "offset": [1, 2]},
        {"position": "top", "font_size": 14},
    ]


@pytest.mark.parametrize(("kind", "label_style"), [
    ("rule", {"position": "left"}),
    ("rule", {"side": "left"}),
    ("rule", {"frame_edge": "bottom"}),
    ("band", {"position": "top"}),
    ("point", {"side": "negative"}),
    ("point", {"frame_edge": "end"}),
    ("point", {"position": "upper-left"}),
    ("point", {"position": None}),
])
def test_invalid_label_placement(image, kind, label_style):
    a = annotate(image).rule("y", 2, label="Existing")
    original = image.attrs[ATTR_NAME]
    args = {"rule": ("x", 1), "band": ("x", (1, 2)), "point": (("x", "y"), (1, 2))}
    with pytest.raises(AnnotationError):
        getattr(a, kind)(*args[kind], label="Label", label_style=label_style)
    assert image.attrs[ATTR_NAME] == original


def test_mixed_case_rgb_colors(image):
    color = "#aB12Ef"
    a = annotate(image).point(
        ("x", "y"), (0, 0), stroke_color=color, fill_color=color,
        label="Peak", label_style={"color": color},
    )
    point = a.document["annotations"][0]
    assert point["style"] == {"stroke_color": color, "fill_color": color}
    assert point["label_style"] == {"color": color}


def test_rule_stroke_color_rejects_trailing_newline(image):
    with pytest.raises(AnnotationError):
        annotate(image).rule("x", 1, stroke_color="#aB12Ef\n")


@pytest.mark.parametrize("options", [
    {"stroke_color": "#aB12Ef\n"},
    {"fill_color": "#aB12Ef\n"},
    {"label": "Peak", "label_style": {"color": "#aB12Ef\n"}},
], ids=["stroke", "fill", "label"])
def test_point_color_rejects_trailing_newline(image, options):
    with pytest.raises(AnnotationError):
        annotate(image).point(("x", "y"), (0, 0), **options)


def test_dashed_point_outline(image):
    a = annotate(image).point(("x", "y"), (0, 0), stroke_dash="dashed")
    assert a.document["annotations"][0]["style"] == {"stroke_dash": "dashed"}


@pytest.mark.parametrize("dash", ["solid", "dotted", "dashdot"])
def test_point_outline_dash(image, dash):
    a = annotate(image).point(("x", "y"), (0, 0), stroke_dash=dash)
    assert a.document["annotations"][0]["style"] == {"stroke_dash": dash}


def test_point_outline_rejects_unknown_dash(image):
    with pytest.raises(AnnotationError):
        annotate(image).point(("x", "y"), (0, 0), stroke_dash="striped")
