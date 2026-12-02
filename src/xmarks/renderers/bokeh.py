"""Draw xmarks annotations on an existing Bokeh plot."""

from __future__ import annotations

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
    Node,
    OpenHead,
    PlainText,
    Plot,
    PolyAnnotation,
    Renderer,
    Scatter,
    Segment,
    Span,
)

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


def _encode(plot: Plot, axis: int, value: _common.Scalar, kind: str) -> float:
    scale, range_ = (plot.x_scale, plot.x_range) if axis == 0 else (plot.y_scale, plot.y_range)
    if isinstance(scale, CategoricalScale) or isinstance(range_, FactorRange):
        raise AnnotationError("Bokeh categorical axes are unsupported")
    if kind == "datetime":
        # Bokeh serializes datetime arrays at microsecond resolution in epoch milliseconds.
        value = value.astype("datetime64[us]").astype(np.int64) / 1000
    elif kind == "duration":
        value *= 1000  # Bokeh's native duration unit is milliseconds.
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
        return PolyAnnotation(xs=xs, ys=ys, **line, **fill)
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


def _build(resolved: tuple[_common.ResolvedAnnotation, ...]) -> tuple[Renderer, ...]:
    if not resolved:
        return ()
    geometry = [_geometry(item) for item in resolved if item.kind != "text"]
    labels = [_label(item.label) for item in resolved if item.label is not None]
    # Span is excluded from Bokeh's autorange pass. Its children paint in order.
    return (Span(name=_LAYER_NAME, location=None, level="annotation", renderers=[*geometry, *labels]),)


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


def _set_visible(owned: tuple[Renderer, ...], visible: bool) -> None:
    for renderer in owned:
        renderer.visible = visible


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
) -> AnnotationLayer:
    if not isinstance(plot, Plot) or isinstance(plot, GMapPlot):
        raise AnnotationError("Bokeh rendering requires a Cartesian plot")

    def encode(axis: int, value: _common.Scalar, kind: str, _dtype: np.dtype) -> float:
        return _encode(plot, axis, value, kind)

    return _common.create_layer(
        obj, variable=variable, x=x, y=y, inferred_axes=inferred_axes, encode=encode,
        build=_build, replace=lambda old, new: _replace(plot, old, new), set_visible=_set_visible,
    )
