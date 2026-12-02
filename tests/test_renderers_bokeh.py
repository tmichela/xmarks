import os

import numpy as np
import pytest
import xarray as xr

pytest.importorskip("bokeh")

from bokeh.embed import file_html
from bokeh.layouts import column
from bokeh.models import (
    Arrow,
    BoxAnnotation,
    DataRange1d,
    GlyphRenderer,
    Label,
    Node,
    PlainText,
    PolyAnnotation,
    Segment,
    Span,
)
from bokeh.plotting import figure
from bokeh.resources import INLINE

from xmarks import ATTR_NAME, AnnotationError, annotate
from xmarks.renderers import AxisBinding
from xmarks.renderers.bokeh import render_annotations

COORDS = ("x", "$value")
LITERAL = '<b>xmarks & $x$</b>'


def _data():
    return xr.DataArray([0.0, 10.0], dims="x", coords={"x": [0.0, 10.0]}, name="signal")


def _mixed_annotations(reverse=False):
    obj = _data()
    marks = annotate(obj)
    marks.rule("$value", 2, stroke_color="#dd0000", stroke_width=15, label="right edge",
               label_style={"offset": [-3, 5]})
    marks.rectangle(COORDS, [(2, 1), (8, 3)], fill_color="#00a000", fill_opacity=1, stroke_width=0)
    marks.arrow(COORDS, (3, 2), (8, 2), stroke_color="#6e00aa", stroke_width=8, head_size=12)
    marks.segment(COORDS, (4, 2), (6, 2), stroke_color="#ffaa00", stroke_width=6)
    marks.point(COORDS, (5, 2), size=18, fill_color="#00eeee", stroke_width=0)
    if reverse:
        geometries = marks.document["annotations"]
        marks.clear().extend(geometries[::-1])
    marks.band("x", [0.2, 0.6], stroke_width=0, fill_color="#333399", fill_opacity=1,
               label="top edge", label_style={"offset": [3, -12]})
    marks.ellipse(COORDS, (8.5, 6), (0.5, 0.7), angle_deg=20,
                  stroke_width=0, fill_color="#aa4499", fill_opacity=1)
    marks.polygon(COORDS, [(7, 7), (8, 7), (7.5, 8)], stroke_width=0,
                   fill_color="#99dd22", fill_opacity=1)
    marks.polyline(COORDS, [(1, 5), (4, 7), (7, 5)], stroke_color="#804000",
                   stroke_width=4, stroke_dash="dashed")
    marks.text(COORDS, (1, 9), LITERAL, label_style={"font_size": 14})
    return obj


def test_model_mapping_and_layer_lifecycle():
    plot = figure()
    science = plot.line([0, 10], [0, 10])
    obj = _mixed_annotations()
    layer = render_annotations(plot, obj.to_dataset(), variable="signal")
    assert layer.skipped == ()
    owner = plot.renderers[1]
    assert isinstance(owner, Span) and owner.location is None and owner.level == "annotation"
    children = owner.renderers
    assert [type(child) for child in children] == [
        Span, BoxAnnotation, Arrow, GlyphRenderer, GlyphRenderer, BoxAnnotation,
        PolyAnnotation, PolyAnnotation, GlyphRenderer, Label, Label, Label,
    ]
    assert children[0].dimension == "width"
    assert children[1].line_color is None
    assert children[2].end.size == 12
    assert isinstance(children[3].glyph, Segment)
    assert children[4].glyph.__qualified_model__ == "xmarks.CanvasScatter"
    assert children[4].glyph.size == 18
    assert isinstance(children[5].bottom, Node)
    assert (children[5].bottom.target, children[5].bottom.symbol) == ("frame", "bottom")
    assert len(children[6].xs) == 128
    assert children[8].glyph.__qualified_model__ == "xmarks.CanvasLine"
    assert (children[9].x.target, children[9].x.symbol) == ("frame", "right")
    assert (children[10].y.target, children[10].y.symbol) == ("frame", "top")
    assert children[10].y_offset == -12
    assert isinstance(children[11].text, PlainText)
    assert children[11].text.text == LITERAL
    assert children[11].text_font_size == "14px"

    other = render_annotations(plot, obj)
    unrelated = plot.renderers[-1]
    layer.set_visible(False)
    assert not owner.visible and unrelated.visible
    layer.update(obj)
    replacement = plot.renderers[1]
    assert replacement is not owner and not replacement.visible
    assert plot.renderers == [science, replacement, unrelated]
    assert owner not in plot.references()

    obj.attrs[ATTR_NAME] = '{'
    with pytest.raises(AnnotationError):
        layer.update(obj)
    assert plot.renderers == [science, replacement, unrelated]
    layer.set_visible(True)
    assert replacement.visible
    layer.remove()
    layer.remove()
    assert plot.renderers == [science, unrelated]
    layer.update(_data())
    assert plot.renderers == [science, unrelated]
    other.remove()
    assert plot.renderers == [science]


def test_axis_transforms_and_diagnostics():
    obj = _data()
    annotate(obj).point(COORDS, (2, 3), id="point").rule("x", 0, id="zero")
    plot = figure(x_axis_type="log", y_range=(10, 0))
    layer = render_annotations(plot, obj)
    assert [entry.id for entry in layer.skipped] == ["zero"]
    assert "positive" in layer.skipped[0].reason
    assert plot.renderers[0].renderers[0].data_source.data == {"x": (2.0,), "y": (3.0,)}

    swapped = figure()
    render_annotations(swapped, obj, x="$value", y=AxisBinding("x", lambda value: value + 5))
    point, rule = swapped.renderers[0].renderers
    assert point.data_source.data == {"x": (3.0,), "y": (7.0,)}
    assert rule.location == 5 and rule.dimension == "width"

    categorical = figure(x_range=["a", "b"])
    layer = render_annotations(categorical, obj)
    assert [entry.id for entry in layer.skipped] == ["point", "zero"]
    assert all("categorical" in entry.reason for entry in layer.skipped)
    assert not categorical.renderers


def test_native_temporal_coordinates():
    times = np.array(["1969-12-31T23:59:59.998500", "2100-01-01"], dtype="datetime64[us]")
    delays = np.array([1500, 2500], dtype="timedelta64[us]")
    obj = xr.DataArray(delays, dims="time", coords={"time": times})
    annotate(obj).point(("time", "$value"), (times[0], delays[0]))
    plot = figure(x_axis_type="datetime")
    render_annotations(plot, obj)
    assert plot.renderers[0].renderers[0].data_source.data == {"x": (-1.5,), "y": (1.5,)}
    converted = figure()
    render_annotations(converted, obj, y=AxisBinding("$value", lambda seconds: seconds * 1e6))
    assert converted.renderers[0].renderers[0].data_source.data["y"] == (1500.0,)


@pytest.fixture(scope="module")
def chromium():
    required = os.environ.get("XMARKS_REQUIRE_BROWSER") == "1"

    def unavailable(reason):
        if required:
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)

    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        unavailable(f"Playwright unavailable: {exc}")

    executable = os.environ.get("XMARKS_CHROMIUM_PATH")
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=executable,
                args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"],
            )
            yield browser
            browser.close()
    except Error as exc:
        unavailable(f"Chromium unavailable: {exc}")


@pytest.fixture
def bokeh_page(chromium, tmp_path):
    page = chromium.new_page(device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def show(*plots):
        html = tmp_path / "annotations.html"
        html.write_text(file_html(column(*plots), INLINE, title="xmarks test"), encoding="utf-8")
        page.goto(html.as_uri())
        page.wait_for_function("""() => {
            const root = window.Bokeh && Object.values(Bokeh.index)[0];
            return root?.model.document.is_idle;
        }""")
        page.evaluate("""() => {
            const root = Object.values(Bokeh.index)[0];
            window.plotView = name => root.views.find_one(root.model.document.get_model_by_name(name));
        }""")
        return page

    yield show
    page.close()
    assert errors == []


def _plot(name, **options):
    plot = figure(name=name, width=320, height=260, toolbar_location=None, tools="", **options)
    plot.grid.visible = False
    return plot


def test_browser_draw_order_and_vector_export(bokeh_page):
    plots = []
    for backend in ("canvas", "webgl", "svg"):
        for reverse in (False, True) if backend != "svg" else (False,):
            name = backend + ("-reverse" if reverse else "")
            plot = _plot(name, output_backend=backend, x_range=(0, 10), y_range=(0, 10))
            plot.image_rgba(image=[np.array([[0xffb0b0b0]], dtype=np.uint32)], x=0, y=0, dw=10, dh=10)
            plot.scatter([9], [9], size=20, color="#0000ff", name="science")
            render_annotations(plot, _mixed_annotations(reverse))
            plots.append(plot)

    page = bokeh_page(*plots)
    for name in ("canvas", "canvas-reverse", "webgl", "webgl-reverse"):
        result = page.evaluate("""name => {
            const view = plotView(name);
            const canvas = view.canvas_view;
            const layer = view.computed_renderer_views.find(rv => rv.model.name === 'xmarks-layer');
            const ctx = canvas.primary.ctx;
            const pixel = (x, y) => Array.from(ctx.getImageData(
                Math.round(view.frame.x_scale.compute(x)),
                Math.round(view.frame.y_scale.compute(y)), 1, 1).data).slice(0, 3);
            const picks = [[1, 2], [2.5, 2], [3.5, 2], [4.5, 2], [5, 2], [8.5, 6],
                           [7.5, 7.3], [0.4, 8], [9, 9], [8.5, 8.5], [4, 5]];
            const dash = Array.from({length: 48}, (_, i) => {
                const x = 1.15 + i * 0.12;
                const y = 7 - Math.abs(4 - x) * 2/3;
                return pixel(x, y).join(',');
            });
            const science = view.computed_renderer_views.find(rv => rv.model.name === 'science');
            return {pixels: picks.map(([x, y]) => pixel(x, y)), dash,
                    actualWebGL: canvas.webgl != null && science.has_webgl,
                    annotationWebGL: layer.computed_renderer_views.some(rv => rv.has_webgl)};
        }""", name)
        upper_colors = [[221, 0, 0], [0, 160, 0], [110, 0, 170], [255, 170, 0], [0, 238, 238]]
        if name.endswith("-reverse"):
            upper_colors = [upper_colors[0]] * 5
        assert result["pixels"] == [
            *upper_colors, [170, 68, 153], [153, 221, 34], [51, 51, 153],
            [0, 0, 255], [176, 176, 176], [176, 176, 176],
        ], name
        assert result["actualWebGL"] == name.startswith("webgl")
        assert not result["annotationWebGL"]
        assert {"128,64,0", "176,176,176"} <= set(result["dash"])

    for name in ("svg", "webgl"):
        ink = page.evaluate("""name => {
            const view = plotView(name);
            const svg = name === 'svg' ? view.canvas_view.primary.canvas : view.export('svg', false).canvas;
            const paths = [...svg.querySelectorAll('path[d]')];
            const text = [...svg.querySelectorAll('text')].map(el => el.textContent);
            const dashPath = paths.find(el => el.getAttribute('stroke') === '#804000');
            const point = paths.find(el => el.getAttribute('fill') === 'rgb(0,238,238)');
            return {text, images: svg.querySelectorAll('image').length,
                    invalid: paths.some(el => /NaN|Infinity/.test(el.getAttribute('d'))),
                    dash: dashPath?.getAttribute('stroke-dasharray'),
                    path: dashPath?.getAttribute('d'), point: point?.getAttribute('d')};
        }""", name)
        assert LITERAL in ink["text"]
        assert ink["images"] >= 1
        assert not ink["invalid"]
        assert ink["dash"] and ink["path"].count("L ") == 2 and "Z" not in ink["path"]
        assert "A 9 9" in ink["point"]

    page.evaluate("""() => {
        const plot = plotView('canvas').model;
        plot.width = 410;
        plot.x_range.setv({start: 10, end: 0});
        plot.y_range.setv({start: 9, end: 1});
    }""")
    page.wait_for_function("""() => {
        const view = plotView('canvas');
        return view.frame.bbox.width > 330 && view.frame.x_scale.compute(0) > view.frame.x_scale.compute(10);
    }""")
    measurements = page.evaluate("""() => {
        const view = plotView('canvas');
        const layer = view.computed_renderer_views.find(rv => rv.model.name === 'xmarks-layer');
        const {bbox, x_scale, y_scale} = view.frame;
        const [right, top] = layer.computed_renderer_views.slice(-3, -1);
        const ctx = view.canvas_view.primary.ctx;
        const color = (x, y) => Array.from(ctx.getImageData(
            Math.round(x_scale.compute(x)), Math.round(y_scale.compute(y)), 1, 1).data).slice(0, 3);
        return {offsets: [right.origin.sx - bbox.right, right.origin.sy - y_scale.compute(2),
                          top.origin.sx - x_scale.compute(0.4), top.origin.sy - bbox.top],
                band: color(0.4, 7), box: color(6.6, 2.5)};
    }""")
    assert measurements["offsets"] == pytest.approx([-3, -5, 3, 12])
    assert measurements["band"] == [51, 51, 153]
    assert measurements["box"] == [0, 160, 0]


def test_browser_shared_and_explicit_ranges(bokeh_page):
    shared = DataRange1d(range_padding=0)
    a = _plot("a", x_range=shared, y_range=DataRange1d(range_padding=0))
    b = _plot("b", x_range=shared, y_range=DataRange1d(range_padding=0))
    a.line([0, 10], [0, 10], name="a-data")
    b.line([20, 30], [20, 30], name="b-data")
    obj = _data()
    annotate(obj).rectangle(COORDS, [(-10000, -20000), (10000, 20000)]).polyline(
        COORDS, [(-30000, -40000), (30000, 40000)],
    ).polygon(COORDS, [(50000, 60000), (60000, 60000), (55000, 65000)])
    render_annotations(a, obj)

    explicit = _plot("explicit", x_range=DataRange1d(range_padding=0), y_range=(5, 0))
    selected = explicit.line([10, 20], [1, 2], name="selected")
    explicit.line([30, 40], [1, 2])
    explicit.x_range.renderers = [selected]
    obj2 = _data()
    annotate(obj2).band("x", [-90000, 90000])
    render_annotations(explicit, obj2)

    page = bokeh_page(a, b, explicit)
    page.evaluate("""() => {
        const a = plotView('a').model;
        const b = plotView('b').model;
        const explicit = plotView('explicit').model;
        const range = p => [p.x_range.start, p.x_range.end, p.y_range.start, p.y_range.end];
        const owner = a.renderers.at(-1);
        const {Span} = Bokeh.require('models/annotations/span');
        window.snapshot = () => ({a: range(a), b: range(b), explicit: range(explicit),
            automatic: a.x_range.renderers.length, explicitRenderers: explicit.x_range.renderers.map(r => r.name),
            owners: a.renderers.filter(r => r.name === 'xmarks-layer').length});
        window.stream = () => b.renderers[0].data_source.stream({x: [60], y: [60]});
        window.replace = () => {
            const fresh = new Span({name: owner.name, location: null, level: owner.level,
                                    renderers: plotView('explicit').model.renderers.at(-1).renderers});
            const {GlyphRenderer} = Bokeh.require('models/renderers/glyph_renderer');
            const {Line} = Bokeh.require('models/glyphs/line');
            const {ColumnDataSource} = Bokeh.require('models/sources/column_data_source');
            b.renderers = [...b.renderers, new GlyphRenderer({glyph: new Line({x: {field: 'x'}, y: {field: 'y'}}),
                data_source: new ColumnDataSource({data: {x: [70, 90], y: [3, 7]}})})];
            a.renderers = a.renderers.map(renderer => renderer === owner ? fresh : renderer);
        };
        window.remove = () => {
            a.renderers = a.renderers.slice(0, -1);
            b.renderers = b.renderers.slice(0, -1);
        };
        window.reset = () => {
            a.reset.emit();
            b.reset.emit();
        };
    }""")

    def check(a_range, b_range, owners=1):
        page.wait_for_function("""end => snapshot().b[1] === end""", arg=b_range[1])
        assert page.evaluate("snapshot()") == {
            "a": a_range, "b": b_range, "explicit": [10, 20, 5, 0],
            "automatic": 0, "explicitRenderers": ["selected"], "owners": owners,
        }

    check([0, 30, 0, 10], [0, 30, 20, 30])
    page.evaluate("stream()")
    check([0, 60, 0, 10], [0, 60, 20, 60])
    page.evaluate("replace()")
    check([0, 90, 0, 10], [0, 90, 3, 60])
    page.evaluate("remove()")
    page.wait_for_function("""() =>
        !plotView('a').computed_renderer_views.some(rv => rv.model.name === 'xmarks-layer') &&
        plotView('b').auto_ranged_renderers.length === 1""")
    page.evaluate("reset()")
    check([0, 60, 0, 10], [0, 60, 20, 60], owners=0)
