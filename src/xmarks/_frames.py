"""Resolve a detached annotation document against one xarray frame."""
from __future__ import annotations

from collections.abc import Iterator
from fractions import Fraction

import numpy as np
import xarray as xr

from ._validation import (
    AnnotationError,
    _coordinate_value,
    _duration_seconds,
    _frame_kind,
    _selector_value,
    _validate_geometry,
    normalize,
)


def _track_slots(geometry):
    """Yield the container and key of each tracked geometry scalar."""
    items = geometry.items() if isinstance(geometry, dict) else enumerate(geometry)
    for key, value in items:
        if isinstance(value, list):
            yield from _track_slots(value)
        elif isinstance(value, dict) and key != "sel" and "track" in value:
            yield geometry, key


def frame_coordinates(annotations: list[dict]) -> set[str]:
    """Names whose scalar values distinguish otherwise identical frames."""
    names = set()
    for a in annotations:
        names.update(a.get("sel", {}))
        names.update(container[key]["track"] for container, key in _track_slots(a))
    return names


def _sample(da, name):
    """Read only a selected scalar, retaining temporal precision."""
    _frame_kind(da, name)
    coord = da.coords[name]
    if coord.ndim:
        raise AnnotationError(f"coordinate {name!r} must be scalar on the selected frame")
    raw = coord.values[()]
    if np.isnan(raw):  # Also true for NumPy NaT.
        return None
    if isinstance(raw, np.timedelta64):
        return _duration_seconds(raw)
    return normalize(_coordinate_value(raw, name, da))


def _matches(da, sel, sample):
    # A known mismatch rules out this mark even if another axis is unresolved.
    error = None
    for name, expected in sel.items():
        try:
            actual = sample(name)
            if actual is None:
                return False
            label = _selector_value(name, expected, da)
            if isinstance(actual, Fraction):
                # Compare the stored decimal seconds with the exact duration ticks.
                label = Fraction(str(label))
            else:
                actual = _selector_value(name, actual)
            if label != actual:
                return False
        except AnnotationError as exc:
            error = exc
    if error is not None:
        raise error
    return True


def _merge(matches):
    """Replace geometry as a unit and inherit presentation property by property."""
    matches.sort(key=lambda pair: len(pair[1].get("sel", {})))
    index, winner = matches[-1]
    result = winner.copy()
    result.pop("sel", None)
    if len(matches) == 1:
        return index, result
    for _, a in matches:
        if "label" in a:
            result["label"] = a["label"]
    for field in ("style", "label_style"):
        if any(field in a for _, a in matches):
            result[field] = {k: v for _, a in matches for k, v in a.get(field, {}).items()}
    return index, result


def _resolve_tracks(da, mark, sample):
    slots = list(_track_slots(mark))
    if not slots:
        return mark
    _validate_geometry(mark, da)  # Check the source dtypes before substitution.
    # A missing sample hides the mark even if another track is unresolved.
    error = None
    for container, key in slots:
        try:
            value = sample(container[key]["track"])
        except AnnotationError as exc:
            error = exc
            continue
        if value is None:
            return None
        container[key] = float(value) if isinstance(value, Fraction) else value
    if error is not None:
        raise error
    _validate_geometry(mark, da)
    return mark


def resolve_frame(da: xr.DataArray, annotations: list[dict]) -> Iterator[tuple[int, dict, str | None]]:
    """Consume detached definitions, yielding winning document slots and diagnostics."""
    samples = {}

    def sample(name):
        if name not in samples:
            samples[name] = _sample(da, name)
        return samples[name]

    groups = {}
    selected = {}
    for i, a in enumerate(annotations):
        try:
            if _matches(da, a.get("sel", {}), sample):
                groups.setdefault(a.get("id", i), []).append((i, a))
        except AnnotationError as exc:
            selected[i] = a, str(exc)

    for matches in groups.values():
        i, mark = _merge(matches)
        selected[i] = mark, None

    for i in sorted(selected):
        mark, reason = selected[i]
        if reason is not None:
            yield i, mark, reason
            continue

        try:
            mark = _resolve_tracks(da, mark, sample)
        except AnnotationError as exc:
            yield i, mark, str(exc)
            continue
        if mark is not None:
            yield i, mark, None
