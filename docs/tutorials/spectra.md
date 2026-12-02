# Spectra and time series

Use named coordinates for features along a measurement axis and `$value` for the measured quantity. A rule or band spans the entire visible frame along the other axis.

## Spectrum: edges, integration windows and thresholds

```python
import numpy as np
import xarray as xr
from xmarks import annotate, get_annotations

energy = np.linspace(8, 12, 400)
spectrum = xr.DataArray(np.exp(-((energy - 9.5) / 0.3)**2),
                        dims="energy", coords={"energy": energy},
                        name="intensity")
spectrum.energy.attrs["units"] = "keV"

(annotate(spectrum)
 .rule("energy", 9.5, id="edge", label="Absorption edge",
       stroke_color="#D55E00", stroke_dash="dashed")
 .band("energy", (9.3, 9.7), label="Integration window",
       fill_color="#0072B2", fill_opacity=0.15)
 .rule("$value", 0.8, label="Threshold")
 .point(("energy", "$value"), (9.5, 1.0),
        label="Peak", marker="cross", size=12))
assert len(get_annotations(spectrum)["annotations"]) == 4
```

![Illustrative spectrum with a vertical rule, shaded integration window, horizontal threshold and peak marker](../assets/spectrum.svg)

*Diagram of the rule, integration window, threshold, and peak.*

A point's position is explicit: the library does not snap it to the nearest sample or calculate a peak. Use scientific calculations first if you need a detected maximum.

## Datetime coordinates

```python
from datetime import datetime, timezone

time = np.array(["2026-01-01T10:00", "2026-01-01T11:00"], dtype="datetime64[m]")
series = xr.DataArray([0.4, 0.7], dims="time", coords={"time": time})
(annotate(series)
 .rule("time", np.datetime64("2026-01-01T10:30"), label="Trigger")
 .band("time", ("2026-01-01T10:10:00Z", "2026-01-01T10:20:00Z"))
 .point(("time", "$value"), (datetime(2026, 1, 1, 11, tzinfo=timezone.utc), 0.7)))
assert get_annotations(series)["annotations"][0]["value"] == "2026-01-01T10:30:00Z"
```

## Relative delays

```python
delay = xr.DataArray([0.1, 1.0, 0.2], dims="delay",
                     coords={"delay": np.array([-5, 0, 5], dtype="timedelta64[ns]")})
annotate(delay).band("delay", (np.timedelta64(-2, "ns"), np.timedelta64(2, "ns")),
                     label="Around time zero")
assert get_annotations(delay)["annotations"][0]["range"] == [-2e-9, 2e-9]
```

Duration values in serialized JSON are seconds, independent of the dtype or displayed unit. A plain number `2` means two seconds, not two nanoseconds. See [coordinate semantics](../reference/coordinates.md) for precise rules.

To plot the same delay values in picoseconds, use the same conversion for the annotations.

```python
# Requires matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from xmarks.renderers import AxisBinding
from xmarks.renderers.matplotlib import render_annotations

fig = Figure()
FigureCanvasAgg(fig)
ax = fig.subplots()
ax.plot(delay.delay.values / np.timedelta64(1, "ps"), delay.values)
ax.set_xlabel("Delay (ps)")
layer = render_annotations(
    ax, delay, x=AxisBinding("delay", convert=lambda seconds: seconds * 1e12)
)
assert not layer.skipped
fig.canvas.draw()
```

## Exporting and displaying

The annotated array can be saved using ordinary xarray I/O (see [persistence](persistence.md)). To draw the annotations, use `energy` and `$value` as displayed axes and pass the annotated spectrum to an adapter. See [rendering annotations](rendering.md).
