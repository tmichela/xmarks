import importlib
from unittest.mock import Mock

import pytest
import xarray as xr

from xmarks import ATTR_NAME, annotate
from xmarks.renderers import AxisBinding
from xmarks.renderers.holoviews import annotation_hook

hv = pytest.importorskip("holoviews")


@pytest.fixture(params=["bokeh", "matplotlib"])
def backend(request):
    name = request.param
    pytest.importorskip(name)
    if name == "matplotlib":
        import matplotlib

        matplotlib.use("Agg")
    hv.extension(name)
    return name


@pytest.fixture
def render_calls(backend, monkeypatch):
    adapter = importlib.import_module(f"xmarks.renderers.{backend}")
    real_render = adapter._render_annotations
    layers = []

    def render(*args, **kwargs):
        layer = real_render(*args, **kwargs)
        layer.update = Mock(wraps=layer.update)
        layer.remove = Mock(wraps=layer.remove)
        layers.append(layer)
        return layer

    calls = Mock(side_effect=render)
    monkeypatch.setattr(adapter, "_render_annotations", calls)
    return calls, layers


def _curve(rule=200, *, dim="energy"):
    source = xr.DataArray(
        [10, 20, 30], dims=dim, coords={dim: [1, 2, 3]}, name="signal",
    )
    annotate(source).rule(dim, rule).rule("$value", 15)
    return source


def _limits(plot, backend):
    if backend == "bokeh":
        return tuple((r.start, r.end) for r in (plot.x_range, plot.y_range))
    return plot.get_xlim(), plot.get_ylim()


def _native_plot(plot, backend):
    return plot.handles["plot" if backend == "bokeh" else "axis"]


def _bokeh_layers(plot):
    return [renderer for renderer in plot.renderers if renderer.name == "xmarks-layer"]


def test_native_curve_uses_dimension_names_and_swapped_display_axes(backend, render_calls):
    calls, layers = render_calls
    source = _curve()
    ds = source.to_dataset().assign(spare=source * 2)
    frame = hv.Curve(ds, kdims=[hv.Dimension("energy", label="Energy (eV)")], vdims=["signal"])
    frame = frame.opts(invert_axes=True, xlabel="Displayed x", backend=backend)
    baseline = hv.renderer(backend).get_plot(frame)
    y = AxisBinding("energy", convert=float)
    hooked = hv.renderer(backend).get_plot(
        frame.opts(hooks=[annotation_hook(ds, variable="signal", y=y)], backend=backend),
    )
    native = _native_plot(hooked, backend)

    calls.assert_called_once()
    assert calls.call_args.args[0] is native
    xr.testing.assert_identical(calls.call_args.args[1], ds["signal"])
    assert calls.call_args.kwargs == {"x": None, "y": y, "inferred_axes": ("$value", "energy")}
    assert calls.call_args.kwargs["y"] is y
    assert layers[0].skipped == ()
    assert _limits(native, backend) == _limits(_native_plot(baseline, backend), backend)
    if backend == "matplotlib":
        energy, signal = native.artists[0].get_children()
        assert energy.get_ydata() == (200, 200)
        assert signal.get_xdata() == (15, 15)
    else:
        energy, signal = _bokeh_layers(native)[0].renderers
        assert (energy.dimension, energy.location) == ("width", 200)
        assert (signal.dimension, signal.location) == ("height", 15)


def test_dynamic_frames_reuse_layer_and_clear_when_callback_returns_none(backend, render_calls):
    calls, layers = render_calls
    sources = [_curve(2), _curve(3), None]
    fallback_sources = [None, sources[1].to_dataset().assign(spare=sources[1] * 2), None]
    fallback = Mock(side_effect=lambda plot, element: fallback_sources[plot.current_key[0]])
    hook = annotation_hook(sources[0], variable="signal", source_for_frame=fallback)

    def frame(index):
        if index == 0:
            return hv.Curve(sources[0])
        return hv.Curve(([1, 2, 3], [10, 20, 30]), kdims=["energy"], vdims=["signal"])

    dynamic = hv.DynamicMap(frame, kdims=["index"]).redim.values(index=[0, 1, 2])
    dynamic = dynamic.opts(hooks=[hook], backend=backend)
    plot = hv.renderer(backend).get_plot(dynamic)
    native = _native_plot(plot, backend)
    calls.assert_called_once()
    fallback.assert_not_called()
    first = layers[0]

    plot.update((1,))
    calls.assert_called_once()
    first.update.assert_called()
    xr.testing.assert_identical(first.update.call_args.args[0], sources[1])
    if backend == "matplotlib":
        assert len(native.artists) == 1
        assert native.artists[0].get_children()[0].get_xdata() == (3, 3)
    else:
        layer, = _bokeh_layers(native)
        assert layer.renderers[0].location == 3

    plot.update((2,))
    first.remove.assert_called_once_with()
    if backend == "matplotlib":
        assert not native.artists
    else:
        assert not _bokeh_layers(native)

    plot.update((0,))
    assert len(layers) == 2
    assert layers[-1].skipped == ()


def test_changed_displayed_dimensions_replace_only_that_plots_layer(backend, render_calls):
    calls, layers = render_calls
    source = _curve(dim="energy")
    other_source = _curve(dim="time")
    # A name retained from the displayed dimensions must never be treated as
    # the measured quantity simply because it occupies the vertical axis.
    frames = [
        hv.Curve(source),
        hv.Curve(other_source),
        hv.Curve(([1, 2, 3], [10, 20, 30]), kdims=["time"], vdims=["unrelated"]),
    ]
    hook = annotation_hook(other_source)
    initial = frames[0].opts(hooks=[hook], backend=backend)
    first_plot = hv.renderer(backend).get_plot(initial)
    hv.renderer(backend).get_plot(initial)

    hook(first_plot, frames[1])
    assert calls.call_args.kwargs["inferred_axes"] == ("time", "$value")
    layers[0].remove.assert_called_once_with()
    layers[1].remove.assert_not_called()

    hook(first_plot, frames[2])
    assert calls.call_args.kwargs["inferred_axes"] == ("time", "unrelated")
    assert len(layers[-1].skipped) == 1
    assert layers[-1].skipped[0].type == "rule"
    layers[2].remove.assert_called_once_with()
    layers[1].remove.assert_not_called()


def test_invalid_dynamic_metadata_clears_previous_layer_and_warns(backend, render_calls, caplog):
    _, layers = render_calls
    source = _curve()
    malformed = source.assign_attrs({ATTR_NAME: "not JSON"})
    frames = hv.DynamicMap(
        lambda index: hv.Curve([source, malformed][index]), kdims=["index"],
    ).redim.values(index=[0, 1])
    frames = frames.opts(hooks=[annotation_hook(source)], backend=backend)
    plot = hv.renderer(backend).get_plot(frames)
    native = _native_plot(plot, backend)

    plot.update((1,))
    layers[0].remove.assert_called_once_with()
    assert "could not be applied" in caplog.text
    assert "JSON" in caplog.text
    assert not (native.artists if backend == "matplotlib" else _bokeh_layers(native))

    plot.update((0,))
    assert len(layers) == 2
    assert layers[1].skipped == ()


@pytest.mark.parametrize("operation", ["rasterize", "datashade"])
def test_final_dynamic_raster_keeps_current_linked_source(backend, render_calls, operation):
    pytest.importorskip("datashader")
    from holoviews.operation import datashader

    calls, layers = render_calls
    sources = [
        _curve(2).assign_coords(slice_index=0),
        _curve(3).assign_coords(slice_index=1),
    ]
    dynamic = hv.DynamicMap(
        lambda index: hv.Curve(sources[index]), kdims=["index"],
    ).redim.values(index=[0, 1])
    raster = getattr(datashader, operation)(dynamic, width=12, height=10)
    fallback = Mock(return_value=None)
    hooked = raster.opts(hooks=[annotation_hook(sources[0], source_for_frame=fallback)], backend=backend)
    plot = hv.renderer(backend).get_plot(hooked)
    assert isinstance(plot.current_frame, hv.RGB if operation == "datashade" else hv.Image)
    assert calls.call_args.kwargs["inferred_axes"] == ("energy", "$value")
    xr.testing.assert_identical(calls.call_args.args[1], sources[0])
    hook_layer = layers[0]
    plot.update((1,))

    fallback.assert_not_called()
    assert layers == [hook_layer]
    source = hook_layer.update.call_args.args[0]
    assert source.slice_index.item() == 1
    xr.testing.assert_identical(source, sources[1])
    assert hook_layer.skipped == ()
    if backend == "matplotlib":
        native = _native_plot(plot, backend)
        assert len(native.images) == 1
        assert len(native.artists) == 1
        assert native.artists[0].get_children()[0].get_xdata() == (3, 3)
    else:
        layer, = _bokeh_layers(_native_plot(plot, backend))
        assert layer.renderers[0].location == 3


def test_aggregate_with_source_variable_name_keeps_original_metadata(backend, render_calls):
    ds = pytest.importorskip("datashader")
    from holoviews.operation.datashader import rasterize

    calls, layers = render_calls
    source = xr.DataArray(
        [[1, 2, 3], [4, 5, 6]], dims=["time", "energy"],
        coords={"time": [10, 20], "energy": [1, 2, 3]}, name="signal",
    )
    annotate(source).rule("energy", 2)
    points = hv.Points(source, kdims=["energy", "time"], vdims=["signal"], datatype=["xarray"])
    raster = rasterize(points, aggregator=ds.sum("signal"), vdim_prefix="", dynamic=False, width=12, height=10)
    assert raster.vdims[0].name == source.name
    assert ATTR_NAME not in raster.data["signal"].attrs

    hooked = raster.opts(hooks=[annotation_hook(source)], backend=backend)
    hv.renderer(backend).get_plot(hooked)

    calls.assert_called_once()
    xr.testing.assert_identical(calls.call_args.args[1], source)
    assert calls.call_args.kwargs["inferred_axes"] == ("energy", "time")
    assert layers[0].skipped == ()


def test_panel_standalone_html_includes_annotation_bundle(tmp_path):
    pn = pytest.importorskip("panel")
    pytest.importorskip("bokeh")
    from bokeh.resources import INLINE

    hv.extension("bokeh")
    source = _curve(2)
    annotate(source).point(("energy", "$value"), (2, 20))
    view = hv.Curve(source).opts(hooks=[annotation_hook(source)], backend="bokeh")
    path = tmp_path / "annotated-curve.html"
    pn.pane.HoloViews(view, backend="bokeh").save(path, resources=INLINE)

    html = path.read_text(encoding="utf-8")
    assert '"name":"xmarks.CanvasScatter"' in html
    assert 'static __qualified__ = "xmarks.CanvasScatter"' in html
