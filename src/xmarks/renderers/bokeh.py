"""Draw xmarks annotations on an existing Bokeh plot."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
from bokeh.models import (
    Arrow,
    BoxAnnotation,
    CategoricalScale,
    ColumnDataSource,
    FactorRange,
    Glyph,
    GlyphRenderer,
    GMapPlot,
    Label,
    Line,
    LogScale,
    MultiPolygons,
    Node,
    OpenHead,
    PlainText,
    Plot,
    Renderer,
    Scatter,
    Segment,
    Span,
)
from bokeh.util.serialization import convert_datetime_type

from .. import AnnotationError
from ..api import XarrayObject
from . import _common
from ._common import AnnotationLayer, AxisBinding

__all__ = ["render_annotations"]

_LAYER_NAME = "xmarks-layer"


class CanvasLine(Line):
    """Line whose BokehJS view uses the active Canvas or SVG context."""

    __view_module__ = "xmarks"


class CanvasScatter(Scatter):
    """Scatter whose BokehJS view uses the active Canvas or SVG context."""

    __view_module__ = "xmarks"


def _scalar_time_axis(plot: Plot, axis: int, range_name: str, kind: str) -> bool:
    """Check the wire encoding of direct coordinate fields on the selected range."""
    coord = ("x", "y")[axis]
    if kind == "datetime":
        array_kind, scalar_types = "M", (np.datetime64, date)
    else:
        array_kind, scalar_types = "m", (np.timedelta64, timedelta)
    has_scalar_sequence = False
    for renderer in plot.renderers:
        if not isinstance(renderer, GlyphRenderer) or getattr(renderer, f"{coord}_range_name") != range_name:
            continue
        spec = getattr(renderer.glyph, coord, None)
        field = getattr(spec, "field", spec)
        if not isinstance(field, str) or not isinstance(renderer.data_source, ColumnDataSource):
            continue
        column = renderer.data_source.data.get(field)
        dtype_kind = getattr(getattr(column, "dtype", None), "kind", None)
        if dtype_kind == array_kind:
            # Use native ndarray precision on ranges with mixed encodings.
            return False
        if isinstance(column, (list, tuple)) or (isinstance(column, np.ndarray) and dtype_kind == "O"):
            # Bokeh also converts object arrays starting with a Python date to datetime64[us].
            if kind == "datetime" and dtype_kind == "O" and len(column) and isinstance(column[0], date):
                return False
            sample = next((v for v in column if v is not None), None)
            if isinstance(sample, scalar_types):
                has_scalar_sequence = True
    return has_scalar_sequence


def _encode(plot: Plot, axis: int, range_name: str, value: _common.BackendScalar, kind: str) -> float:
    if range_name == "default":
        scale, range_ = (plot.x_scale, plot.x_range) if axis == 0 else (plot.y_scale, plot.y_range)
    elif axis == 0:
        scale = plot.extra_x_scales.get(range_name, plot.x_scale)
        range_ = plot.extra_x_ranges.get(range_name, plot.x_range)
    else:
        scale = plot.extra_y_scales.get(range_name, plot.y_scale)
        range_ = plot.extra_y_ranges.get(range_name, plot.y_range)
    if isinstance(scale, CategoricalScale) or isinstance(range_, FactorRange):
        raise AnnotationError("Bokeh categorical axes are unsupported")
    if kind == "datetime":
        if _scalar_time_axis(plot, axis, range_name, kind):
            value = convert_datetime_type(value)
        else:
            value = value.astype("datetime64[us]").astype(np.int64) / 1000
    elif kind == "duration":
        microseconds = value * 1_000_000
        if microseconds.denominator != 1 and not _scalar_time_axis(plot, axis, range_name, kind):
            microseconds = math.floor(microseconds)
        value = microseconds / 1000
    if isinstance(scale, LogScale) and value <= 0:
        raise AnnotationError("Bokeh log axes require positive coordinates")
    return float(value)


def _glyph(model: Glyph, **columns) -> GlyphRenderer:
    return GlyphRenderer(glyph=model, data_source=ColumnDataSource(columns), level="annotation")


def _geometry(item: _common.ResolvedAnnotation) -> Renderer:
    style = item.style
    line = dict(
        line_color=style["stroke_color"] if style["stroke_width"] else None,
        line_width=style["stroke_width"],
        line_alpha=style["stroke_opacity"],
        line_dash=style["stroke_dash"],
    )
    fill = dict(fill_color=style["fill_color"], fill_alpha=style["fill_opacity"])
    if item.kind == "rule":
        return Span(location=item.values[0], dimension="height" if item.axis == 0 else "width", **line)
    if item.kind == "band":
        lo, hi = item.values
        bounds = dict(left=lo, right=hi) if item.axis == 0 else dict(bottom=lo, top=hi)
        return BoxAnnotation(**bounds, **line, **fill)
    if item.kind == "rectangle":
        (left, bottom), (right, top) = item.points
        return BoxAnnotation(left=left, right=right, bottom=bottom, top=top, **line, **fill)

    xs, ys = zip(*item.points, strict=True)
    if item.kind in {"ellipse", "polygon"}:
        # This glyph honors named scales and paints inline on Canvas and SVG.
        # Each column holds one row containing one polygon with one exterior ring.
        glyph = MultiPolygons(xs="xs", ys="ys", **line, **fill)
        return _glyph(glyph, xs=[[[xs]]], ys=[[[ys]]])
    if item.kind == "polyline":
        return _glyph(CanvasLine(x="x", y="y", **line), x=xs, y=ys)
    if item.kind == "point":
        glyph = CanvasScatter(x="x", y="y", marker=style["marker"], size=style["size"], **line, **fill)
        return _glyph(glyph, x=xs, y=ys)
    if item.kind == "segment":
        return _glyph(Segment(x0="x0", y0="y0", x1="x1", y1="y1", **line),
                      x0=[xs[0]], y0=[ys[0]], x1=[xs[1]], y1=[ys[1]])
    return Arrow(
        x_start=xs[0], y_start=ys[0], x_end=xs[1], y_end=ys[1],
        end=OpenHead(size=style["head_size"], **line), **line,
    )


def _label(label: _common.ResolvedLabel) -> Label:
    x, y = label.anchor
    return Label(
        x=Node.frame.right if x is None else x,
        y=Node.frame.top if y is None else y,
        x_offset=label.offset[0], y_offset=label.offset[1],
        text=PlainText(text=label.text), text_color=label.color, text_font_size=f"{label.font_size}px",
        text_align="right" if x is None else "left",
        text_baseline="top" if y is None else "bottom",
    )


def _build(resolved: tuple[_common.ResolvedAnnotation, ...], range_names: tuple[str, str]) -> tuple[Span, ...]:
    if not resolved:
        return ()
    geometry = [_geometry(item) for item in resolved if item.kind != "text"]
    labels = [_label(item.label) for item in resolved if item.label is not None]
    children = [*geometry, *labels]
    for child in children:
        child.x_range_name, child.y_range_name = range_names
    # Span is excluded from Bokeh's autorange pass. Its children paint in order.
    return (Span(name=_LAYER_NAME, location=None, level="annotation", renderers=children),)


def _replace(plot: Plot, old: tuple[Renderer, ...], new: tuple[Renderer, ...]) -> None:
    if not old and not new:
        return
    renderers = list(plot.renderers)
    if old and old[0] in renderers:
        index = renderers.index(old[0])
        renderers[index:index + 1] = new
    else:
        renderers.extend(new)
    plot.renderers = renderers


def _set_visible(owned: tuple[Span, ...], visible: bool) -> None:
    # BokehJS must visit the children on first paint for the document to reach idle.
    for owner in owned:
        for child in owner.renderers:
            child.visible = visible


def render_annotations(
    plot: Plot, obj: XarrayObject, *, variable: str | None = None,
    x: str | AxisBinding | None = None, y: str | AxisBinding | None = None,
) -> AnnotationLayer:
    """Render annotations on a Cartesian Bokeh plot and return their layer handle."""
    return _render_annotations(plot, obj, variable=variable, x=x, y=y)


def _render_annotations(
    plot: Plot, obj: XarrayObject, *, variable: str | None = None,
    x: str | AxisBinding | None = None, y: str | AxisBinding | None = None,
    inferred_axes: tuple[str | None, str | None] = (None, None),
    range_names: tuple[str, str] = ("default", "default"),
) -> AnnotationLayer:
    if not isinstance(plot, Plot) or isinstance(plot, GMapPlot):
        raise AnnotationError("Bokeh rendering requires a Cartesian plot")

    def encode(axis: int, value: _common.BackendScalar, kind: str, _dtype: np.dtype) -> float:
        return _encode(plot, axis, range_names[axis], value, kind)

    return _common.create_layer(
        obj, variable=variable, x=x, y=y, inferred_axes=inferred_axes, encode=encode,
        build=lambda resolved: _build(resolved, range_names),
        replace=lambda old, new: _replace(plot, old, new), set_visible=_set_visible,
    )
