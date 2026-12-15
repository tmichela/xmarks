"""Resolve xmarks metadata in the coordinate plane of an existing plot."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Literal

import numpy as np
import xarray as xr

from .._frames import resolve_frame
from .._validation import (
    AnnotationError,
    _axis_kind,
    _coordinate_value,
    _polygon_has_area,
    _timestamp,
    target,
)
from ..api import XarrayObject, get_annotations

BackendScalar = int | float | Fraction | np.datetime64
Encoder = Callable[[int, BackendScalar, str, np.dtype], float]
Point = tuple[float, float]
_EPOCH = date(1970, 1, 1).toordinal() * 86400
# From this magnitude onward, binary64 cannot distinguish half-integer positions.
_SUBUNIT_LIMIT = 2**52
_ACCENT = "#0072B2"
_POSITION_FIELDS = {
    "point": ("at",),
    "text": ("at",),
    "segment": ("start", "end"),
    "arrow": ("start", "end"),
}
_LABEL_DIRECTIONS = {
    "top": (0, 1),
    "bottom": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
    "top-left": (-1, 1),
    "top-right": (1, 1),
    "bottom-left": (-1, -1),
    "bottom-right": (1, -1),
}


@dataclass(frozen=True)
class AxisBinding:
    """Bind a coordinate reference to a plotted axis with an optional conversion.

    The converter receives numbers, durations in seconds, or UTC datetime64
    scalars and returns a finite number in plotted units or a datetime scalar.
    Derived positions can be exact fractions when float addition loses an offset.
    """

    reference: str
    convert: Callable[[BackendScalar], BackendScalar | date] | None = None

    def __post_init__(self):
        if not isinstance(self.reference, str) or not self.reference:
            raise AnnotationError("axis reference must be a nonempty string")
        if self.convert is not None and not callable(self.convert):
            raise TypeError("axis conversion must be callable")


@dataclass(frozen=True)
class SkippedAnnotation:
    """An annotation that is valid in storage but incompatible with this plot."""

    index: int
    type: str
    id: str | None
    reason: str


@dataclass(frozen=True)
class ResolvedLabel:
    text: str
    anchor: tuple[float | None, float | None]
    color: str
    font_size: float
    offset: tuple[float, float]
    horizontal: Literal["left", "center", "right"]
    vertical: Literal["top", "center", "bottom"]
    frame_edge: Literal["start", "end"] | None


@dataclass(frozen=True)
class ResolvedAnnotation:
    kind: str
    axis: int | None
    values: tuple[float, ...]
    points: tuple[Point, ...]
    style: dict
    label: ResolvedLabel | None


class AnnotationLayer:
    """The annotation models or artists attached by one renderer call."""

    def __init__(self, build, replace, set_visible):
        self._build = build
        self._replace = replace
        self._set_visible = set_visible
        self._owned = ()
        self._visible = True
        self._skipped: tuple[SkippedAnnotation, ...] = ()

    @property
    def skipped(self) -> tuple[SkippedAnnotation, ...]:
        """Diagnostics from the most recent successful render or update."""
        return self._skipped

    def remove(self) -> None:
        """Detach this layer's models or artists."""
        if self._owned:
            self._replace(self._owned, ())
            self._owned = ()

    def update(self, obj: XarrayObject) -> None:
        """Replace the layer using the latest metadata from obj."""
        owned, skipped = self._build(obj)
        if not self._visible:
            self._set_visible(owned, False)
        self._replace(self._owned, owned)
        self._owned = owned
        self._skipped = skipped

    def set_visible(self, visible: bool) -> None:
        """Show or hide the layer, including across updates."""
        self._set_visible(self._owned, bool(visible))
        self._visible = bool(visible)


def _binding(value: str | AxisBinding | None) -> AxisBinding | None:
    if value is None or isinstance(value, AxisBinding):
        return value
    if isinstance(value, str):
        return AxisBinding(value)
    raise TypeError("axis binding must be a reference string or AxisBinding")


def _resolve_axes(da, explicit, inferred):
    axes = list(explicit)
    used = {b.reference for b in axes if b is not None}
    if axes[0] is not None and axes[1] is not None and len(used) == 1:
        raise AnnotationError("x and y must reference distinct coordinates")
    if inferred is not None:
        # A plotting integration can report that one or both axes have no
        # single coordinate. Only an explicit binding can resolve those axes.
        if not used and inferred[0] and inferred[0] == inferred[1]:
            raise AnnotationError("plot axes share a coordinate name; provide distinct x= and y= references")
        for i, reference in enumerate(inferred):
            if axes[i] is None and reference and reference not in used:
                axes[i] = AxisBinding(reference)
                used.add(reference)
        return axes

    defaults = ()
    if da.ndim == 1:
        defaults = (da.dims[0], "$value")
    elif da.ndim == 2:
        defaults = da.dims[::-1]
    for i, reference in enumerate(defaults):
        if axes[i] is not None:
            continue
        if reference in used:
            reference = defaults[1 - i]
        if isinstance(reference, str) and reference and reference not in used:
            axes[i] = AxisBinding(reference)
            used.add(reference)
    if any(a is None for a in axes):
        raise AnnotationError(
            f"cannot resolve displayed axes for dimensions {da.dims!r}; "
            "provide distinct x= and y= coordinate references"
        )
    return axes


def _instant(seconds: Fraction) -> np.datetime64:
    ticks = math.floor(seconds * 10**9)
    if -(2**63) < ticks < 2**63:
        return np.datetime64(ticks, "ns")
    return np.datetime64(math.floor(seconds * 10**6), "us")


def _checked_value(value, kind, reference):
    if kind == "datetime":
        if not isinstance(value, str):
            raise AnnotationError(f"coordinate {reference!r} requires an RFC 3339 timestamp")
        return _timestamp(value) - _EPOCH
    if isinstance(value, str):
        raise AnnotationError(f"coordinate {reference!r} requires a numeric position")
    if kind == "duration" and isinstance(value, float):
        # Use the stored decimal seconds for midpoint arithmetic and backend quantization.
        return Fraction(str(value))
    return value


def _axis_encoder(da, binding, axis, encode, *, ellipse=False):
    reference = binding.reference
    kind = _axis_kind(da, reference)
    if ellipse and kind != "numeric":
        raise AnnotationError("ellipses require two numeric coordinate axes")
    if reference == "$value":
        dtype = da.dtype
    elif reference in da.coords:
        dtype = da.coords[reference].dtype
    else:
        dtype = np.dtype(int)

    def convert(value):
        coordinate = _instant(value) if kind == "datetime" else value
        output_kind = kind
        if binding.convert is not None:
            try:
                if kind == "duration" and isinstance(coordinate, Fraction):
                    coordinate = float(coordinate)
                try:
                    coordinate = binding.convert(coordinate)
                except TypeError:
                    if not (ellipse and isinstance(coordinate, Fraction)):
                        raise
                    # Float-only converters such as np.log can use the rounded sample.
                    coordinate = binding.convert(float(coordinate))
            except Exception as exc:
                raise AnnotationError(f"conversion for {reference!r} failed: {exc}") from exc
            if isinstance(coordinate, (date, np.datetime64)):
                normalized = _coordinate_value(coordinate, reference, None)
                coordinate = _instant(_timestamp(normalized) - _EPOCH)
                output_kind = "datetime"
            elif (isinstance(coordinate, (int, float, Fraction, np.integer, np.floating))
                  and not isinstance(coordinate, (bool, np.bool_, np.timedelta64))):
                output_kind = "numeric"
            else:
                raise AnnotationError(f"conversion for {reference!r} must return a number or datetime")
        if output_kind != "datetime" and not math.isfinite(coordinate):
            raise AnnotationError(f"coordinate {reference!r} is not finite")
        result = float(encode(axis, coordinate, output_kind, dtype))
        if not math.isfinite(result):
            raise AnnotationError(f"coordinate {reference!r} is not representable on the plot")
        return result

    return kind, convert


def _band_midpoint(lo, hi, kind):
    midpoint = (Fraction(lo) + Fraction(hi)) / 2
    if isinstance(lo, int) and isinstance(hi, int):
        if midpoint.denominator == 1:
            return midpoint.numerator
        if abs(midpoint) >= _SUBUNIT_LIMIT:
            return midpoint
    return float(midpoint) if kind == "numeric" else midpoint


def _offset(center, delta):
    if not isinstance(center, int):
        return center + delta
    if abs(center) < _SUBUNIT_LIMIT:
        position = center + delta
        if position - center == delta:
            return position
    # A binding can subtract the integer origin before rounding to plot units.
    return center + Fraction(delta)


def _ellipse(a):
    angle = math.radians(a.get("angle_deg", 0) % 360)
    c, s = math.cos(angle), math.sin(angle)
    u, v = a["center"]
    r, q = a["radii"]
    for i in range(128):
        t = math.tau * i / 128
        p, w = r * math.cos(t), q * math.sin(t)
        yield _offset(u, p * c - w * s), _offset(v, p * s + w * c)


def _styles(a, anchor, axis):
    kind = a["type"]
    style = {
        "stroke_color": _ACCENT, "stroke_width": 1.5,
        "stroke_dash": "solid", "stroke_opacity": 1,
        "fill_opacity": 0.15 if kind == "band" else float(kind == "point"),
        "marker": "circle", "size": 8, "head_size": 10,
        **a.get("style", {}),
    }
    style.setdefault("fill_color", style["stroke_color"])
    if "label" not in a:
        return style, None
    label_style = a.get("label_style", {})
    frame_edge = None
    gap = 4
    if axis is not None:
        frame_edge = label_style.get("frame_edge", "end")
        inward = 1 if frame_edge == "start" else -1
        side = -1 if label_style.get("side") == "negative" else 1
        dx, dy = (side, inward) if axis == 0 else (inward, side)
    else:
        dx, dy = _LABEL_DIRECTIONS[label_style.get("position", "top-right")]
        if kind == "point":
            gap += style["size"] / 2
        elif kind == "text" and "position" not in label_style:
            gap = 0

    return style, ResolvedLabel(
        a["label"], anchor,
        label_style.get("color", "#222222" if kind == "text" else style["stroke_color"]),
        label_style.get("font_size", 12),
        tuple(label_style.get("offset", (gap * dx, gap * dy))),
        {-1: "right", 0: "center", 1: "left"}[dx],
        {-1: "top", 0: "center", 1: "bottom"}[dy],
        frame_edge,
    )


def _resolve(a, da, bindings, encode):
    kind = a["type"]
    indices = {b.reference: i for i, b in enumerate(bindings) if b is not None}
    references = (a["coord"],) if kind in {"rule", "band"} else a["coords"]
    for ref in references:
        if ref not in indices:
            raise AnnotationError(f"coordinate {ref!r} is not displayed")
    coordinate_axes = [indices[ref] for ref in references]
    converters = [_axis_encoder(da, bindings[i], i, encode, ellipse=kind == "ellipse")
                  for i in coordinate_axes]

    def position(raw):
        values = tuple(convert(_checked_value(value, k, ref))
                       for value, (k, convert), ref in zip(raw, converters, references, strict=True))
        return values if coordinate_axes[0] == 0 else values[::-1]

    axis = None
    values = ()
    points = ()
    if kind in {"rule", "band"}:
        axis = coordinate_axes[0]
        k, convert = converters[0]
        ref = references[0]
        if kind == "rule":
            location = convert(_checked_value(a["value"], k, ref))
            values = (location,)
        else:
            lo, hi = (_checked_value(v, k, ref) for v in a["range"])
            values = tuple(sorted((convert(lo), convert(hi))))
            if values[0] == values[1]:
                raise AnnotationError("band bounds collapse in plotted coordinates")
            if "label" in a:
                location = convert(_band_midpoint(lo, hi, k))
            else:
                location = values[0]
        anchor = (location, None) if axis == 0 else (None, location)
    elif kind == "ellipse":
        points = tuple(map(position, _ellipse(a)))
        anchor = position(a["center"]) if "label" in a else points[0]
    elif kind == "rectangle":
        lower, upper = map(position, a["bounds"])
        if any(lo == hi for lo, hi in zip(lower, upper, strict=True)):
            raise AnnotationError("rectangle bounds collapse in plotted coordinates")
        points = (tuple(map(min, lower, upper)), tuple(map(max, lower, upper)))
        anchor = upper
    else:
        raw = (a[field] for field in _POSITION_FIELDS[kind]) if kind in _POSITION_FIELDS else a["vertices"]
        points = tuple(map(position, raw))
        if kind in {"arrow", "segment"} and points[0] == points[-1]:
            raise AnnotationError(f"{kind} endpoints collapse in plotted coordinates")
        if kind == "polyline" and len(set(points)) < 2:
            raise AnnotationError("polyline vertices collapse in plotted coordinates")
        anchor = points[0] if kind == "polygon" else points[-1]
    if kind in {"polygon", "ellipse"} and not _polygon_has_area([(Fraction(x), Fraction(y)) for x, y in points]):
        raise AnnotationError(f"{kind} has zero area in plotted coordinates")
    style, label = _styles(a, anchor, axis)
    return ResolvedAnnotation(kind, axis, values, points, style, label)


def create_layer(
    obj: XarrayObject, *, variable: str | None, x, y, inferred_axes,
    make_encoder: Callable[[], Encoder], build: Callable[[tuple[ResolvedAnnotation, ...]], tuple],
    replace: Callable[[tuple, tuple], None], set_visible: Callable[[tuple, bool], None],
) -> AnnotationLayer:
    """Prepare a document and connect its lifecycle to a native plot."""
    target(obj, variable)
    explicit = (_binding(x), _binding(y))

    def prepare(new_obj):
        da = target(new_obj, variable if isinstance(new_obj, xr.Dataset) else None)
        annotations = get_annotations(da)["annotations"]
        resolved: list[ResolvedAnnotation] = []
        skipped: list[SkippedAnnotation] = []
        axes = None
        for i, annotation, reason in resolve_frame(da, annotations):
            if reason is None:
                if axes is None:
                    axes = _resolve_axes(da, explicit, inferred_axes), make_encoder()
                try:
                    resolved.append(_resolve(annotation, da, *axes))
                    continue
                except (AnnotationError, OverflowError) as exc:
                    reason = str(exc)
            skipped.append(SkippedAnnotation(i, annotation["type"], annotation.get("id"), reason))
        return build(tuple(resolved)), tuple(skipped)

    layer = AnnotationLayer(prepare, replace, set_visible)
    layer.update(obj)
    return layer
