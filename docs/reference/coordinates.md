# Coordinate semantics

## Names rather than displayed axes

References are case-sensitive strings. Resolve them against the owning DataArray, including when it belongs to a Dataset.

| Reference | Meaning |
| --- | --- |
| `"energy"` | Named coordinate or dimension. An explicit coordinate takes precedence. |
| `"x"` | Named coordinate or an implicit zero-based dimension index when no coordinate exists. |
| `"$value"` | Values of the owning data variable, regardless of its name. Reserved: it cannot also be a dimension or coordinate name when used as a reference. |
| `["x", "y"]` | An ordered coordinate plane for two-dimensional geometry. |

An array with dimensions `("y", "x")` may be annotated using `coords=("x", "y")`. A later plot displaying the axes in a different order must permute positions accordingly. Axis reversal is a display transform; it does not reverse the stored bounds or change data-space geometry.

## Units and supported scalars

| Coordinate dtype | Stored values | Python convenience inputs |
| --- | --- | --- |
| Integer or float | JSON number, in native coordinate units | Python and NumPy integer/float scalars |
| No explicit coordinate | Zero-based numeric index | Integer or fractional positions |
| `datetime64` | RFC 3339 string with timezone | NumPy `datetime64`, Python `datetime`/`date`, pandas `Timestamp`, timestamp string |
| `timedelta64` | Number of seconds | NumPy `timedelta64`, Python `timedelta`, pandas `Timedelta`, numeric seconds |

Boolean, string/categorical, complex and object-valued coordinates (including cftime) are unsupported. Ellipses require two numeric axes (not timestamps or durations). Coordinates must be referenced by nonempty string names; numeric dimension names are not supported.

Coordinates are not array offsets unless the dimension has no coordinate. An explicit coordinate whose values are `[100, 200, 300]` requires `200` to mark the second sample, not `1`. Values may be outside the sampled extent and may lie between samples. No nearest-neighbour snapping, clipping or interpolation occurs.

## Time and duration

Use temporal objects only for coordinate positions, including range endpoints and vertices. Match each component of a position to its axis. For example, a point on `("time", "$value")` can pair a timestamp with a numeric intensity. Ellipse centers, radii and angles require numbers. Use the declared types for metadata such as IDs, labels, style widths and opacity.

NumPy datetimes and naive Python or pandas timestamps use UTC. A timezone-aware datetime is converted to the equivalent UTC instant. A Python date means midnight UTC. Timestamp strings must include `Z` or a numeric UTC offset, and the supplied offset is preserved. Range comparisons use the absolute instant, including fractional seconds. Years must be between 0001 and 9999. Leap seconds and `NaT` are invalid.

Python datetimes and timedeltas have microsecond resolution. NumPy and pandas timestamps can retain nanosecond fractions. Fixed-unit durations are converted to seconds using the input resolution, so `np.timedelta64(5, "ns")` and a pandas `Timedelta` of five nanoseconds both represent `5e-9` seconds. A numeric duration is already in seconds. Calendar months and years have no fixed duration and are rejected. Floating-point seconds can round fractional values, especially when a small increment is added to a large duration.

## Ellipse rotation

For numeric coordinate plane `(u, v)`, center `(c_u, c_v)`, radii `(a, b)` and angle `theta` in radians, the boundary is

```text
u(t) = c_u + a*cos(t)*cos(theta) - b*sin(t)*sin(theta)
v(t) = c_v + a*cos(t)*sin(theta) + b*sin(t)*cos(theta)
```

where `t` ranges from 0 to 2π. This is a rotation in the stored numeric coordinate plane; it does not imply a physical rotation if the two axes have incompatible units or scales. To preserve this geometry across different display scales, an adapter may sample the boundary and draw a polygon. Native ellipse implementations must be checked for equivalent behaviour, especially with logarithmic axes, reversed axes and swapped axes.

## Slicing and transformations

V1 has no slice selectors or per-frame conditions. An annotation is intended for every compatible view of its owner. A renderer should skip a geometry when its referenced coordinate is not displayed on the relevant Cartesian axis. A coordinate can exist in the object but not be a plotted axis (for example a scalar coordinate left after slicing or a multidimensional auxiliary coordinate).

Xarray operations may preserve or discard attributes. Even when preserved, annotations are not automatically remapped by operations such as `rename`, `assign_coords`, resampling, unit conversion or changing the meaning of `$value`. Validate after transformations; update the document explicitly when the coordinate values change. Numeric dtype checks cannot detect a change of physical units.

## Precision and renderer conversions

JSON numeric values may exceed the exact integer range of JavaScript. Bokeh and Matplotlib may use different time encodings and precisions. Convert annotation coordinates through the **same transformation as the plotted data**, including duration display scaling, datetimes, log axes and any unit conversion. Do not silently interpret nanoseconds as milliseconds or seconds. If an annotation cannot be represented, report or skip it according to the renderer's policy.
