import importlib
import subprocess
import sys
from unittest.mock import Mock

import numpy as np
import pytest
import xarray as xr

from xmarks import ATTR_NAME, annotate, track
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
    assert calls.call_args.kwargs["inferred_axes"] == ("$value", "energy")
    assert calls.call_args.kwargs["x"] is None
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


def test_frame_callback_overrides_linked_source_and_can_clear_layer(backend, render_calls):
    calls, layers = render_calls
    sources = [_curve(2), _curve(3), None]
    selected = [sources[0], sources[1].to_dataset().assign(spare=sources[1] * 2), None]
    resolve = Mock(side_effect=lambda plot, element: selected[plot.current_key[0]])
    fallback = _curve(1)
    hook = annotation_hook(fallback, variable="signal", source_for_frame=resolve)

    dynamic = hv.DynamicMap(
        lambda index: hv.Curve(_curve(1)), kdims=["index"],
    ).redim.values(index=[0, 1, 2])
    dynamic = dynamic.opts(hooks=[hook], backend=backend)
    plot = hv.renderer(backend).get_plot(dynamic)
    native = _native_plot(plot, backend)
    calls.assert_called_once()
    resolve.assert_called()
    xr.testing.assert_identical(calls.call_args.args[1], sources[0])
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


def test_linked_multivariable_frames_use_plotted_variable(backend, render_calls):
    calls, layers = render_calls
    sources = [_curve(2), _curve(3)]

    def frame(index):
        source = sources[index]
        dataset = source.to_dataset().assign(spare=source * 2)
        return hv.Dataset(dataset).to(hv.Curve, "energy", "signal")

    dynamic = hv.DynamicMap(frame, kdims=["index"]).redim.values(index=[0, 1])
    plot = hv.renderer(backend).get_plot(
        dynamic.opts(hooks=[annotation_hook(_curve(1))], backend=backend),
    )
    xr.testing.assert_identical(calls.call_args.args[1], sources[0])
    plot.update((1,))
    xr.testing.assert_identical(layers[0].update.call_args.args[0], sources[1])


@pytest.mark.parametrize("kind", ["line", "scatter"])
def test_hvplot_selects_displayed_variable_with_hover_columns(backend, render_calls, kind):
    pytest.importorskip("hvplot.xarray")
    calls, _ = render_calls
    dataset = _curve(2).to_dataset().assign(extra=_curve(3))
    element = dataset.hvplot(x="energy", y="signal", kind=kind, hover_cols=["extra"])
    assert [dim.name for dim in element.vdims] == ["signal", "extra"]
    hv.renderer(backend).get_plot(element.opts(hooks=[annotation_hook(dataset)], backend=backend))
    calls.assert_called_once()
    xr.testing.assert_identical(calls.call_args.args[1], dataset["signal"])


def _assert_rule_positions(native, backend, expected):
    if backend == "bokeh":
        group, = _bokeh_layers(native)
        positions = [("x" if rule.dimension == "height" else "y", rule.location)
                     for rule in group.renderers]
    else:
        group, = native.artists
        positions = []
        for rule in group.get_children():
            if rule.get_xdata()[0] == rule.get_xdata()[1]:
                positions.append(("x", rule.get_xdata()[0]))
            else:
                positions.append(("y", rule.get_ydata()[0]))
    assert positions == expected


@pytest.mark.parametrize("source", ["callback", "dataset", "overlay"])
def test_dynamic_image_uses_marks_from_current_slice(backend, source):
    cube = xr.DataArray(
        np.zeros((3, 4, 5)), dims=("time", "y", "x"), name="signal",
        coords={"time": [10, 20, 30], "x": range(5), "y": range(4), "edge_x": ("time", [1, 2, np.nan])},
    )
    annotate(cube).rule("x", 3).rule("x", track("edge_x")).rule("y", 1, sel={"time": 20})
    if source == "callback":
        frames = hv.DynamicMap(
            lambda time: hv.Image(cube.sel(time=time), kdims=["x", "y"]), kdims="time",
        ).redim.values(time=[10, 20, 30])
    else:
        frames = hv.Dataset(cube).to(hv.Image, kdims=["x", "y"], dynamic=True)
        if source == "overlay":
            frames = frames * hv.Points([(1, 2)])
    plot = hv.renderer(backend).get_plot(frames.opts(hooks=[annotation_hook(cube)], backend=backend))
    native = _native_plot(plot, backend)
    _assert_rule_positions(native, backend, [("x", 3), ("x", 1)])
    plot.update((20,))
    _assert_rule_positions(native, backend, [("x", 3), ("x", 2), ("y", 1)])
    plot.update((30,))
    _assert_rule_positions(native, backend, [("x", 3)])
    plot.update((10,))
    _assert_rule_positions(native, backend, [("x", 3), ("x", 1)])


@pytest.mark.parametrize("changed", ["time", "edge", "unrelated"])
def test_overlay_only_requires_agreement_on_coordinates_used_by_marks(backend, changed):
    source = xr.DataArray(
        [[1, 2, 3], [4, 5, 6]], dims=("time", "energy"), name="signal",
        coords={"time": [1, 2], "energy": [1, 2, 3], "edge": ("time", [1, 2]), "unrelated": 1},
    )
    annotate(source).rule("energy", track("edge")).rule("energy", 3, sel={"time": 1})
    first = source.sel(time=1)
    second = first.assign_coords({changed: 2})
    overlay = hv.Curve(first, label="First") * hv.Curve(second, label="Second")
    plot = hv.renderer(backend).get_plot(
        overlay.opts(hooks=[annotation_hook(_curve(200))], backend=backend)
    )
    expected = [("x", 1), ("x", 3)] if changed == "unrelated" else [("x", 200), ("y", 15)]
    _assert_rule_positions(_native_plot(plot, backend), backend, expected)


@pytest.mark.parametrize("invert", [False, True])
def test_hvplot_multiseries_hook_uses_agreeing_subplot_axes(backend, render_calls, invert):
    pytest.importorskip("hvplot.xarray")
    _, layers = render_calls
    dataset = _curve().to_dataset().assign(extra=_curve(3))
    overlay = dataset.hvplot.line(x="energy", y=["signal", "extra"])
    hook = annotation_hook(dataset, variable="signal")
    plot = hv.renderer(backend).get_plot(overlay.opts(invert_axes=invert, hooks=[hook], backend=backend))

    skipped, = layers[0].skipped
    assert "'$value' is not displayed" in skipped.reason
    _assert_rule_positions(_native_plot(plot, backend), backend, [("y" if invert else "x", 200)])


def test_spikes_constant_height_requires_explicit_height_binding(backend, render_calls):
    _, layers = render_calls
    source = _curve()
    spikes = hv.Spikes(source).opts(spike_length=1, backend=backend)
    plot = hv.renderer(backend).get_plot(spikes.opts(hooks=[annotation_hook(source)], backend=backend))
    skipped, = layers[0].skipped
    assert "'$value' is not displayed" in skipped.reason
    _assert_rule_positions(_native_plot(plot, backend), backend, [("x", 200)])

    hook = annotation_hook(source, y=AxisBinding("$value", lambda value: value / 30))
    explicit = hv.renderer(backend).get_plot(spikes.opts(hooks=[hook], backend=backend))
    assert layers[-1].skipped == ()
    _assert_rule_positions(_native_plot(explicit, backend), backend, [("x", 200), ("y", 0.5)])


@pytest.mark.parametrize("invert", [False, True])
def test_hvplot_histogram_uses_sampled_variable(backend, invert):
    pytest.importorskip("hvplot.xarray")
    dataset = xr.Dataset({"signal": ("time", [10, 20, 30]), "signal_count": ("time", [100, 200, 300])})
    annotate(dataset, variable="signal").rule("$value", 20)
    annotate(dataset, variable="signal_count").rule("$value", 299)
    histogram = dataset.hvplot.hist(y="signal")
    assert histogram.vdims[0].name == "signal_count"

    plot = hv.renderer(backend).get_plot(
        histogram.opts(invert_axes=invert, hooks=[annotation_hook(dataset)], backend=backend),
    )
    _assert_rule_positions(_native_plot(plot, backend), backend, [("y" if invert else "x", 20)])


def test_computed_histogram_count_axis_requires_explicit_binding(backend, render_calls):
    _, layers = render_calls
    data = xr.DataArray(
        [10, 20, 30], dims="time", coords={"time": [1, 2, 3], "signal_count": ("time", [80, 81, 82])},
        name="signal",
    )
    annotate(data).rule("$value", 20).rule("signal_count", 81)
    histogram = hv.operation.histogram(hv.Curve(data, kdims="time", vdims="signal"), dimension="signal")

    renderer = hv.renderer(backend)
    plot = renderer.get_plot(histogram.opts(hooks=[annotation_hook(data)], backend=backend))
    _assert_rule_positions(_native_plot(plot, backend), backend, [("x", 20)])
    skipped, = layers[0].skipped
    assert "'signal_count' is not displayed" in skipped.reason

    hook = annotation_hook(data, y=AxisBinding("signal_count", lambda value: value - 80))
    explicit = renderer.get_plot(histogram.opts(hooks=[hook], backend=backend))
    _assert_rule_positions(_native_plot(explicit, backend), backend, [("x", 20), ("y", 1)])


def test_prebinned_histogram_selects_annotated_counts(backend):
    dataset = xr.Dataset({"counts": ("time", [10, 20, 30]), "other": ("time", [100, 200, 300])})
    annotate(dataset, variable="counts").rule("$value", 15)
    histogram = hv.Histogram(([0, 1, 2, 3], dataset.counts.values), kdims="time", vdims="counts")

    plot = hv.renderer(backend).get_plot(histogram.opts(hooks=[annotation_hook(dataset)], backend=backend))
    _assert_rule_positions(_native_plot(plot, backend), backend, [("y", 15)])


def test_batched_overlay_draws_one_layer_using_its_member_axes():
    pytest.importorskip("bokeh")
    hv.extension("bokeh")
    source = _curve()
    overlay = hv.NdOverlay({1: hv.Curve(source), 2: hv.Curve(source + 1)}, kdims="group")
    hook = annotation_hook(source)
    plot = hv.renderer("bokeh").get_plot(overlay.opts(batched=True, show_legend=False, hooks=[hook]))
    assert plot.batched
    _assert_rule_positions(plot.state, "bokeh", [("x", 200), ("y", 15)])


def test_final_overlay_axes_follow_members_in_the_current_frame(backend):
    source = _curve()
    a = hv.Curve(source, label="A")
    b = hv.Curve(source.rename("other"), label="B")
    dynamic = hv.DynamicMap(lambda k: hv.Overlay([a] if k else [a, b]), kdims="k").redim.values(k=[0, 1])
    plot = hv.renderer(backend).get_plot(dynamic.opts(hooks=[annotation_hook(source)], backend=backend))
    native = _native_plot(plot, backend)
    _assert_rule_positions(native, backend, [("x", 200)])
    plot.update((1,))
    _assert_rule_positions(native, backend, [("x", 200), ("y", 15)])
    plot.update((0,))
    _assert_rule_positions(native, backend, [("x", 200)])


@pytest.mark.parametrize("shared_dataset", [True, False])
def test_final_overlay_uses_current_acquisition(backend, shared_dataset):
    def frame(index):
        signal = _curve(100 * (index + 1)).copy(data=[index, 20, 30])
        source = signal.to_dataset().assign(reference=_curve(900)).assign_coords(energy=[100, 200, 300])
        other = source if shared_dataset else source.assign(signal=source.reference)
        reference = hv.Curve(other, "energy", "reference")
        return reference * hv.Curve(source, "energy", "signal")

    frames = hv.DynamicMap(frame, kdims="index").redim.values(index=[0, 1, 2])
    initial = _curve(100).to_dataset()
    hook = annotation_hook(initial, variable="signal")
    plot = hv.renderer(backend).get_plot(frames.opts(hooks=[hook], backend=backend))
    for index in (0, 1, 2):
        plot.update((index,))
        assert plot.current_frame.values()[1].dimension_values("signal")[0] == index
        _assert_rule_positions(_native_plot(plot, backend), backend, [("x", 100 * (index + 1))])


def test_final_overlay_uses_fallback_when_plotted_sources_are_ambiguous(backend):
    overlay = hv.Curve(_curve(100), label="First") * hv.Curve(_curve(200), label="Second")
    plot = hv.renderer(backend).get_plot(
        overlay.opts(hooks=[annotation_hook(_curve(300))], backend=backend)
    )
    _assert_rule_positions(_native_plot(plot, backend), backend, [("x", 300), ("y", 15)])


def test_final_overlay_uses_current_source_shared_by_curve_and_scatter(backend, caplog):
    def frame(index):
        source = _curve(index + 1)
        if index == 3:
            source.attrs[ATTR_NAME] = []
        return hv.Curve(source) * hv.Scatter(source)

    frames = hv.DynamicMap(frame, kdims="index").redim.values(index=[0, 1, 2, 3])
    plot = hv.renderer(backend).get_plot(frames.opts(hooks=[annotation_hook(_curve(1))], backend=backend))
    native = _native_plot(plot, backend)
    for index in (0, 1, 2):
        plot.update((index,))
        _assert_rule_positions(native, backend, [("x", index + 1), ("y", 15)])

    plot.update((3,))
    assert "must be a JSON string" in caplog.text
    assert not (native.artists if backend == "matplotlib" else _bokeh_layers(native))
    plot.update((0,))
    _assert_rule_positions(native, backend, [("x", 1), ("y", 15)])


def test_matplotlib_compound_bar_axis_skips_category_rule():
    pytest.importorskip("matplotlib")
    hv.extension("matplotlib")
    source = _curve(dim="category").assign_coords(category=[100, 200, 300])
    bars = hv.Bars([(100, "a", 10), (200, "a", 20), (300, "a", 30)], ["category", "group"], "signal")
    plot = hv.renderer("matplotlib").get_plot(bars.opts(hooks=[annotation_hook(source)], backend="matplotlib"))
    _assert_rule_positions(_native_plot(plot, "matplotlib"), "matplotlib", [("y", 15)])


def test_overlay_hides_and_restores_only_the_missing_curves_annotations(backend):
    def curve(name, value):
        source = xr.DataArray([1, 2, 3], dims="x", coords={"x": [0, 1, 2]}, name=name.lower())
        annotate(source).rule("x", value, label=name)
        return hv.Curve(source, label=name).opts(hooks=[annotation_hook(source)], backend=backend)

    a, b = curve("A", 0.5), curve("B", 1.5)
    frames = hv.DynamicMap(
        lambda k: hv.Overlay([a] if k == 1 else [a, b]), kdims="k",
    ).redim.values(k=[0, 1, 2])
    plot = hv.renderer(backend).get_plot(frames)
    axis = _native_plot(plot, backend)

    def visible_marks():
        shown = []
        if backend == "bokeh":
            for group in _bokeh_layers(axis):
                if group.visible:
                    for child in group.renderers:
                        if child.visible:
                            shown.append(child.text.text if hasattr(child, "text") else child.location)
        else:
            for group in axis.artists:
                if group.get_visible():
                    for child in group.get_children():
                        shown.append(child.get_text() if hasattr(child, "get_text") else child.get_xdata()[0])
        return shown

    assert visible_marks() == [0.5, "A", 1.5, "B"]
    plot.update((1,))
    assert visible_marks() == [0.5, "A"]
    plot.update((2,))
    assert visible_marks() == [0.5, "A", 1.5, "B"]


def test_static_hidden_curve_hides_its_annotations(backend, caplog):
    source = _curve(2)
    annotate(source).rule("energy", 2.5, label="hidden")
    curve = hv.Curve(source).opts(visible=False, hooks=[annotation_hook(source)], backend=backend)
    plot = hv.renderer(backend).get_plot(curve)
    if backend == "bokeh":
        from bokeh.embed import file_html
        from bokeh.resources import CDN

        assert not plot.handles["glyph_renderer"].visible
        group, = _bokeh_layers(plot.state)
        assert not any(child.visible for child in group.renderers)
        file_html(plot.state, CDN)
        assert "trying to use real Python" not in caplog.text
    else:
        assert not plot.handles["artist"].get_visible()
        group, = plot.handles["axis"].artists
        assert not group.get_visible()


def test_empty_first_bokeh_frame_includes_later_glyphs_in_server_bundle():
    pytest.importorskip("bokeh")
    # Model registration is process-wide. Other tests may already have loaded the adapter.
    code = """
import holoviews as hv
import xarray as xr
from bokeh.embed.bundle import bundle_for_objs_and_resources
from bokeh.resources import Resources
from xmarks import annotate
from xmarks.renderers.holoviews import annotation_hook

hv.extension("bokeh")
source = xr.DataArray([1, 2], dims="x", name="signal")
annotate(source).point(("x", "$value"), (0, 1))
hook = annotation_hook(source, source_for_frame=lambda p, e: source if p.current_key == (1,) else None)
frames = hv.DynamicMap(lambda k: hv.Curve(source), kdims="k").redim.values(k=[0, 1])
plot = hv.renderer("bokeh").get_plot(frames.opts(hooks=[hook]))
assert all(r.name != "xmarks-layer" for r in plot.state.renderers)
bundle = bundle_for_objs_and_resources(None, Resources(mode="server"))
assert any("/extensions/xmarks/xmarks.js" in str(url) for url in bundle.js_files)
plot.update((1,))
layer, = (r for r in plot.state.renderers if r.name == "xmarks-layer")
assert layer.renderers[0].glyph.__qualified_model__ == "xmarks.CanvasScatter"
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_bokeh_secondary_range_used_for_geometry_labels_and_log_domain():
    pytest.importorskip("bokeh")
    hv.extension("bokeh")
    source = xr.DataArray([300, 400, 500], dims="x", coords={"x": [1, 2, 3]}, name="b")
    annotate(source).rule("$value", 400, label="threshold").rule("$value", -1)
    annotate(source).point(("x", "$value"), (2, 400))
    secondary = hv.Curve(source).opts(logy=True, hooks=[annotation_hook(source)], backend="bokeh")
    overlay = (hv.Curve((source / 300).rename("a")) * secondary).opts(multi_y=True, backend="bokeh")
    plot = hv.renderer("bokeh").get_plot(overlay)

    layer, = _bokeh_layers(plot.state)
    rule, point, label = layer.renderers
    assert rule.location == label.y == 400
    assert point.data_source.data["y"] == (400,)
    assert all(child.y_range_name == "b" for child in layer.renderers)
    assert plot.state.extra_y_ranges["b"].start < rule.location < plot.state.extra_y_ranges["b"].end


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


@pytest.mark.parametrize("failure", ["metadata", "callback"])
def test_dynamic_failure_clears_previous_layer_and_warns(backend, render_calls, caplog, failure):
    _, layers = render_calls
    source = _curve()
    malformed = source.assign_attrs({ATTR_NAME: "not JSON"})
    frames = hv.DynamicMap(
        lambda index: hv.Curve([source, malformed][index]), kdims=["index"],
    ).redim.values(index=[0, 1])

    def lookup(plot, element):
        return {(0,): source}[plot.current_key]

    hook = annotation_hook(source, source_for_frame=lookup if failure == "callback" else None)
    frames = frames.opts(hooks=[hook], backend=backend)
    plot = hv.renderer(backend).get_plot(frames)
    native = _native_plot(plot, backend)

    plot.update((1,))
    layers[0].remove.assert_called_once_with()
    assert "could not be applied" in caplog.text
    assert ("JSON" if failure == "metadata" else "(1,)") in caplog.text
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
    hooked = raster.opts(hooks=[annotation_hook(sources[0])], backend=backend)
    plot = hv.renderer(backend).get_plot(hooked)
    assert isinstance(plot.current_frame, hv.RGB if operation == "datashade" else hv.Image)
    assert calls.call_args.kwargs["inferred_axes"] == ("energy", "$value")
    xr.testing.assert_identical(calls.call_args.args[1], sources[0])
    hook_layer = layers[0]
    plot.update((1,))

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


@pytest.mark.parametrize("use_callback", [False, True])
@pytest.mark.parametrize("operation, collision", [("datashade", "R"), ("rasterize", "Count")])
def test_rasterized_curve_ignores_generated_dims(backend, render_calls, use_callback, operation, collision):
    pytest.importorskip("datashader")
    from holoviews.operation import datashader

    calls, layers = render_calls
    dataset = _curve(2).to_dataset().assign({collision: _curve(3)})
    curve = hv.Dataset(dataset).to(hv.Curve, "energy", "signal")
    raster = getattr(datashader, operation)(curve, width=12, height=10, dynamic=False, vdim_prefix="")
    assert raster.vdims[0].name == collision
    resolve = (lambda plot, element: dataset) if use_callback else None
    hook = annotation_hook(_curve(1), source_for_frame=resolve)
    plot = hv.renderer(backend).get_plot(raster.opts(hooks=[hook], backend=backend))

    xr.testing.assert_identical(calls.call_args.args[1], dataset["signal"])
    assert layers[0].skipped == ()
    native = _native_plot(plot, backend)
    if backend == "matplotlib":
        assert native.artists[0].get_children()[0].get_xdata() == (2, 2)
    else:
        layer, = _bokeh_layers(native)
        assert layer.renderers[0].location == 2


def test_datashaded_curve_without_linked_xarray_uses_the_supplied_dataset(backend, render_calls):
    pytest.importorskip("datashader")
    from holoviews.operation.datashader import datashade

    calls, layers = render_calls
    source = _curve(2)
    owner = source.to_dataset().assign(R=_curve(3))
    curve = hv.Curve((source.energy.values, source.values), kdims="energy", vdims="signal")
    shaded = datashade(curve, width=12, height=10, dynamic=False)
    hv.renderer(backend).get_plot(shaded.opts(hooks=[annotation_hook(owner)], backend=backend))

    xr.testing.assert_identical(calls.call_args.args[1], source)
    assert layers[0].skipped == ()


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
