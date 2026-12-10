"""Draw xmarks annotations on an existing Bokeh plot."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import cache

import numpy as np
from bokeh.models import (
    Arrow,
    BoxAnnotation,
    CategoricalScale,
    ColumnDataSource,
    CustomJS,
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
from bokeh.util.dependencies import uses_pandas
from bokeh.util.serialization import convert_datetime_array, convert_datetime_type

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


def _time_encoding(plot: Plot, axis: int, range_name: str, kind: str) -> str:
    """Check the wire encoding of direct coordinate fields on the selected range."""
    coord = ("x", "y")[axis]
    if kind == "datetime":
        array_kind, scalar_types = "M", (np.datetime64, date)
    else:
        array_kind, scalar_types = "m", (np.timedelta64, timedelta)
    has_scalar_sequence = False
    has_array = False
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
            has_array = True
            continue
        if isinstance(column, (list, tuple)) or (isinstance(column, np.ndarray) and dtype_kind == "O"):
            # Bokeh tries to cast an object array to dates before encoding its
            # individual scalars. A heterogeneous column can fail that cast.
            if kind == "datetime" and dtype_kind == "O" and convert_datetime_array(column).dtype.kind != "O":
                has_array = True
                continue
            # Bokeh drops offsets on Python datetime scalars. Its separate
            # pandas Timestamp encoder preserves the instant.
            if kind == "datetime" and any(
                isinstance(v, datetime) and v.tzinfo is not None and v.utcoffset() and not uses_pandas(v)
                for v in column
            ):
                return "wall_time"
            sample = next((v for v in column if v is not None), None)
            if isinstance(sample, scalar_types):
                has_scalar_sequence = True
    return "scalar" if has_scalar_sequence and not has_array else "array"


def _make_encoder(plot: Plot, range_names: tuple[str, str]) -> _common.Encoder:
    # Inspect potentially mixed columns once per axis and layer update.
    @cache
    def time_encoding(axis: int, kind: str) -> str:
        return _time_encoding(plot, axis, range_names[axis], kind)

    def encode(axis: int, value: _common.BackendScalar, kind: str, _dtype: np.dtype) -> float:
        range_name = range_names[axis]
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
            encoding = time_encoding(axis, kind)
            if encoding == "wall_time":
                raise AnnotationError(
                    "Bokeh retains wall time in Python datetime sequences. Normalize the glyph column to UTC."
                )
            if encoding == "scalar":
                value = convert_datetime_type(value)
            else:
                value = value.astype("datetime64[us]").astype(np.int64) / 1000
        elif kind == "duration":
            microseconds = value * 1_000_000
            if microseconds.denominator != 1 and time_encoding(axis, kind) == "array":
                microseconds = math.floor(microseconds)
            value = microseconds / 1000
        if isinstance(scale, LogScale) and value <= 0:
            raise AnnotationError("Bokeh log axes require positive coordinates")
        return float(value)

    return encode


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
    if x is None:
        x = Node.frame.left if label.frame_edge == "start" else Node.frame.right
    elif y is None:
        y = Node.frame.bottom if label.frame_edge == "start" else Node.frame.top
    return Label(
        x=x, y=y,
        x_offset=label.offset[0], y_offset=label.offset[1],
        text=PlainText(text=label.text), text_color=label.color,
        text_font_size=f"{Decimal(str(label.font_size)):f}px",
        text_align=label.horizontal,
        text_baseline="middle" if label.vertical == "center" else label.vertical,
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
    inferred_axes: tuple[str | None, str | None] | None = None,
    range_names: tuple[str, str] = ("default", "default"),
    visible_with: GlyphRenderer | None = None,
) -> AnnotationLayer:
    if not isinstance(plot, Plot) or isinstance(plot, GMapPlot):
        raise AnnotationError("Bokeh rendering requires a Cartesian plot")

    # A standalone legend toggles its curve entirely in BokehJS.
    callback = None if visible_with is None else CustomJS(
        code="for (const child of children) child.visible = cb_obj.visible",
    )

    def replace(old, new):
        _replace(plot, old, new)
        if callback is None:
            return
        callback.args = {"children": new[0].renderers if new else []}
        if new and not old:
            visible_with.js_on_change("visible", callback)
        elif old and not new:
            callbacks = visible_with.js_property_callbacks
            remaining = [c for c in callbacks.get("change:visible", []) if c is not callback]
            callbacks["change:visible"] = remaining

    return _common.create_layer(
        obj, variable=variable, x=x, y=y, inferred_axes=inferred_axes,
        make_encoder=lambda: _make_encoder(plot, range_names),
        build=lambda resolved: _build(resolved, range_names),
        replace=replace, set_visible=_set_visible,
    )
