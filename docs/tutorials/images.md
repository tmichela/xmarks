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
