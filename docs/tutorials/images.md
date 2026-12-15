# Images and regions of interest

Images usually have two spatial dimensions. Pass the coordinate names in geometry order, not necessarily the order of the DataArray dimensions. If a dimension has no coordinate array, positions use its zero-based index.

## Annotate an image

```python
import numpy as np
import xarray as xr
from xmarks import annotate, get_annotations

y, x = np.indices((256, 256))
image = xr.DataArray(np.exp(-((x - 128)**2 + (y - 128)**2) / (2 * 35**2)),
                     dims=("y", "x"), name="beam")
axes = ("x", "y")
(annotate(image)
 .point(axes, (128, 128), label="Beam center", marker="cross")
 .ellipse(axes, (128, 128), (45, 28), angle_deg=30,
          label="Footprint", stroke_color="#56B4E9")
 .rectangle(axes, ((170, 45), (225, 85)), label="Background ROI",
            fill_color="#56B4E9", fill_opacity=0.12)
 .circle(axes, (70, 190), 15, label="Mask")
 .arrow(axes, (35, 40), (70, 60), label="Displacement")
 .polygon(axes, [(175, 150), (215, 165), (207, 204), (180, 193)],
          label="Custom ROI")
 .polyline(axes, [(30, 220), (50, 230), (80, 212)])
 .segment(axes, (20, 15), (50, 15))
 .text(axes, (10, 248), "Detector A", label_style={"font_size": 14}))
assert len(get_annotations(image)["annotations"]) == 9
```

![Illustrative detector image with a center marker, ellipse, rectangular ROI and mask](../assets/image.svg)

*Diagram of selected regions and markers. See the [rendered gallery](rendering.md#gallery) for all ten primitives.*

## Image stacks

Write the annotations on the full array so they travel with each slice. Editing a slice's attributes leaves the parent array unchanged.

```python
import numpy as np
import xarray as xr
from xmarks import annotate, get_annotations, resolve_annotations, track

cube = xr.DataArray(
    np.zeros((3, 32, 32)), dims=("time", "y", "x"),
    coords={"time": [10, 20, 30]}, name="detector",
)
cube = cube.assign_coords(peak_x=("time", [14, 17, np.nan]))
marks = annotate(cube)
marks.rule("x", 10, id="ref", label="Reference", stroke_color="#D55E00")
marks.rule("x", 12, id="ref", sel={"time": 20})
marks.point(("x", "y"), (24, 4), sel={"time": 30}, label="Event")
marks.point(("x", "y"), (track("peak_x"), 8), label="Peak")
```

The two rules share an ID, so only one appears at a time. At time 20 the second rule overrides the position and inherits the first rule's label and color. The event has its own selector and appears independently. The peak uses a single definition for the whole stack. Xarray slices its `peak_x` coordinate along with the image.

| Time | Reference | Event | Peak |
| --- | --- | --- | --- |
| 10 | x=10 | — | (14, 8) |
| 20 | x=12 | — | (17, 8) |
| 30 | x=10 | (24, 4) | — |

Use `get_annotations` to read the full set of definitions. Use `resolve_annotations` to inspect the marks for one frame.

```python
frame = cube.isel(time=1)  # The second frame has time label 20.
assert len(get_annotations(frame)["annotations"]) == 4
reference, peak = resolve_annotations(frame)["annotations"]
assert reference["value"] == 12 and reference["label"] == "Reference"
assert peak["at"] == [17, 8]
```

For an unlabeled time dimension, assign frame numbers with `cube = cube.assign_coords(time=np.arange(cube.sizes["time"]))` before annotating. Keep the scalar coordinates when slicing. Using `drop=True` discards information needed to resolve the marks.

### Change the displayed frame

The adapters resolve the marks for you. Update both the image and its annotation layer when moving to the next frame.

```python
# Requires matplotlib
from matplotlib.figure import Figure
from xmarks.renderers.matplotlib import render_annotations

ax = Figure().subplots()
artist = ax.imshow(frame)
layer = render_annotations(ax, frame)
next_frame = cube.sel(time=30)
artist.set_data(next_frame)
layer.update(next_frame)
assert not layer.skipped
```

At time 30, the missing peak sample hides the point without generating a diagnostic. To correct a tracked position on one frame, give the tracked mark an ID and add another point with that ID and a `sel` argument.

### Select across several dimensions

A selection on `time` alone applies to every channel. A more specific selection can move the same rule for just one channel.

```python
stack = cube.expand_dims(channel=[0, 1])
annotate(stack).rule("x", 18, id="ref", sel={"time": 20, "channel": 1})
for channel, expected in [(0, 12), (1, 18)]:
    view = stack.sel(time=20, channel=channel)
    rules = [a for a in resolve_annotations(view)["annotations"] if a.get("id") == "ref"]
    assert [rule["value"] for rule in rules] == [expected]
```

For a peak that moves differently in each channel, supply `peak_x` with dimensions `("time", "channel")`. See [coordinate semantics](../reference/coordinates.md#frame-selectors-and-tracks) for matching and track units.

## Physical detector coordinates

If the image has spatial coordinates in millimetres, positions and ellipse radii use millimetres instead of pixels.

```python
physical = xr.DataArray(np.zeros((10, 20)), dims=("y", "x"),
                        coords={"x": np.arange(20) * 0.1,
                                "y": np.arange(10) * 0.1})
physical.x.attrs["units"] = "mm"
physical.y.attrs["units"] = "mm"
annotate(physical).circle(("x", "y"), (1.0, 0.5), 0.2)
```

A circle is serialized as an ellipse with equal semiaxes. Its display will only appear circular with compatible units and equal display scales. `angle_deg` rotates an ellipse in its stored coordinate plane, counterclockwise relative to the first axis towards the second.

## Scientific ROIs versus display annotations

A rectangle, ellipse or polygon is a useful display description of a region, but it does not calculate a mask, crop an image or change the values. If an ROI is part of an analysis result, store its scientific mask, fitted parameters or contour as data variables as well. This is especially important for large masks and contours: polygon validation checks all edge pairs and is intended for small annotations.

Polygons close automatically (an explicit repeated closing vertex is also accepted). Polylines are open. Bounds must increase in both stored coordinates even when a displayed detector axis is inverted. More details are in the [schema reference](../reference/schema.md).
