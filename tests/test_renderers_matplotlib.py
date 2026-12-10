# ruff: noqa: E402
import re
from io import BytesIO
from xml.etree import ElementTree

import numpy as np
import pytest
import xarray as xr

from xmarks import ATTR_NAME, AnnotationError, annotate
from xmarks.renderers import AxisBinding

mpl = pytest.importorskip("matplotlib", minversion="3.10")

from matplotlib import dates
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.markers import MarkerStyle
from matplotlib.patches import FancyArrowPatch, PathPatch, Polygon
from matplotlib.path import Path
from matplotlib.text import Text

from xmarks.renderers.matplotlib import render_annotations


@pytest.fixture
def axes():
    figure = Figure(figsize=(4, 3), dpi=96)
    FigureCanvasAgg(figure)
    return figure.subplots()


@pytest.fixture
def image():
    return xr.DataArray(np.zeros((8, 8)), dims=("y", "x"))


def test_all_primitives_and_styles_draw_in_order(axes, image):
    plane = ("x", "y")
    (
        annotate(image)
        .rule(
            "x",
            2,
            label="rule",
            stroke_color="#FF0000",
            stroke_width=2,
            stroke_opacity=0.4,
            stroke_dash="dotted",
        )
        .band("y", (1, 2), label="band", fill_color="#00FF00", fill_opacity=0.3)
        .point(plane, (2, 3), marker="diamond")
        .segment(plane, (1, 1), (2, 3))
        .arrow(plane, (2, 3), (3, 5), head_size=12)
        .rectangle(plane, ((1, 2), (3, 4)))
        .ellipse(plane, (3, 4), (2, 1), angle_deg=20)
        .polygon(plane, [(1, 1), (3, 1), (2, 3)])
        .polyline(plane, [(1, 1), (2, 2), (3, 1)])
        .text(
            plane,
            (2, 3),
            r"Literal $x_1$ \textbf{a} <b>",
            label_style={
                "color": "#0000FF",
                "font_size": 16,
            },
        )
    )
    axes.set(xlim=(0, 7), ylim=(0, 7))
    with mpl.rc_context({"text.usetex": True, "text.parse_math": True}):
        # Create tick labels under the test's normal (non-TeX) axes settings.
        axes.set_axis_off()
        layer = render_annotations(axes, image)
        axes.figure.canvas.draw()

    assert layer.skipped == ()
    assert len(axes.artists) == 1
    children = axes.artists[0].get_children()
    assert [type(child) for child in children] == [
        Line2D,
        Polygon,
        PathPatch,
        Line2D,
        FancyArrowPatch,
        Polygon,
        Polygon,
        Polygon,
        Line2D,
        Text,
        Text,
        Text,
    ]
    rule, band, point, _, arrow, _, ellipse, _, _, rule_label, band_label, text = (
        children
    )
    assert rule.get_linewidth() == 1.5
    assert rule.get_color() == to_rgba("#FF0000", 0.4)
    assert rule.get_linestyle() == ":"
    assert band.get_facecolor() == to_rgba("#00FF00", 0.3)
    assert point.get_facecolor() == to_rgba("#0072B2")
    assert arrow.get_mutation_scale() == 9
    assert ellipse.get_xy()[0] == pytest.approx((4.87938524, 4.68404029))
    assert rule_label.get_text() == "rule"
    assert band_label.get_text() == "band"
    assert text.get_text() == r"Literal $x_1$ \textbf{a} <b>"
    assert text.get_color() == "#0000FF"
    assert text.get_fontsize() == 12
    assert not text.get_parse_math()
    assert not text.get_usetex()
    assert all(
        child.get_clip_on() and child.get_clip_box() is not None for child in children
    )


def test_zero_width_dashed_strokes_preserve_fill_and_label_on_export(axes, image):
    (
        annotate(image)
        .band(
            "x",
            (0.25, 0.75),
            stroke_width=0,
            stroke_dash="dashed",
            fill_color="#00FF00",
            label="Band label",
        )
        .rule("y", 0.5, stroke_width=0, stroke_dash="dotted")
        .arrow(
            ("x", "y"), (0.25, 0.25), (0.75, 0.75),
            stroke_width=0, stroke_color="#FF0088", label="Arrow label",
            label_style={"color": "#222222"},
        )
    )
    assert render_annotations(axes, image).skipped == ()
    axes.figure.canvas.draw()
    svg = BytesIO()
    with mpl.rc_context({"svg.fonttype": "none"}):
        axes.figure.savefig(svg, format="svg")
    axes.figure.savefig(BytesIO(), format="pdf")
    assert b"fill: #00ff00" in svg.getvalue()
    assert b">Band label</text>" in svg.getvalue()
    assert b"#ff0088" not in svg.getvalue()
    assert b">Arrow label</text>" in svg.getvalue()


def test_line_annotations_ignore_default_markers_on_export(axes, image):
    plane = ("x", "y")
    (annotate(image)
     .rule("x", 0.5, stroke_width=0, stroke_color="#FF0088")
     .segment(plane, (0, 0), (1, 1))
     .polyline(plane, [(0, 0), (0.25, 0.75), (1, 1)]))
    axes.set_axis_off()
    with mpl.rc_context({"lines.marker": "o"}):
        assert render_annotations(axes, image).skipped == ()
        svg = BytesIO()
        axes.figure.savefig(svg, format="svg")

    assert b"#ff0088" not in svg.getvalue()
    root = ElementTree.fromstring(svg.getvalue())
    assert root.findall(".//{*}use") == []


@pytest.mark.parametrize(
    ("marker", "native"),
    [
        ("circle", "o"),
        ("square", "s"),
        ("triangle", "^"),
        ("diamond", "D"),
        ("cross", "+"),
    ],
)
def test_marker_path_tracks_data_at_constant_screen_size(axes, image, marker, native):
    annotate(image).point(
        ("x", "y"), (2, 3), marker=marker, size=12, stroke_dash="dashed"
    )
    axes.set(xlim=(1, 4), ylim=(1, 5))
    render_annotations(axes, image)
    (point,) = axes.artists[0].get_children()
    marker_style = MarkerStyle(native)
    nominal_vertices = marker_style.get_transform().transform(
        marker_style.get_path().vertices
    )
    assert point.get_linestyle() == "dashed"

    for dpi, xlim, ylim in [(96, (1, 4), (1, 5)), (192, (7, 0), (12, -1))]:
        axes.figure.set_dpi(dpi)
        axes.set(xlim=xlim, ylim=ylim)
        axes.figure.canvas.draw()
        expected = nominal_vertices * (12 * dpi / 96) + axes.transData.transform((2, 3))
        np.testing.assert_allclose(
            point.get_transform().transform(point.get_path().vertices), expected
        )


def test_arrowhead_uses_nominal_size_at_each_dpi(axes, image):
    annotate(image).arrow(
        ("x", "y"),
        (1, 3),
        (6, 3),
        head_size=12,
        stroke_color="#FF0000",
        stroke_opacity=0.4,
    )
    axes.set(xlim=(0, 7), ylim=(0, 7))
    render_annotations(axes, image)
    (arrow,) = axes.artists[0].get_children()
    assert arrow.get_edgecolor() == arrow.get_facecolor() == to_rgba("#FF0000", 0.4)

    for dpi in (96, 192):
        axes.figure.set_dpi(dpi)
        axes.figure.canvas.draw()
        path = arrow.get_transform().transform_path(arrow.get_path())
        head_start = np.flatnonzero(path.codes == Path.MOVETO)[-1]
        head = path.vertices[head_start:-1]
        np.testing.assert_allclose(np.ptp(head, axis=0), [12 * dpi / 96] * 2)


def test_swapped_frame_transforms_and_label_offsets_follow_zoom_and_resize(axes, image):
    (
        annotate(image)
        .rule("y", 2, label="top", label_style={"offset": [6, -8]})
        .band("x", (3, 5), label="right", label_style={"offset": [-6, 8]})
        .segment(("x", "y"), (3, 2), (5, 6))
    )
    axes.set(xscale="log", xlim=(1, 8), ylim=(1, 8))
    render_annotations(axes, image, x="y", y="x")
    rule, band, segment, top, right = axes.artists[0].get_children()

    for size, limits in [((4, 3), (1, 8)), ((7, 4), (7, 1))]:
        axes.figure.set_size_inches(*size)
        axes.set(xlim=limits, ylim=limits)
        axes.figure.canvas.draw()
        x = axes.transData.transform((2, 4))[0]
        low, middle, high = axes.transData.transform([(2, 3), (2, 4), (2, 5)])[:, 1]
        left, bottom, right_edge, top_edge = axes.bbox.extents

        np.testing.assert_allclose(
            rule.get_transform().transform(rule.get_xydata()),
            [(x, bottom), (x, top_edge)],
        )
        np.testing.assert_allclose(
            band.get_transform().transform(band.get_xy()),
            [
                (left, low),
                (right_edge, low),
                (right_edge, high),
                (left, high),
                (left, low),
            ],
        )
        np.testing.assert_allclose(segment.get_xydata(), [(2, 3), (6, 5)])
        np.testing.assert_allclose(
            top.get_transform().transform(top.get_position()), (x + 6, top_edge - 8)
        )
        np.testing.assert_allclose(
            right.get_transform().transform(right.get_position()),
            (right_edge - 6, middle + 8),
        )


def test_label_placement_follows_display_axes_on_zoom_and_resize(axes, image):
    (
        annotate(image)
        .rule("y", 2, label="Vertical rule",
              label_style={"frame_edge": "start", "side": "negative"})
        .band("x", (3, 5), label="Horizontal band",
              label_style={"frame_edge": "start", "side": "negative", "offset": [6, -7]})
        .point(("y", "x"), (4, 5), size=16, label="Point",
               label_style={"position": "top"})
    )
    axes.set(xscale="log", xlim=(1, 8), ylim=(0, 8))
    assert render_annotations(axes, image, x="y", y="x").skipped == ()
    _, _, _, rule, band, point = axes.artists[0].get_children()
    assert (rule.get_ha(), rule.get_va()) == ("right", "bottom")
    assert (band.get_ha(), band.get_va()) == ("left", "top")
    assert (point.get_ha(), point.get_va()) == ("center", "bottom")

    for size, xlim, ylim in [((4, 3), (1, 8), (0, 8)), ((7, 4), (7, 1), (7, 2))]:
        axes.figure.set_size_inches(*size)
        axes.set(xlim=xlim, ylim=ylim)
        axes.figure.canvas.draw()
        left, bottom, _, _ = axes.bbox.extents
        (rule_x, band_y), (point_x, point_y) = axes.transData.transform([(2, 4), (4, 5)])
        for label, expected in (
            (rule, (rule_x - 4, bottom + 4)),
            (band, (left + 6, band_y - 7)),
            (point, (point_x, point_y + 12)),
        ):
            np.testing.assert_allclose(label.get_transform().transform(label.get_position()), expected)


def test_lifecycle_and_autoscaling_are_isolated(axes, image):
    (data,) = axes.plot([0, 1], [2, 3], zorder=30)
    unrelated = axes.text(0.5, 2.5, "science")
    initial_limits = axes.get_xlim(), axes.get_ylim()
    initial_data_limits = axes.dataLim.get_points().copy()
    annotate(image).rectangle(("x", "y"), ((100, 200), (300, 400)))
    layer = render_annotations(axes, image)
    other_layer = render_annotations(axes, image)
    first, other = axes.artists

    assert first.get_zorder() > data.get_zorder()
    assert (axes.get_xlim(), axes.get_ylim()) == initial_limits
    np.testing.assert_array_equal(axes.dataLim.get_points(), initial_data_limits)
    assert axes.get_autoscalex_on() and axes.get_autoscaley_on()

    data.set_data([0, 2], [-3, 4])
    axes.relim()
    axes.autoscale_view()
    np.testing.assert_array_equal(axes.dataLim.get_points(), [[0, -3], [2, 4]])
    assert axes.get_xlim() == pytest.approx((-0.1, 2.1))
    assert axes.get_ylim() == pytest.approx((-3.35, 4.35))

    layer.set_visible(False)
    assert not first.get_visible()
    assert other.get_visible()
    annotate(image).rule("x", 0.5)
    layer.update(image)
    assert len(axes.artists) == 2
    assert axes.artists[0] is other
    assert first not in axes.artists
    replacement = axes.artists[-1]
    assert len(replacement.get_children()) == 2
    assert not replacement.get_visible()
    layer.set_visible(True)
    assert replacement.get_visible()

    invalid = image.copy()
    invalid.attrs[ATTR_NAME] = "invalid metadata"
    with pytest.raises(AnnotationError):
        layer.update(invalid)
    assert replacement in axes.artists

    layer.remove()
    layer.remove()
    assert list(axes.artists) == [other]
    other_layer.remove()
    assert len(axes.artists) == 0
    assert unrelated in axes.texts
    assert data in axes.lines


def test_update_and_remove_after_external_axes_clear(axes, image):
    annotate(image).rule("x", 2)
    layer = render_annotations(axes, image)
    first = axes.artists[0]
    axes.clear()
    layer.update(image)
    assert len(axes.artists) == 1
    assert axes.artists[0] is not first
    axes.clear()
    layer.remove()
    assert len(axes.artists) == 0


def test_datetime_alignment_with_native_axis_units(axes):
    time = np.array(["2025-01-01", "2025-01-02", "2025-01-03"], dtype="datetime64[D]")
    series = xr.DataArray([1, 2, 3], dims="time", coords={"time": time})
    dataset = series.to_dataset(name="signal")
    (data,) = axes.plot(time, series)
    converter = axes.xaxis.get_converter()
    units = axes.xaxis.units
    annotate(dataset, variable="signal").rule("time", "2025-01-01T22:00:00-02:00")
    layer = render_annotations(axes, dataset, variable="signal")

    assert layer.skipped == ()
    (rule,) = axes.artists[0].get_children()
    assert rule.get_xdata() == (data.get_xdata(orig=False)[1],) * 2
    assert rule.get_xdata()[0] == dates.date2num(time[1])
    assert axes.xaxis.get_converter() is converter
    assert axes.xaxis.units is units


def test_duration_alignment_and_explicit_conversion(axes):
    time = np.array([100, 200, 300], dtype="timedelta64[ms]")
    series = xr.DataArray([1, 2, 3], dims="duration", coords={"duration": time})
    (data,) = axes.plot(series.duration.values, series)
    annotate(series).rule("duration", 0.2)
    layer = render_annotations(axes, series)

    assert layer.skipped == ()
    (rule,) = axes.artists[0].get_children()
    assert rule.get_xdata()[0] == pytest.approx(data.get_xdata(orig=False)[1])
    layer.remove()

    axes.clear()
    (data,) = axes.plot(time / np.timedelta64(1, "s"), series)
    layer = render_annotations(axes, series, x=AxisBinding("duration", float))
    assert layer.skipped == ()
    (rule,) = axes.artists[0].get_children()
    assert rule.get_xdata()[0] == pytest.approx(data.get_xdata(orig=False)[1])


def test_nonpositive_log_values_and_categorical_axes_are_reported(axes, image):
    (
        annotate(image)
        .rule("x", 0, id="outside-log-domain")
        .point(("x", "y"), (1, 2), id="numeric-point")
        .rule("y", 3, id="valid")
    )
    axes.set_xscale("log")
    layer = render_annotations(axes, image)
    assert len(layer.skipped) == 1
    assert layer.skipped[0].id == "outside-log-domain"
    assert "log" in layer.skipped[0].reason
    assert len(axes.artists[0].get_children()) == 2
    layer.remove()

    axes.clear()
    axes.plot(["a", "b"], [2, 4])
    layer = render_annotations(axes, image)
    assert [issue.id for issue in layer.skipped] == [
        "outside-log-domain",
        "numeric-point",
    ]
    assert all("categorical" in issue.reason for issue in layer.skipped)
    assert len(axes.artists[0].get_children()) == 1


@pytest.mark.parametrize("rasterization", ["artist", "zorder"])
def test_exports_keep_annotations_vector_over_rasterized_data(
    axes, image, rasterization
):
    axes.set_axis_off()
    data = axes.scatter([1, 2, 3], [1, 2, 3], c="black", s=200)
    if rasterization == "artist":
        data.set_rasterized(True)
    else:
        axes.set_rasterization_zorder(20)
    axes.set(xlim=(0, 4), ylim=(0, 4))
    (
        annotate(image)
        .rule(
            "x",
            2,
            stroke_color="#FF0000",
            label="Vector label",
            label_style={"color": "#0000FF"},
        )
        .point(("x", "y"), (2, 2), fill_color="#00FF00")
    )
    assert render_annotations(axes, image).skipped == ()

    svg, pdf = BytesIO(), BytesIO()
    with mpl.rc_context(
        {"svg.fonttype": "none", "pdf.fonttype": 42, "pdf.compression": 0}
    ):
        axes.figure.savefig(svg, format="svg")
        axes.figure.savefig(pdf, format="pdf")

    root = ElementTree.fromstring(svg.getvalue())
    elements = list(root.iter())
    image_index = next(
        i for i, element in enumerate(elements) if element.tag.endswith("}image")
    )
    path_index = next(
        i
        for i, element in enumerate(elements)
        if element.tag.endswith("}path")
        and "stroke: #ff0000" in element.get("style", "")
    )
    marker_index = next(
        i
        for i, element in enumerate(elements)
        if element.tag.endswith("}path") and "fill: #00ff00" in element.get("style", "")
    )
    text_index = next(
        i for i, element in enumerate(elements) if element.text == "Vector label"
    )
    assert image_index < path_index < marker_index < text_index
    assert elements[text_index].tag.endswith("}text")

    contents = pdf.getvalue()
    assert b"/Subtype /Image" in contents
    assert re.search(
        rb"/I\d+ Do\s+Q\s+.*?1 0 0 RG.*? m\s+[^\n]+ l\s+\s*S\b", contents, re.DOTALL
    )
    assert re.search(rb"0 1 0 rg.*? m\s+[^\n]+ c\s+.*?\nB\b", contents, re.DOTALL)
    assert re.search(rb"0 0 1 rg.*?BT.*?(?:Tj|TJ).*?ET", contents, re.DOTALL)
