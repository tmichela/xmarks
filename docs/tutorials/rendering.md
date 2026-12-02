# Render annotations on an existing plot

Create the scientific plot with your plotting library and pass the annotated xarray object to an xmarks adapter. The examples below share one spectrum.

```python
import numpy as np
import xarray as xr
from xmarks import annotate

energy = np.linspace(8, 12, 400)
spectrum = xr.DataArray(
    np.exp(-((energy - 9.5) / 0.3)**2),
    dims="energy",
    coords={"energy": energy},
    name="intensity",
)
(annotate(spectrum)
 .band("energy", (9.3, 9.7), label="Integration window")
 .rule("energy", 9.5, label="Absorption edge", stroke_color="#D55E00")
 .point(("energy", "$value"), (9.5, 1.0), marker="cross", size=12))
```

See the [rendering reference](../reference/rendering.md) for installation, axis bindings and the layer API.

## Bokeh

Build the figure first, then attach the annotations. This example saves a standalone HTML file in the current directory.

```python
# Requires bokeh
from bokeh.resources import INLINE
from bokeh.plotting import figure, save
from xmarks.renderers.bokeh import render_annotations

plot = figure(x_axis_label="Energy (keV)", y_axis_label="Intensity")
plot.line(spectrum.energy.values, spectrum.values)
layer = render_annotations(plot, spectrum)
assert not layer.skipped
save(plot, filename="annotated-spectrum.html", resources=INLINE, title="Annotated spectrum")
```

## Matplotlib

Use the `Axes` that contains the existing plot. The example uses Agg to run headlessly and saves a vector SVG.

```python
# Requires matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from xmarks.renderers.matplotlib import render_annotations

fig = Figure()
FigureCanvasAgg(fig)
ax = fig.subplots()
spectrum.plot.line(ax=ax)
layer = render_annotations(ax, spectrum, x="energy", y="$value")
assert not layer.skipped
fig.savefig("annotated-spectrum.svg")
```

## HoloViews and hvPlot

Install hvPlot alongside the HoloViews extra. In a fresh notebook, import the xmarks Bokeh adapter before hvPlot so the notebook loads the custom glyphs. Attach the hook to the final HoloViews object and display that object in a notebook or a Panel pane.

```python
# Requires holoviews and hvplot
import holoviews as hv
import xmarks.renderers.bokeh
import hvplot.xarray  # registers the xarray .hvplot accessor
from xmarks.renderers.holoviews import annotation_hook

hv.extension("bokeh")
view = spectrum.hvplot.line(x="energy").opts(hooks=[annotation_hook(spectrum)])
plot = hv.render(view, backend="bokeh")
```

Display `view` in a notebook or call `hv.render()` in a script to obtain the Bokeh figure. To keep annotations separate from a rasterized curve, attach the hook after enabling rasterization. This example also requires Datashader.

```python
# Requires holoviews and hvplot and datashader
import holoviews as hv
import xmarks.renderers.bokeh
import hvplot.xarray
from xmarks.renderers.holoviews import annotation_hook

hv.extension("bokeh")
rasterized = spectrum.hvplot.line(x="energy", rasterize=True).opts(
    hooks=[annotation_hook(spectrum)]
)
plot = hv.render(rasterized, backend="bokeh")
```

## Gallery

Each panel shows one annotation drawn by the Matplotlib adapter over the same detector image. The underlying data are rasterized and the annotations remain vector geometry and text.

![Ten annotated detector plots showing rule, band, point, segment, arrow, rectangle, ellipse, polygon, polyline, and text](../assets/annotation-gallery.svg)

To reproduce the SVG, run the gallery generator from the source checkout.

```sh
python -m pip install -e '.[matplotlib]'
python examples/render_gallery.py
```
