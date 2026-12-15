"""Public API for storing plot annotation metadata on xarray objects."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

import xarray as xr

from ._frames import resolve_frame
from ._validation import (
    ATTR_NAME,
    VERSION,
    AnnotationError,
    _selector_inputs,
    _selector_key,
    decode,
    normalize,
    target,
    validated,
)

XarrayObject = xr.DataArray | xr.Dataset


def track(name: str) -> dict[str, str]:
    """Reference an xarray coordinate that supplies one geometry scalar per frame."""
    if not isinstance(name, str) or not name or name == "$value":
        raise AnnotationError("track requires a nonempty coordinate name other than '$value'")
    return {"track": name}


def resolve_annotations(obj: XarrayObject, *, variable: str | None = None) -> dict:
    """Return a detached, concrete document for the selected xarray frame.

    Missing track samples hide a mark. Unresolved coordinates and invalid
    tracked geometry raise AnnotationError. Use get_annotations for editing.
    """
    da = target(obj, variable)
    doc = get_annotations(da)
    resolved = []
    for index, mark, reason in resolve_frame(da, doc["annotations"]):
        if reason is not None:
            raise AnnotationError(f"/annotations/{index}: {reason}")
        resolved.append(mark)
    return {"version": VERSION, "annotations": resolved}


def get_annotations(obj: XarrayObject, *, variable: str | None = None, validate_coords: bool = False) -> dict:
    """Read a detached v1 document; absent metadata returns an empty document.

    Structural and geometry validation always run. Coordinate checking is
    optional on read because slicing may remove a coordinate used by an annotation.
    """
    da = target(obj, variable)
    if ATTR_NAME not in da.attrs:
        return {"version": VERSION, "annotations": []}
    return validated(decode(da.attrs[ATTR_NAME]), da if validate_coords else None)


def validate_annotations(document: Mapping, obj: XarrayObject | None = None, *, variable: str | None = None) -> None:
    """Validate a document; optionally check coordinate existence and dtypes."""
    if obj is None and variable is not None:
        raise AnnotationError("variable requires an xarray Dataset")
    validated(document, target(obj, variable) if obj is not None else None)


def set_annotations(obj: XarrayObject, document: Mapping, *, variable: str | None = None) -> None:
    """Replace metadata in place, only after full validation succeeds."""
    da = target(obj, variable)
    doc = validated(document, da)
    # ASCII escaping preserves Unicode labels even in NetCDF3 attributes.
    da.attrs[ATTR_NAME] = json.dumps(doc, allow_nan=False, separators=(",", ":"), ensure_ascii=True)


def clear_annotations(obj: XarrayObject, *, variable: str | None = None) -> None:
    """Remove the metadata attribute, including malformed existing metadata."""
    target(obj, variable).attrs.pop(ATTR_NAME, None)


class Annotator:
    """Fluent, in-place builder; all operations return this builder.

    Each call commits a fully validated document. It never mutates array values,
    dimensions, coordinates or any other attributes.
    """

    def __init__(self, obj: XarrayObject, *, variable: str | None = None):
        self._obj = obj
        self._variable = variable
        target(obj, variable)

    @property
    def document(self) -> dict:
        """Detached annotation document."""
        return get_annotations(self._obj, variable=self._variable)

    def extend(self, annotations: Sequence[Mapping]) -> Annotator:
        """Append several raw annotation objects in a single atomic write."""
        doc = self.document
        doc["annotations"].extend(annotations)
        set_annotations(self._obj, doc, variable=self._variable)
        return self

    def add(self, annotation: Mapping) -> Annotator:
        """Append a raw annotation object."""
        return self.extend([annotation])

    def remove(self, id: str, *, sel: Mapping | None = None) -> Annotator:
        """Remove all definitions of an ID, or just one exact selection."""
        if not isinstance(id, str) or not id:
            raise AnnotationError("id must be a nonempty string")
        doc = self.document
        key = None
        if sel is not None:
            da = target(self._obj, self._variable)
            key = _selector_key(normalize(_selector_inputs(sel, da)), da)
        remaining = [
            a for a in doc["annotations"]
            if a.get("id") != id or (key is not None and _selector_key(a.get("sel", {})) != key)
        ]
        if len(remaining) == len(doc["annotations"]):
            raise KeyError(id)
        doc["annotations"] = remaining
        set_annotations(self._obj, doc, variable=self._variable)
        return self

    def clear(self) -> Annotator:
        clear_annotations(self._obj, variable=self._variable)
        return self

    def _add(self, kind: str, geometry: dict, *, label: str | None = None,
             id: str | None = None, style: Mapping | None = None,
             label_style: Mapping | None = None, sel: Mapping | None = None,
             **style_options: Any) -> Annotator:
        a = {"type": kind, **geometry}
        if sel is not None:
            a["sel"] = sel
        if id is not None:
            a["id"] = id
        if label is not None:
            a["label"] = label
        if label_style is not None:
            a["label_style"] = label_style
        if style is not None and not isinstance(style, Mapping):
            raise AnnotationError("style must be a mapping")
        merged = dict(style or {})
        duplicate = merged.keys() & style_options.keys()
        if duplicate:
            raise AnnotationError(f"duplicate style properties: {', '.join(sorted(duplicate))}")
        merged.update(style_options)
        if merged:
            a["style"] = merged
        return self.add(a)

    def rule(self, coord: str, value: Any, **options: Any) -> Annotator:
        """Full-axis reference line at a coordinate value."""
        return self._add("rule", {"coord": coord, "value": value}, **options)

    def band(self, coord: str, range: Sequence, **options: Any) -> Annotator:
        """Full-axis interval; range is (lower, upper)."""
        return self._add("band", {"coord": coord, "range": range}, **options)

    def point(self, coords: Sequence[str], at: Sequence, **options: Any) -> Annotator:
        """Marker at a two-coordinate position."""
        return self._add("point", {"coords": coords, "at": at}, **options)

    def segment(self, coords: Sequence[str], start: Sequence, end: Sequence, **options: Any) -> Annotator:
        """Finite line segment."""
        return self._add("segment", {"coords": coords, "start": start, "end": end}, **options)

    def arrow(self, coords: Sequence[str], start: Sequence, end: Sequence, **options: Any) -> Annotator:
        """Directed segment with an arrowhead at its end."""
        return self._add("arrow", {"coords": coords, "start": start, "end": end}, **options)

    def rectangle(self, coords: Sequence[str], bounds: Sequence, **options: Any) -> Annotator:
        """Axis-aligned rectangle; bounds are (lower_corner, upper_corner)."""
        return self._add("rectangle", {"coords": coords, "bounds": bounds}, **options)

    def ellipse(self, coords: Sequence[str], center: Sequence, radii: Sequence,
                angle_deg: float | Mapping[str, str] = 0, **options: Any) -> Annotator:
        """Ellipse, with positive semiaxes and counterclockwise data-space rotation."""
        return self._add("ellipse", {"coords": coords, "center": center, "radii": radii, "angle_deg": angle_deg}, **options)

    def circle(self, coords: Sequence[str], center: Sequence, radius: float | Mapping[str, str], **options: Any) -> Annotator:
        """Convenience alias for an ellipse with equal radii in data units."""
        return self.ellipse(coords, center, (radius, radius), **options)

    def polygon(self, coords: Sequence[str], vertices: Sequence, **options: Any) -> Annotator:
        """Simple closed polygon, without holes or self intersections."""
        return self._add("polygon", {"coords": coords, "vertices": vertices}, **options)

    def polyline(self, coords: Sequence[str], vertices: Sequence, **options: Any) -> Annotator:
        """Open connected path."""
        return self._add("polyline", {"coords": coords, "vertices": vertices}, **options)

    def text(self, coords: Sequence[str], at: Sequence, label: str, *, id: str | None = None,
             label_style: Mapping | None = None, sel: Mapping | None = None) -> Annotator:
        """Standalone plain-text label at a data position."""
        return self._add("text", {"coords": coords, "at": at}, label=label, id=id, label_style=label_style, sel=sel)


def annotate(obj: XarrayObject, *, variable: str | None = None) -> Annotator:
    """Create a fluent builder for a DataArray or one Dataset data variable."""
    return Annotator(obj, variable=variable)
