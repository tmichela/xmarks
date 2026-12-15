"""JSON normalization and structural/semantic validation; no plotting imports."""
from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from importlib.resources import files
from itertools import pairwise
from typing import Any

import numpy as np
import xarray as xr
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

ATTR_NAME = "xmarks"
VERSION = 1


class AnnotationError(ValueError):
    """Invalid annotation metadata or incompatible xarray coordinates."""


_SCHEMA = json.loads(files(__package__).joinpath("xmarks-v1.schema.json").read_text(encoding="utf-8"))
# The date-time format is checked in semantic validation, consistently even
# when optional jsonschema format dependencies are not installed.
_VALIDATOR = Draft202012Validator(_SCHEMA)
_TIMESTAMP = re.compile(
    r"(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})[Tt]"
    r"(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})"
    r"(?:\.(?P<fraction>[0-9]+))?(?P<zone>[Zz]|[+-][0-9]{2}:[0-9]{2})\Z"
)


def schema() -> dict:
    """Return an independent copy of the bundled v1 JSON Schema."""
    return json.loads(json.dumps(_SCHEMA))


def target(obj: xr.DataArray | xr.Dataset, variable: str | None = None) -> xr.DataArray:
    if isinstance(obj, xr.DataArray):
        if variable is not None:
            raise AnnotationError("variable is only valid for a Dataset")
        return obj
    if isinstance(obj, xr.Dataset):
        if variable is None or variable not in obj.data_vars:
            raise AnnotationError("Dataset requires variable=<existing data variable name>")
        return obj[variable]
    raise TypeError("expected an xarray.DataArray or xarray.Dataset")


# Exact seconds per fixed NumPy datetime or duration unit.
_SECONDS_PER_TICK = {
    "W": 604800, "D": 86400, "h": 3600, "m": 60, "s": 1,
    "ms": Fraction(1, 10**3), "us": Fraction(1, 10**6),
    "ns": Fraction(1, 10**9), "ps": Fraction(1, 10**12),
    "fs": Fraction(1, 10**15), "as": Fraction(1, 10**18),
}
_TEMPORAL_TYPES = (date, timedelta, np.datetime64, np.timedelta64)


def _duration_seconds(value: timedelta | np.timedelta64) -> Fraction:
    if isinstance(value, timedelta):
        if hasattr(value, "to_timedelta64"):
            # pandas Timedelta carries fractional microseconds outside the
            # inherited Python timedelta fields.
            value = value.to_timedelta64()
        else:
            return Fraction(value // timedelta(microseconds=1), 10**6)
    if np.isnat(value):
        raise AnnotationError("NaT is not a valid annotation value")
    unit, step = np.datetime_data(value.dtype)
    if unit in {"Y", "M"}:
        raise AnnotationError("calendar months/years cannot be converted to fixed seconds")
    if unit not in _SECONDS_PER_TICK:
        raise AnnotationError("duration requires a fixed time unit")
    ticks = int(value.view("i8")) * step
    return Fraction(ticks) * _SECONDS_PER_TICK[unit]


def _numpy_timestamp(value: np.datetime64) -> str:
    if np.isnat(value):
        raise AnnotationError("NaT is not a valid annotation value")
    unit, step = np.datetime_data(value.dtype)
    if unit == "generic":
        raise AnnotationError("timestamp requires an explicit time unit")
    # NumPy's formatter can wrap when multiplying the raw int64 tick count.
    ticks = int(value.view("i8")) * step
    fraction = ""
    try:
        if unit in {"Y", "M"}:
            months = ticks * 12 if unit == "Y" else ticks
            years, month = divmod(months, 12)
            stamp = datetime(1970 + years, month + 1, 1)
        else:
            scale = _SECONDS_PER_TICK[unit]
            seconds, remainder = divmod(ticks * scale.numerator, scale.denominator)
            stamp = datetime(1970, 1, 1) + timedelta(seconds=seconds)
            if scale.denominator > 1:
                # All subsecond units have a power-of-ten denominator.
                digits = len(str(scale.denominator)) - 1
                fraction = f".{remainder:0{digits}d}"
    except (ValueError, OverflowError) as exc:
        raise AnnotationError("timestamp outside the supported UTC range") from exc
    return stamp.isoformat() + fraction + "Z"


def _coordinate_value(value, coord, da):
    value = _unpack(value)
    if not isinstance(value, _TEMPORAL_TYPES):
        return value
    if isinstance(value, (np.timedelta64, timedelta)):
        if da is not None and _axis_kind(da, coord) != "duration":
            raise AnnotationError(f"duration input requires a timedelta64 coordinate, got {coord!r}")
        return float(_duration_seconds(value))
    if isinstance(value, np.datetime64):
        return _numpy_timestamp(value)
    if isinstance(value, datetime):
        # pandas NaT is a datetime subclass that compares unequal to itself.
        if value != value:  # noqa: PLR0124
            raise AnnotationError("NaT is not a valid annotation value")
        if value.utcoffset() is None:
            value = value.replace(tzinfo=UTC)
        try:
            utc = value.astimezone(UTC)
        except (ValueError, OverflowError) as exc:
            raise AnnotationError("timestamp outside the supported UTC range") from exc
        return utc.isoformat().removesuffix("+00:00") + "Z"
    return value.isoformat() + "T00:00:00Z"


def _unpack(value):
    """Expose sequence elements without casting temporal scalars to integers."""
    if isinstance(value, np.ma.MaskedArray):
        if np.ma.is_masked(value):
            raise AnnotationError("masked annotation values are not supported")
        value = value.data
    if isinstance(value, np.ndarray):
        return _unpack(value[()]) if value.ndim == 0 else list(value)
    if isinstance(value, (str, bytes, bytearray, memoryview, list)):
        return value
    if isinstance(value, Sequence):
        return list(value)
    return value


def normalize(value: Any) -> Any:
    """Convert general JSON inputs. Temporal types require a coordinate field."""
    value = _unpack(value)
    if isinstance(value, _TEMPORAL_TYPES):
        raise AnnotationError("temporal inputs are only valid in temporal coordinate positions")
    if isinstance(value, Mapping):
        if any(not isinstance(k, str) for k in value):
            raise AnnotationError("JSON object keys must be strings")
        return {str(k): normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        result = float(value)
        if not math.isfinite(result):
            raise AnnotationError("annotation numbers must be finite")
        return result
    raise AnnotationError(f"unsupported annotation value type: {type(value).__name__}")


# Ellipse centers, radii and angles are numeric even without a target array.
_POSITION_FIELDS = {
    "point": ("at",), "text": ("at",), "segment": ("start", "end"),
    "arrow": ("start", "end"), "rectangle": ("bounds",),
    "polyline": ("vertices",), "polygon": ("vertices",),
}


def _coordinate_inputs(annotation, da):
    """Convert typed positions only where the geometry supplies an axis."""
    annotation = _unpack(annotation)
    if not isinstance(annotation, Mapping):
        return annotation
    a = dict(annotation)
    if "sel" in a:
        a["sel"] = _selector_inputs(a["sel"], da)
    kind = _unpack(a.get("type"))
    if not isinstance(kind, str):
        return a
    if kind in {"rule", "band"}:
        coord = _unpack(a.get("coord"))
        if isinstance(coord, str):
            if kind == "rule" and "value" in a:
                a["value"] = _coordinate_value(a["value"], coord, da)
            if kind == "band":
                bounds = _unpack(a.get("range"))
                if isinstance(bounds, list):
                    a["range"] = [_coordinate_value(v, coord, da) for v in bounds]
        return a

    coords = _unpack(a.get("coords"))
    if not isinstance(coords, list) or len(coords) != 2:
        return a
    coords = [_unpack(coord) for coord in coords]
    if not all(isinstance(coord, str) for coord in coords):
        return a

    def position(values):
        values = _unpack(values)
        if isinstance(values, list) and len(values) == 2:
            return [_coordinate_value(v, coord, da) for v, coord in zip(values, coords)]
        return values  # Preserve invalid shapes for schema validation.

    for field in _POSITION_FIELDS.get(kind, ()):
        if field in a:
            if field in {"bounds", "vertices"}:
                rows = _unpack(a[field])
                if isinstance(rows, list):
                    a[field] = [position(row) for row in rows]
            else:
                a[field] = position(a[field])
    return a


def _timestamp(value: str) -> Fraction:
    """Exact UTC ordering, including sub-microsecond fractions."""
    m = _TIMESTAMP.fullmatch(value)
    if m is None:
        raise AnnotationError(f"expected RFC 3339 timestamp with timezone, got {value!r}")
    try:
        d = datetime(*(int(m[k]) for k in ("year", "month", "day", "hour", "minute", "second")))
        zone = m["zone"]
        offset = 0
        if zone.upper() != "Z":
            hours, minutes = int(zone[1:3]), int(zone[4:6])
            if hours > 23 or minutes > 59:
                raise ValueError("invalid timezone offset")
            offset = (hours * 60 + minutes) * 60 * (1 if zone[0] == "+" else -1)
    except ValueError as exc:
        raise AnnotationError(f"invalid timestamp {value!r}: {exc}") from exc
    seconds = (d.toordinal() * 86400 + d.hour * 3600 + d.minute * 60 + d.second - offset)
    frac = m["fraction"] or "0"
    return Fraction(seconds) + Fraction(int(frac), 10 ** len(frac))


def _axis_kind(da: xr.DataArray, coord: str) -> str:
    if coord == "$value":
        if coord in da.coords or coord in da.dims:
            raise AnnotationError("'$value' is reserved and cannot also be a coordinate name")
        dtype = da.dtype
    elif coord in da.coords:
        dtype = da.coords[coord].dtype
    elif coord in da.dims:
        return "numeric"
    else:
        raise AnnotationError(f"unknown coordinate or dimension {coord!r}")
    # Inspect metadata only. Never materialize the scientific data.
    kind = dtype.kind
    if kind in "iuf":
        return "numeric"
    if kind == "M":
        return "datetime"
    if kind == "m":
        return "duration"
    raise AnnotationError(f"coordinate {coord!r} has unsupported dtype {dtype}; v1 supports numeric, datetime64, timedelta64")


def _selector_inputs(sel, da):
    if not isinstance(sel, Mapping) or not sel:
        raise AnnotationError("sel must be a nonempty mapping of coordinate names to labels")
    return {name: _coordinate_value(value, name, da) for name, value in sel.items()}


def _frame_kind(da, name):
    if name not in da.coords or name == "$value":
        raise AnnotationError(f"frame selection and tracks require an explicit coordinate {name!r}")
    return _axis_kind(da, name)


def _selector_value(name, value, da=None):
    if not name or name == "$value" or isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise AnnotationError(f"invalid selector {name!r}: {value!r}")
    if da is not None and (_frame_kind(da, name) == "datetime") != isinstance(value, str):
        raise AnnotationError(f"selector does not match the dtype of {name!r}")
    # Keep instants distinct from numeric labels even without an array.
    return ("datetime", _timestamp(value)) if isinstance(value, str) else value


def _selector_key(sel, da=None):
    """Canonical, order-independent identity for duplicate checks and removal."""
    return frozenset((name, _selector_value(name, value, da)) for name, value in sel.items())


def _check_track(value, kind, da):
    if da is None:
        return
    name = value["track"]
    actual = _frame_kind(da, name)
    if actual != kind and not (kind == "duration" and actual == "numeric"):
        raise AnnotationError(f"track {name!r} has incompatible dtype for {kind} geometry")


def _converted_column(values: list, coord: str, da: xr.DataArray | None, *, ellipse: bool = False) -> list[Fraction | None]:
    literal = next((v for v in values if not isinstance(v, dict)), None)
    kind = _axis_kind(da, coord) if da is not None else ("datetime" if isinstance(literal, str) else "numeric")
    if ellipse and kind != "numeric":
        raise AnnotationError("ellipses require two numeric coordinate axes")
    result = []
    for value in values:
        if isinstance(value, dict):
            _check_track(value, kind, da)
            result.append(None)  # Only the selected frame has a concrete value.
        elif kind == "datetime":
            if not isinstance(value, str):
                raise AnnotationError(f"coordinate {coord!r} requires RFC 3339 timestamps")
            result.append(_timestamp(value))
        elif isinstance(value, str):
            raise AnnotationError(f"coordinate {coord!r} requires numbers (seconds for durations)")
        else:
            result.append(Fraction(value))
    return result


def _orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return all(min(a[i], b[i]) <= p[i] <= max(a[i], b[i]) for i in (0, 1))


def _intersects(a, b, c, d):
    o1, o2, o3, o4 = (_orientation(a, b, c), _orientation(a, b, d), _orientation(c, d, a), _orientation(c, d, b))
    if o1 == 0 and _on_segment(a, b, c):
        return True
    if o2 == 0 and _on_segment(a, b, d):
        return True
    if o3 == 0 and _on_segment(c, d, a):
        return True
    if o4 == 0 and _on_segment(c, d, b):
        return True
    return ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0))


def _polygon_has_area(points) -> bool:
    # Shoelace sum over exact coordinates, including the closing edge.
    return sum(points[i - 1][0] * y - points[i - 1][1] * x for i, (x, y) in enumerate(points)) != 0


def _validate_polygon(points: list[tuple]) -> None:
    # Accept an explicitly closed ring as well as an implicitly closed ring.
    if points[0] == points[-1]:
        points = points[:-1]
    n = len(points)
    if n < 3 or len(set(points)) != n:
        raise AnnotationError("polygon requires at least three distinct vertices, without repeated vertices")
    for i, b in enumerate(points):
        a, c = points[i - 1], points[(i + 1) % n]
        if _orientation(a, b, c) == 0 and sum((a[k] - b[k]) * (c[k] - b[k]) for k in (0, 1)) > 0:
            raise AnnotationError("polygon edges must not overlap")
    # Exact pairwise intersection for small annotation polygons. Skip adjacent edges.
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = points[j], points[(j + 1) % n]
            # Cheap bounding-box rejection before computing exact orientations.
            if any(max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k]) for k in (0, 1)):
                continue
            if _intersects(a, b, c, d):
                raise AnnotationError("polygon must not self-intersect")
    if not _polygon_has_area(points):
        raise AnnotationError("polygon must have nonzero area")


def _validate_geometry(a: dict, da: xr.DataArray | None) -> None:
    typ = a["type"]
    if typ in {"rule", "band"}:
        vals = [a["value"]] if typ == "rule" else a["range"]
        column = _converted_column(vals, a["coord"], da)
        if typ == "band" and None not in column and column[0] >= column[1]:
            raise AnnotationError("band range must be strictly increasing")
        return
    if typ in {"point", "text"}:
        positions = [a["at"]]
    elif typ in {"segment", "arrow"}:
        positions = [a["start"], a["end"]]
    elif typ == "rectangle":
        positions = a["bounds"]
    elif typ == "ellipse":
        positions = [a["center"]]
        for value in (*a["radii"], a.get("angle_deg", 0)):
            if isinstance(value, dict):
                _check_track(value, "numeric", da)
        if any(not isinstance(r, dict) and r <= 0 for r in a["radii"]):
            raise AnnotationError("ellipse radii must be positive")
    else:
        positions = a["vertices"]
    columns = [_converted_column([p[i] for p in positions], coord, da, ellipse=typ == "ellipse") for i, coord in enumerate(a["coords"])]
    if typ == "rectangle" and any(None not in col and col[0] >= col[1] for col in columns):
        raise AnnotationError("rectangle bounds must strictly increase in both coordinates")
    if any(None in col for col in columns):
        return  # Validate the completed geometry after resolving tracks.
    points = list(zip(*columns))
    if typ in {"segment", "arrow"} and points[0] == points[1]:
        raise AnnotationError(f"{typ} endpoints must be distinct")
    if typ == "polygon":
        _validate_polygon(points)
    if typ == "polyline" and any(a == b for a, b in pairwise(points)):
        raise AnnotationError("polyline consecutive vertices must be distinct")


def _validate_annotations(annotations, da):
    """Validate geometry and cross-entry constraints after schema validation."""
    series = {}
    inherited = []
    for i, a in enumerate(annotations):
        try:
            _validate_geometry(a, da)
            axes = a["coords"] if "coords" in a else [a["coord"]]
            sel = a.get("sel", {})
            if sel.keys() & axes:
                raise AnnotationError("a selector cannot also be a geometry axis")
            key = _selector_key(sel, da)
            if "id" not in a:
                continue
            name = a["id"]
            signature = (a["type"], axes)
            previous, definitions = series.setdefault(name, (signature, {}))
            if key in definitions:
                raise AnnotationError(f"duplicate annotation id {name!r} for the same selection")
            if signature != previous:
                raise AnnotationError(f"annotation id {name!r} must use the same type and axes")
            definitions[key] = a
            if "label_style" in a and "label" not in a:
                inherited.append((i, definitions, key))
        except AnnotationError as exc:
            raise AnnotationError(f"/annotations/{i}: {exc}") from exc

    # A parent can appear later in the document. Its selector must match
    # everywhere the child applies, not just on a subset of frames.
    for i, definitions, key in inherited:
        if not any(parent < key and "label" in a for parent, a in definitions.items()):
            raise AnnotationError(f"/annotations/{i}: label_style requires a label or an inherited label")


def validated(document: Mapping, da: xr.DataArray | None = None) -> dict:
    """Normalize, validate and return a detached JSON-compatible document."""
    document = _unpack(document)
    if isinstance(document, Mapping):
        annotations = _unpack(document.get("annotations"))
        if isinstance(annotations, list):
            document = {**document, "annotations": [_coordinate_inputs(a, da) for a in annotations]}
    doc = normalize(document)
    err = best_match(_VALIDATOR.iter_errors(doc))
    if err is not None:
        location = "/" + "/".join(map(str, err.absolute_path))
        raise AnnotationError(f"{location}: {err.message}")
    _validate_annotations(doc["annotations"], da)
    return doc


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AnnotationError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def decode(raw: str) -> dict:
    if not isinstance(raw, str):
        raise AnnotationError(f"{ATTR_NAME} must be a JSON string")
    try:
        return json.loads(raw, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise AnnotationError(f"invalid {ATTR_NAME} JSON: {exc}") from exc
