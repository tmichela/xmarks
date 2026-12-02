"""Attach xarray annotations to a finished HoloViews plot with an opts hook."""

from __future__ import annotations

from collections.abc import Callable

import xarray as xr

from .._validation import AnnotationError, target
from ._common import AxisBinding

__all__ = ["annotation_hook"]


def _data_array(obj, variable, vdims):
    if isinstance(obj, xr.DataArray):
        return obj
    if isinstance(obj, xr.Dataset):
        if variable is None:
            matches = [dim.name for dim in vdims if dim.name in obj.data_vars]
            if len(matches) == 1:
                variable = matches[0]
            elif len(obj.data_vars) == 1:
                variable = next(iter(obj.data_vars))
        if variable in obj.data_vars:
            return obj[variable]
    return None


def _linked_source(element, variable):
    dataset = getattr(element, "dataset", None)
    if dataset is not None:
        # A generated aggregate can have the same variable name as its source.
        return _data_array(dataset.data, variable, dataset.vdims)
    return None


def _displayed_axes(plot, element, source):
    xdim, ydim = plot._get_axis_dims(element)[:2]
    if plot.invert_axes:
        xdim, ydim = ydim, xdim

    def reference(dim):
        name = getattr(dim, "name", None)
        if name is not None and name == source.name and name not in source.coords:
            return "$value"
        return name

    return reference(xdim), reference(ydim)


def annotation_hook(
    obj: xr.DataArray | xr.Dataset,
    *,
    variable: str | None = None,
    x: str | AxisBinding | None = None,
    y: str | AxisBinding | None = None,
    source_for_frame: Callable[[object, object], xr.DataArray | xr.Dataset | None] | None = None,
) -> Callable[[object, object], None]:
    """Return a hook for ``.opts(hooks=[...])`` on the final HoloViews object.

    Attach the hook after rasterization or datashading. When supplied,
    ``source_for_frame(plot, element)`` selects the DataArray or Dataset on
    every hook invocation, including frames with linked xarray data. Return
    None to clear the layer for that frame. Without a callback, the hook uses
    the current frame's linked xarray data when available and falls back to
    ``obj``. Use ``variable`` to select a Dataset data
    variable when it cannot be inferred. Explicit ``x`` and
    ``y`` bindings refer to the displayed axes, including after axis swapping.
    """
    def render_frame(plot, element, previous):
        source = _linked_source(element, variable) if source_for_frame is None else None
        if source is None:
            owner = obj if source_for_frame is None else source_for_frame(plot, element)
            source = _data_array(owner, variable, element.vdims)
            if owner is not None and source is None:
                source = target(owner, variable)
        if source is None:
            return None

        backend = plot.renderer.backend
        if backend == "bokeh":
            from .bokeh import _render_annotations

            native = plot.handles["plot"]
        elif backend == "matplotlib":
            from .matplotlib import _render_annotations

            native = plot.handles["axis"]
        else:
            raise AnnotationError(f"HoloViews backend {backend!r} does not support xmarks hooks")

        axes = _displayed_axes(plot, element, source)
        if previous is not None and native is previous[0] and axes == previous[1]:
            previous[2].update(source)
            return previous
        layer = _render_annotations(native, source, x=x, y=y, inferred_axes=axes)
        return native, axes, layer

    def hook(plot, element):
        previous = plot.handles.get(handle_key)
        try:
            current = render_frame(plot, element, previous)
        except AnnotationError:
            # HoloViews reports hook exceptions as plotting warnings.
            if previous is not None:
                previous[2].remove()
                del plot.handles[handle_key]
            raise

        if current is previous:
            return
        if previous is not None:
            previous[2].remove()
            del plot.handles[handle_key]
        if current is not None:
            plot.handles[handle_key] = current

    handle_key = f"xmarks_annotation_layer_{id(hook)}"
    return hook
