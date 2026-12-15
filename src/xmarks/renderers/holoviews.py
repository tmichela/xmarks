"""Attach xarray annotations to a finished HoloViews plot with an opts hook."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import xarray as xr

from .._frames import frame_coordinates
from .._validation import ATTR_NAME, AnnotationError, target
from ..api import get_annotations
from ._common import AnnotationLayer, AxisBinding

if TYPE_CHECKING:
    from bokeh.models import GlyphRenderer

__all__ = ["annotation_hook"]


@dataclass(eq=False)
class _FrameLayer:
    """Keep the layer and its visibility connection with the subplot's handles."""

    native: object
    options: dict
    layer: AnnotationLayer
    visibility_owner: GlyphRenderer | None

    def __post_init__(self):
        if self.visibility_owner is not None:
            self.visibility_owner.on_change("visible", self._visibility_changed)

    def _visibility_changed(self, attr, old, new):
        self.layer.set_visible(new)

    def set_visible(self, visible):
        # HoloViews' Matplotlib backend toggles its subplot handles directly.
        self.layer.set_visible(visible)

    def remove(self):
        if self.visibility_owner is not None:
            self.visibility_owner.remove_on_change("visible", self._visibility_changed)
        self.layer.remove()


def _data_array(obj, variable, dims):
    if isinstance(obj, xr.DataArray):
        return obj
    if isinstance(obj, xr.Dataset):
        if variable is None:
            matches = [dim.name for dim in dims if dim.name in obj.data_vars]
            if len(matches) == 1:
                variable = matches[0]
            elif len(obj.data_vars) == 1:
                variable = next(iter(obj.data_vars))
        if variable in obj.data_vars:
            return obj[variable]
    return None


def _annotation_source_key(source):
    # HoloViews can copy the same source into separate elements. Compare only
    # the metadata needed to render it, without loading any scientific data.
    document = source.attrs.get(ATTR_NAME)
    # A missing document renders an empty layer. Any present non-string fails validation.
    return (
        source.name, source.dims, source.dtype, frozenset(source.coords.dtypes.items()),
        ATTR_NAME in source.attrs, document if isinstance(document, str) else None,
    )


def _shared_source(sources):
    if not sources:
        return None
    first, *others = sources
    if not others:
        return first
    key = _annotation_source_key(first)
    if any(_annotation_source_key(other) != key for other in others):
        return None

    # Slices of the same array carry identical documents. Compare only the
    # scalar coordinates that can change the marks in this frame.
    for name in frame_coordinates(get_annotations(first)["annotations"]):
        if name not in first.coords:
            continue
        coord = first.coords[name].variable
        for other in others:
            candidate = other.coords[name].variable
            if (coord.ndim == 0 or candidate.ndim == 0) and not coord.equals(candidate):
                return None
    return first


def _linked_source(element, variable, frame_dims):
    dataset = getattr(element, "dataset", None)
    if dataset is None:
        return None
    source = _data_array(dataset.data, variable, frame_dims)
    if source is None:
        source = _data_array(dataset.data, variable, dataset.vdims)
    if source is None or element.data is dataset.data:
        return source

    # Dataset.to can link every frame to the unsliced cube. Transforms such
    # as rasterization can instead replace the variable or drop its metadata.
    frame = _data_array(element.data, source.name, frame_dims)
    if frame is not None and frame.name == source.name and ATTR_NAME in frame.attrs:
        names = frame_coordinates(get_annotations(frame)["annotations"])
        if names and names.issubset(frame.coords):
            return frame
    return source


def _is_computed_histogram(element):
    from holoviews import Histogram
    from holoviews.operation import histogram

    if not isinstance(element, Histogram):
        return False
    # HoloViews records histogramming either directly or as an Apply call.
    # A pre-binned Histogram can use a real source variable for its counts.
    for operation in element.pipeline.operations:
        args = getattr(operation, "args", ())
        applied = args[0] if args else operation
        if applied is histogram or isinstance(applied, histogram):
            return True
    return False


def _displayed_axes(plot, element, source):
    from holoviews.core.overlay import CompositeOverlay

    if isinstance(element, CompositeOverlay):
        members = element.values()
        if plot.batched:
            # One element plot draws every member of this overlay.
            subplot = next(iter(plot.subplots.values())) if plot.subplots else plot
            frames = [(subplot, member) for member in members]
        else:
            # A dynamic overlay can retain a subplot for a missing member.
            active = set(members)
            frames = [(sub, sub.current_frame) for sub in plot.subplots.values() if sub.current_frame in active]
        axes = [_displayed_axes(subplot, frame, source) for subplot, frame in frames]
        if not axes:
            return None, None
        return tuple(refs[0] if len(set(refs)) == 1 else None for refs in zip(*axes, strict=True))

    xdim, ydim = plot._get_axis_dims(element)[:2]
    if _is_computed_histogram(element):
        ydim = None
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
    the annotated xarray slice for selectors and tracks, falling back to the
    linked source and then ``obj``. Use ``variable`` to select a Dataset data
    variable when it cannot be inferred.
    Explicit ``x`` and ``y`` bindings refer to the displayed axes, including
    after axis swapping.
    """
    from holoviews import RGB, Curve, Element, Image, NdOverlay, Scatter
    from holoviews.core.overlay import CompositeOverlay
    from holoviews.operation.resample import ResampleOperation2D

    def source_dims(element):
        # A rasterized curve retains the plotted dimensions on its image axes.
        # Its value dimensions describe aggregate values or output colors.
        raster = isinstance(element, RGB) or (
            isinstance(element, Image)
            and any(isinstance(op, ResampleOperation2D) for op in element.pipeline.operations)
        )
        if raster or _is_computed_histogram(element):
            return element.kdims
        if isinstance(element, (Curve, Scatter)):
            # Additional value dimensions supply hover and other metadata.
            return element.vdims[:1]
        return element.vdims

    def overlay_source(element):
        selected = variable
        if selected is None:
            fallback = _data_array(obj, None, ())
            if fallback is not None:
                selected = fallback.name

        linked, plotted = [], []
        for member in element.traverse(specs=[Element]):
            dims = source_dims(member)
            source = _linked_source(member, selected, dims)
            if source is None or (selected is not None and source.name != selected):
                continue
            linked.append(source)
            if any(dim.name == source.name for dim in dims):
                plotted.append(source)
        return _shared_source(plotted or linked)

    def render_frame(plot, element, previous):
        backend = plot.renderer.backend
        renderer = None
        visible = True
        if backend == "bokeh":
            # Register the custom glyphs before the initial server resource bundle
            # is assembled, even if this frame has no annotation source.
            from .bokeh import _render_annotations

            native = plot.handles["plot"]
            renderer = plot.handles.get("glyph_renderer")
        elif backend == "matplotlib":
            from .matplotlib import _render_annotations

            native = plot.handles["axis"]
            artist = plot.handles.get("artist")
            if hasattr(artist, "get_visible"):
                visible = artist.get_visible()
        else:
            raise AnnotationError(f"HoloViews backend {backend!r} does not support xmarks hooks")

        frame_dims = source_dims(element)
        source = None
        if source_for_frame is None:
            if isinstance(element, CompositeOverlay):
                source = overlay_source(element)
            else:
                source = _linked_source(element, variable, frame_dims)
        if source is None:
            owner = obj if source_for_frame is None else source_for_frame(plot, element)
            source = _data_array(owner, variable, frame_dims)
            if owner is not None and source is None:
                source = target(owner, variable)
        if source is None:
            return None

        options = {"inferred_axes": _displayed_axes(plot, element, source)}
        visibility_owner = None
        if renderer is not None:
            if renderer.coordinates is not None:
                raise AnnotationError("Bokeh subplot coordinate mappings are unsupported")
            options["range_names"] = (renderer.x_range_name, renderer.y_range_name)
            options["visible_with"] = renderer
            visible = renderer.visible
            # Missing frames toggle the glyph renderer without invoking its hook.
            if plot.dynamic or not plot.static:
                visibility_owner = renderer
        if (
            previous is not None
            and native is previous.native
            and options == previous.options
            and visibility_owner is previous.visibility_owner
        ):
            previous.layer.update(source)
            current = previous
        else:
            layer = _render_annotations(native, source, x=x, y=y, **options)
            current = _FrameLayer(native, options, layer, visibility_owner)
        current.set_visible(visible)
        return current

    def hook(plot, element):
        if plot.batched and not plot.subplots and isinstance(element, NdOverlay):
            # HoloViews forwards final-overlay hooks to its batch glyph as well.
            if hook in plot.lookup_options(element, "plot").options.get("hooks", ()):
                return
        previous = plot.handles.get(handle_key)
        try:
            current = render_frame(plot, element, previous)
        except Exception:
            # HoloViews reports hook exceptions as plotting warnings.
            if previous is not None:
                previous.remove()
                del plot.handles[handle_key]
            raise

        if current is previous:
            return
        if previous is not None:
            previous.remove()
            del plot.handles[handle_key]
        if current is not None:
            plot.handles[handle_key] = current

    handle_key = f"xmarks_annotation_layer_{id(hook)}"
    return hook
