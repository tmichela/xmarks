"""Shared renderer behavior, including the metadata-only installation."""

import subprocess
import sys

import numpy as np
import pytest
import xarray as xr

from xmarks import ATTR_NAME, AnnotationError, annotate, track
from xmarks.renderers import AxisBinding
from xmarks.renderers._common import create_layer


def _render(obj, *, x=None, y=None, variable=None, inferred_axes=None, encode=None):
    """Treat resolved annotations as the owned models for backend-neutral tests."""
    attached = []
    visibility = []

    def replace(old, new):
        assert tuple(attached) == old
        attached[:] = new

    layer = create_layer(
        obj, x=x, y=y, variable=variable, inferred_axes=inferred_axes,
        make_encoder=lambda: encode or (lambda _axis, value, _kind, _dtype: value),
        build=tuple, replace=replace,
        set_visible=lambda owned, visible: visibility.append((owned, visible)),
    )
    return layer, attached, visibility


def test_core_does_not_import_optional_libraries():
    code = """
import sys
class BlockPlotting:
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'bokeh', 'holoviews', 'matplotlib', 'panel'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, BlockPlotting())
import xmarks
import xmarks.renderers
assert xmarks.schema()
assert xmarks.renderers.AxisBinding('energy').reference == 'energy'
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_inference_order_and_partial_swap():
    da = xr.DataArray([2., 4.], dims="energy", coords={"wavelength": ("energy", [6., 8.])})
    (annotate(da).point(("energy", "$value"), (0.25, 3))
                 .rule("wavelength", 7, id="wavelength"))
    default, items, _ = _render(da)
    assert items[0].points == ((0.25, 3),)
    assert default.skipped[0].id == "wavelength"

    _, items, _ = _render(da, x="$value")
    assert items[0].points == ((3, 0.25),)

    _, items, _ = _render(da, inferred_axes=("$value", "wavelength"))
    assert [a.axis for a in items] == [1]

    _, items, _ = _render(da, x="energy", inferred_axes=("$value", "wavelength"))
    assert [a.axis for a in items] == [1]


def test_unresolved_and_duplicate_bindings():
    da = xr.DataArray(np.zeros((2, 2, 2)), dims=("a", "b", "c"))
    annotate(da).rule("c", 1)
    with pytest.raises(AnnotationError, match="provide distinct x= and y="):
        _render(da)
    with pytest.raises(AnnotationError, match="distinct"):
        _render(da, x="c", y="c")
    assert _render(da, x="c", y="b")[1][0].values == (1,)


def test_frame_marks_update_from_dataset_slices():
    cube = xr.DataArray(
        np.zeros((3, 4, 5)), dims=("time", "y", "x"), name="signal",
        coords={"time": [10, 20, 30], "edge_x": ("time", [1, 2, np.nan])},
    ).to_dataset()
    (annotate(cube, variable="signal")
     .rule("x", 10)
     .rule("x", track("edge_x"), id="edge", label="Edge", stroke_color="#003366")
     .rule("x", 15, id="edge", sel={"time": 20})
     .point(("x", "y"), (2, 3), sel={"time": 30}))

    layer, items, _ = _render(cube.isel(time=0), variable="signal")
    assert layer.skipped == ()
    assert [a.values for a in items] == [(10,), (1,)]
    layer.update(cube.sel(time=20))
    assert layer.skipped == ()
    assert [a.values for a in items] == [(10,), (15,)]
    assert items[1].label.text == "Edge"
    assert items[1].label.anchor == (15, None)
    assert items[1].style["stroke_color"] == "#003366"
    layer.update(cube.sel(time=30))
    assert layer.skipped == ()
    rule, point = items
    assert rule.values == (10,)
    assert point.points == ((2, 3),)


def test_frame_skips_use_original_indices_and_winning_definition():
    cube = xr.DataArray(
        np.zeros((2, 4, 5)), dims=("time", "y", "x"),
        coords={"time": [10, 20], "edge_x": ("time", [1, 2])},
    )
    (annotate(cube)
     .rule("x", 10, sel={"time": 10})
     .rule("x", 2, id="limit")
     .rule("x", 0, id="limit", sel={"time": 20})
     .rule("x", track("edge_x"), id="edge"))
    layer, items, _ = _render(cube.sel(time=20).drop_vars("edge_x"), x=AxisBinding("x", lambda v: 1 / v))
    assert items == []
    assert [(s.index, s.id) for s in layer.skipped] == [(2, "limit"), (3, "edge")]
    assert "conversion" in layer.skipped[0].reason
    assert "edge_x" in layer.skipped[1].reason
    layer.update(cube.sel(time=10))
    assert [a.values for a in items] == [(0.1,), (0.5,), (1,)]
    assert layer.skipped == ()


def test_unresolved_selector_skips_only_the_local_mark():
    cube = xr.DataArray(np.zeros((2, 4, 5)), dims=("time", "y", "x"), coords={"time": [10, 20]})
    annotate(cube).rule("y", 2, sel={"time": 20})
    # There is no need to infer display axes until a mark applies.
    layer, items, _ = _render(cube)
    assert items == []
    assert "time" in layer.skipped[0].reason
    annotate(cube).rule("x", 10)
    for source in (cube, cube.sel(time=20, drop=True)):
        layer, items, _ = _render(source, x="x", y="y")
        assert [a.values for a in items] == [(10,)]
        skipped, = layer.skipped
        assert skipped.index == 0
        assert "time" in skipped.reason


def test_invalid_tracked_geometry_recovers_on_next_frame():
    stack = xr.DataArray([[1], [2]], dims=("time", "x"), coords={"upper": ("time", [0, 3])})
    annotate(stack).rule("x", 1).band("x", (1, track("upper")), id="window")
    layer, items, _ = _render(stack.isel(time=0))
    assert [a.values for a in items] == [(1,)]
    skipped, = layer.skipped
    assert skipped.id == "window" and "strictly increasing" in skipped.reason
    layer.update(stack.isel(time=1))
    assert layer.skipped == ()
    assert [a.values for a in items] == [(1,), (1, 3)]


def test_decreasing_conversion_and_scientific_ellipse_rotation():
    da = xr.DataArray(np.zeros((4, 5)), dims=("a", "b"))
    (annotate(da)
     .rectangle(("a", "b"), ((1, 2), (3, 4)), label="upper")
     .band("a", (1, 3), label="middle")
     .ellipse(("a", "b"), (2, 4), (3, 1), angle_deg=90, label="center"))
    _, items, _ = _render(da, x=AxisBinding("b", lambda b: 2 * b),
                          y=AxisBinding("a", lambda a: -a))
    rect, band, ellipse = items
    assert rect.points == ((4, -3), (8, -1))
    assert rect.label.anchor == (8, -3)
    assert band.values == (-3, -1)
    assert band.label.anchor == (None, -2)
    assert band.label.offset == (-4, 4)
    assert len(ellipse.points) == 128
    assert ellipse.points[0] == pytest.approx((14, -2))
    assert ellipse.label.anchor == (8, -2)


@pytest.mark.parametrize("position, offset, alignment", [
    (None, (14, 14), ("left", "bottom")),
    ("top", (0, 14), ("center", "bottom")),
    ("bottom", (0, -14), ("center", "top")),
    ("left", (-14, 0), ("right", "center")),
    ("right", (14, 0), ("left", "center")),
    ("top-left", (-14, 14), ("right", "bottom")),
    ("top-right", (14, 14), ("left", "bottom")),
    ("bottom-left", (-14, -14), ("right", "top")),
    ("bottom-right", (14, -14), ("left", "top")),
])
def test_point_label_placement(position, offset, alignment):
    da = xr.DataArray(np.zeros((3, 4)), dims=("a", "b"))
    annotate(da).point(("a", "b"), (1, 2), size=20, label="Marker",
                       label_style=None if position is None else {"position": position})
    for x, y, anchor in [("a", "b", (1, 2)), ("b", "a", (2, 1))]:
        _, items, _ = _render(da, x=x, y=y)
        label = items[0].label
        assert label.anchor == anchor
        assert label.offset == offset
        assert (label.horizontal, label.vertical) == alignment


def test_axis_label_controls_are_independent_when_axes_swap():
    da = xr.DataArray(np.zeros((4, 5)), dims=("a", "b"))
    (annotate(da)
     .rule("a", 2, label="Default")
     .rule("a", 2, label="Start", label_style={"frame_edge": "start"})
     .band("a", (1, 3), label="Negative", label_style={"side": "negative"})
     .band("a", (1, 3), label="Both", label_style={"frame_edge": "start", "side": "negative"}))

    _, vertical, _ = _render(da, x="a", y="b")
    _, horizontal, _ = _render(da, x="b", y="a")
    assert [item.label.anchor for item in vertical] == [(2, None)] * 4
    assert [item.label.anchor for item in horizontal] == [(None, 2)] * 4
    assert [item.label.frame_edge for item in vertical] == ["end", "start", "end", "start"]
    assert [item.label.frame_edge for item in horizontal] == ["end", "start", "end", "start"]
    assert [item.label.offset for item in vertical] == [(4, -4), (4, 4), (-4, -4), (-4, 4)]
    assert [item.label.offset for item in horizontal] == [(-4, 4), (4, 4), (-4, -4), (4, -4)]


def test_explicit_offset_replaces_placement_gap():
    da = xr.DataArray(np.zeros((3, 4)), dims=("a", "b"))
    (annotate(da)
     .text(("a", "b"), (1, 2), "Note", label_style={"position": "left", "offset": [0, 3]})
     .rule("a", 1, label="Rule", label_style={"frame_edge": "start", "offset": [1, 2]}))
    _, items, _ = _render(da)
    text, rule = (item.label for item in items)
    assert text.offset == (0, 3)
    assert (text.horizontal, text.vertical) == ("right", "center")
    assert rule.offset == (1, 2)
    assert rule.frame_edge == "start"


def test_dates_and_durations_are_converted_before_backend_encoding():
    da = xr.DataArray(np.zeros((2, 2)), dims=("duration", "time"), coords={
        "time": np.array(["1900-01-01", "1970-01-02"], dtype="datetime64[s]"),
        "duration": np.array([4, 6], dtype="timedelta64[ms]"),
    })
    (annotate(da)
     .point(("time", "duration"), ("1969-12-31T23:59:59.999999999Z", 0.005))
     .rule("time", "1600-01-01T04:00:00+04:00"))

    def encode(_axis, value, kind, _dtype):
        if kind == "datetime":
            return value.astype("datetime64[D]").astype("i8")
        return value

    def move(stamp):
        if stamp.dtype == np.dtype("datetime64[ns]"):
            assert stamp == np.datetime64(-1, "ns")
            return stamp + np.timedelta64(1, "ns")
        assert stamp == np.datetime64("1600-01-01", "us")
        return 12

    _, items, _ = _render(da, x=AxisBinding("time", move),
                          y=AxisBinding("duration", lambda seconds: seconds * 1000), encode=encode)
    assert items[0].points == ((0, 5),)
    assert items[1].values == (12,)


@pytest.mark.parametrize("width", [2, 3])
def test_band_midpoint_preserves_integer_precision_for_converter(width):
    origin = 2**60
    da = xr.DataArray([1], dims="x")
    annotate(da).band("x", (origin + 100, origin + 100 + width), label="center")
    layer, items, _ = _render(da, x=AxisBinding("x", lambda value: value - origin))
    assert layer.skipped == ()
    assert items[0].values == (100, 100 + width)
    assert items[0].label.anchor == (100 + width / 2, None)


def test_ellipse_preserves_offsets_through_conversion_and_skips_a_flat_projection():
    origin = 2**60
    da = xr.DataArray([1], dims="x")
    annotate(da).ellipse(("x", "$value"), (origin + 100, 0), (2, 1), label="center")
    layer, items, _ = _render(da, x=AxisBinding("x", lambda value: value - origin))
    assert layer.skipped == ()
    ellipse, = items
    assert ellipse.label.anchor == (100, 0)
    for (x, y), angle in zip(ellipse.points, np.arange(128) * np.pi / 64, strict=True):
        assert (x, y) == pytest.approx((100 + 2 * np.cos(angle), np.sin(angle)))

    layer, items, _ = _render(da)
    assert items == []
    assert len(layer.skipped) == 1
    assert "zero area in plotted coordinates" in layer.skipped[0].reason


def test_ellipse_radius_below_float_spacing_survives_origin_subtraction():
    origin = 1_700_000_000
    da = xr.DataArray([1], dims="x")
    annotate(da).ellipse(("x", "$value"), (origin, 0), (1e-8, 1), label="center")
    layer, items, _ = _render(da, x=AxisBinding("x", lambda x: (x - origin) * 1e9))

    assert layer.skipped == ()
    ellipse, = items
    assert ellipse.label.anchor == (0, 0)
    angles = np.arange(128) * np.pi / 64
    expected = np.column_stack((10 * np.cos(angles), np.sin(angles)))
    np.testing.assert_allclose(ellipse.points, expected, atol=1e-14)


def test_ellipse_accepts_float_only_axis_converters():
    da = xr.DataArray([1], dims="x")
    annotate(da).ellipse(("x", "$value"), (10, 0), (1, 1))
    layer, items, _ = _render(da, x=AxisBinding("x", np.log))

    assert layer.skipped == ()
    xs = [x for x, _ in items[0].points]
    np.testing.assert_allclose(xs, np.log(10 + np.cos(np.arange(128) * np.pi / 64)))


def test_float_band_midpoint_uses_floating_point_converter_arithmetic():
    da = xr.DataArray([1], dims="x")
    annotate(da).band("x", (3e9, 5e9), label="center")
    layer, items, _ = _render(da, x=AxisBinding("x", np.square))
    assert layer.skipped == ()
    assert items[0].values == (9e18, 2.5e19)
    assert items[0].label.anchor == (1.6e19, None)


def test_paths_collapsing_after_conversion_are_skipped():
    origin = 2**53
    da = xr.DataArray([1], dims="x")
    coords = ("x", "$value")
    (annotate(da)
     .polyline(coords, [(origin, 1), (origin + 1, 1)], label="collapsed")
     .polygon(coords, [(0, origin), (1, origin + 1), (2, origin)], label="flat")
     .polyline(coords, [(0, 0), (1, 0), (0, 0)])
     .polygon(coords, [(origin, origin), (origin + 2, origin), (origin, origin + 2)]))
    layer, items, _ = _render(da)
    assert [(s.index, s.type) for s in layer.skipped] == [(0, "polyline"), (1, "polygon")]
    assert all("plotted coordinates" in s.reason for s in layer.skipped)
    assert [a.kind for a in items] == ["polyline", "polygon"]


def test_skips_updates_and_detachment():
    da = xr.DataArray(np.zeros((3, 4)), dims=("a", "b"))
    (annotate(da).rule("a", 0, id="missing")
                 .rule("b", 1, id="conversion")
                 .rule("b", 2, label="valid",
                       label_style={"color": "#B21000", "offset": [-2, 3], "font_size": 14}))
    view = da.isel(a=0, drop=True)
    ds = xr.Dataset({"signal": view})
    layer, items, visibility = _render(
        ds, variable="signal", x=AxisBinding("b", lambda value: 1 / (value - 1)),
    )
    assert [(s.index, s.id) for s in layer.skipped] == [(0, "missing"), (1, "conversion")]
    assert "not displayed" in layer.skipped[0].reason
    assert "conversion" in layer.skipped[1].reason
    assert len(items) == 1
    assert items[0].values == (1,)
    assert items[0].label.color == "#B21000"
    assert items[0].label.font_size == 14
    assert items[0].label.offset == (-2, 3)
    layer.set_visible(False)
    layer.update(ds)
    assert visibility[-1] == (tuple(items), False)
    bad = view.copy()
    bad.attrs[ATTR_NAME] = '{"version": 999, "annotations": []}'
    with pytest.raises(AnnotationError):
        layer.update(bad)
    assert len(items) == 1
    layer.remove()
    layer.remove()
    assert items == []
    layer.update(view.drop_attrs())
    assert layer.skipped == ()
