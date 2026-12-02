"""Draw xmarks annotations on an existing Matplotlib Axes."""

from __future__ import annotations

from math import inf, isfinite, nextafter

import numpy as np
from matplotlib import dates
from matplotlib.artist import Artist, allow_rasterization
from matplotlib.axes import Axes
from matplotlib.category import StrCategoryConverter, UnitData
from matplotlib.colors import to_rgba
from matplotlib.lines import Line2D
from matplotlib.markers import MarkerStyle
from matplotlib.patches import FancyArrowPatch, PathPatch, Polygon
from matplotlib.text import Text
from matplotlib.transforms import Affine2D, ScaledTranslation

from .. import AnnotationError
from .._validation import _SECONDS_PER_TICK
from ..api import XarrayObject
from . import _common
from ._common import AnnotationLayer, AxisBinding

_PX_TO_PT = 0.75
_MARKERS = {
    "circle": "o",
    "square": "s",
    "triangle": "^",
    "diamond": "D",
    "cross": "+",
}


class _AnnotationArtist(Artist):
    """Keep annotation children outside the Axes' data limit calculations."""

    def __init__(self, children: tuple[Artist, ...]):
        super().__init__()
        self._children = children

    def get_children(self) -> list[Artist]:
        return list(self._children)

    @allow_rasterization
    def draw(self, renderer):
        if self.get_visible():
            renderer.open_group("xmarks", gid=self.get_gid())
            try:
                for child in self._children:
                    child.draw(renderer)
            finally:
                renderer.close_group("xmarks")
        self.stale = False


def _encode(
    axes: Axes,
    axis: int,
    value: _common.BackendScalar,
    kind: str,
    dtype: np.dtype,
) -> float:
    native_axis = axes.xaxis if axis == 0 else axes.yaxis
    converter = native_axis.get_converter()
    if isinstance(converter, StrCategoryConverter) or isinstance(
        native_axis.units, UnitData
    ):
        raise AnnotationError("Matplotlib categorical axes are unsupported")

    try:
        if kind == "datetime":
            if converter is None:
                value = dates.date2num(value)
            else:
                value = native_axis.convert_units(value)
        elif kind == "duration":
            # Matplotlib plots bare NumPy timedeltas as counts in their dtype unit.
            unit, step = np.datetime_data(dtype)
            value = value / float(_SECONDS_PER_TICK[unit] * step)
        encoded = float(value)
    except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
        raise AnnotationError(
            "coordinate cannot be represented in Matplotlib axis units"
        ) from exc

    if not isfinite(encoded):
        raise AnnotationError("Matplotlib coordinates must be finite")
    scale = native_axis.get_scale()
    if scale == "log" and encoded <= 0:
        raise AnnotationError("Matplotlib log axes require positive coordinates")
    if scale == "logit" and not 0 < encoded < 1:
        raise AnnotationError(
            "Matplotlib logit axes require coordinates between 0 and 1"
        )
    return encoded


def _geometry(axes: Axes, item: _common.ResolvedAnnotation) -> Artist:
    style = item.style
    stroke = to_rgba(style["stroke_color"], style["stroke_opacity"])
    linewidth = style["stroke_width"] * _PX_TO_PT
    linestyle = style["stroke_dash"] if linewidth else "none"
    transform = axes.transData
    points = item.points

    if item.kind in {"rule", "band"}:
        if item.axis == 0:
            transform = axes.get_xaxis_transform()
            points = tuple((value, edge) for value in item.values for edge in (0, 1))
        else:
            transform = axes.get_yaxis_transform()
            points = tuple((edge, value) for value in item.values for edge in (0, 1))
        if item.kind == "band":
            points = tuple(points[index] for index in (0, 1, 3, 2))

    if item.kind in {"rule", "segment", "polyline"}:
        x, y = zip(*points, strict=True)
        return Line2D(
            x,
            y,
            transform=transform,
            color=stroke,
            linewidth=linewidth,
            linestyle=linestyle,
            marker="none",
        )
    if item.kind == "arrow":
        return FancyArrowPatch(
            *points,
            transform=transform,
            arrowstyle="-|>,head_length=1,head_width=0.5",
            mutation_scale=style["head_size"] * _PX_TO_PT,
            shrinkA=0,
            shrinkB=0,
            edgecolor=stroke,
            facecolor=stroke if linewidth else "none",
            linewidth=linewidth,
            linestyle=linestyle,
        )

    fill = to_rgba(style["fill_color"], style["fill_opacity"])
    patch_style = {
        "facecolor": fill,
        "edgecolor": stroke,
        "linewidth": linewidth,
        "linestyle": linestyle,
    }
    if item.kind == "point":
        marker = MarkerStyle(_MARKERS[style["marker"]])
        size_inches = style["size"] * _PX_TO_PT / 72
        transform = (
            marker.get_transform()
            + Affine2D().scale(size_inches)
            + axes.figure.dpi_scale_trans
            + ScaledTranslation(*points[0], axes.transData)
        )
        return PathPatch(marker.get_path(), transform=transform, **patch_style)

    if item.kind == "rectangle":
        (left, bottom), (right, top) = points
        points = ((left, bottom), (left, top), (right, top), (right, bottom))
    return Polygon(points, transform=transform, **patch_style)


def _label(axes: Axes, label: _common.ResolvedLabel) -> Text:
    x, y = label.anchor
    transform = axes.transData
    horizontal, vertical = "left", "bottom"
    if x is None:
        x = 1
        horizontal = "right"
        transform = axes.get_yaxis_transform()
    elif y is None:
        y = 1
        vertical = "top"
        transform = axes.get_xaxis_transform()

    dx, dy = (offset * _PX_TO_PT / 72 for offset in label.offset)
    transform += ScaledTranslation(dx, dy, axes.figure.dpi_scale_trans)
    return Text(
        x,
        y,
        label.text,
        transform=transform,
        color=label.color,
        fontsize=label.font_size * _PX_TO_PT,
        ha=horizontal,
        va=vertical,
        usetex=False,
        parse_math=False,
    )


def _build(
    axes: Axes, resolved: tuple[_common.ResolvedAnnotation, ...]
) -> tuple[Artist, ...]:
    if not resolved:
        return ()
    geometries = tuple(
        _geometry(axes, item) for item in resolved if item.kind != "text"
    )
    labels = tuple(
        _label(axes, item.label) for item in resolved if item.label is not None
    )
    children = geometries + labels
    for artist in children:
        artist.axes = axes
        artist.set_figure(axes.figure)
        artist.set_clip_on(True)
        artist.set_clip_path(axes.patch)

    zorders = [
        artist.get_zorder()
        for artist in axes.get_children()
        if not isinstance(artist, _AnnotationArtist)
    ]
    cutoff = axes.get_rasterization_zorder()
    if cutoff is not None:
        zorders.append(cutoff)
    group = _AnnotationArtist(children)
    # Matplotlib can rasterize artists whose zorder equals its cutoff.
    group.set_zorder(max(10, nextafter(max(zorders), inf)))
    return (group,)


def _replace(axes: Axes, old: tuple[Artist, ...], new: tuple[Artist, ...]) -> None:
    for artist in new:
        axes.add_artist(artist)
    for artist in old:
        if artist in axes.artists:
            artist.remove()


def _set_visible(owned: tuple[Artist, ...], visible: bool) -> None:
    for artist in owned:
        artist.set_visible(visible)


def render_annotations(
    plot: Axes,
    obj: XarrayObject,
    *,
    variable: str | None = None,
    x: str | AxisBinding | None = None,
    y: str | AxisBinding | None = None,
) -> AnnotationLayer:
    """Render annotations on a Cartesian Axes and return their layer handle."""
    return _render_annotations(plot, obj, variable=variable, x=x, y=y)


def _render_annotations(
    plot: Axes,
    obj: XarrayObject,
    *,
    variable: str | None = None,
    x: str | AxisBinding | None = None,
    y: str | AxisBinding | None = None,
    inferred_axes: tuple[str | None, str | None] | None = None,
) -> AnnotationLayer:
    if not isinstance(plot, Axes) or plot.name != "rectilinear":
        raise AnnotationError("Matplotlib rendering requires a Cartesian Axes")

    def encode(
        axis: int, value: _common.BackendScalar, kind: str, dtype: np.dtype
    ) -> float:
        return _encode(plot, axis, value, kind, dtype)

    return _common.create_layer(
        obj,
        variable=variable,
        x=x,
        y=y,
        inferred_axes=inferred_axes,
        make_encoder=lambda: encode,
        build=lambda resolved: _build(plot, resolved),
        replace=lambda old, new: _replace(plot, old, new),
        set_visible=_set_visible,
    )
