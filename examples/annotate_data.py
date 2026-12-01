"""Runnable annotation example; no plotting libraries required."""
import json
import numpy as np
import xarray as xr
from xarray_plot_annotations import annotate, get_annotations

energy = np.linspace(8, 12, 400)
spectrum = xr.DataArray(np.exp(-((energy - 9.5) / 0.3)**2), dims="energy", coords={"energy": energy}, name="intensity")
spectrum.coords["energy"].attrs["units"] = "keV"
(annotate(spectrum)
 .rule("energy", 9.5, label="Absorption edge", stroke_color="#D55E00")
 .band("energy", (9.3, 9.7), fill_opacity=0.15)
 .rule("$value", 0.8, label="Threshold"))
print(json.dumps(get_annotations(spectrum), indent=2))
