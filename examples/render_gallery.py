"""Generate the documentation's SVG gallery with the Matplotlib adapter."""

from pathlib import Path

import numpy as np
import xarray as xr
from matplotlib import rc_context, rcdefaults, rcParams
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from xmarks import annotate
from xmarks.renderers.matplotlib import render_annotations

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "assets" / "annotation-gallery.svg"


def main():
    """Render one primitive per panel over the same synthetic detector image."""
    coords = np.linspace(0, 10, 81)
    x, y = np.meshgrid(coords, coords)
    intensity = np.exp(-((x - 5.2) ** 2 / 8 + (y - 5.0) ** 2 / 4))
    intensity += 0.25 * np.exp(-((x - 2) ** 2 + (y - 2.5) ** 2))
    image = xr.DataArray(
        intensity, dims=("y", "x"), coords={"x": coords, "y": coords}, name="detector"
    )

    half_pixel = (coords[1] - coords[0]) / 2
    extent = (coords[0] - half_pixel, coords[-1] + half_pixel) * 2
    axes = ("x", "y")
    color = "#AD3900"
    marks = [
        ("Rule", "rule", ("x", 4), {"label": "Reference", "stroke_dash": "dashed"}),
        ("Band", "band", ("x", (3, 6)), {"label": "Window"}),
        ("Point", "point", (axes, (5, 5)), {"label": "Peak", "marker": "diamond", "size": 11}),
        ("Segment", "segment", (axes, (2, 3), (6, 6)), {"label": "Baseline"}),
        ("Arrow", "arrow", (axes, (2, 2), (6, 6)), {"label": "Shift"}),
        ("Rectangle", "rectangle", (axes, ((2, 2), (6, 6))), {"label": "ROI", "fill_opacity": 0.15}),
        ("Ellipse", "ellipse", (axes, (4.5, 4.5), (3, 1.5)), {"angle_deg": 30, "label": "Footprint"}),
        ("Polygon", "polygon", (axes, [(2, 6), (2, 2), (5, 1), (7, 4), (5, 6)]),
         {"label": "Boundary", "fill_opacity": 0.15}),
        ("Polyline", "polyline", (axes, [(1.5, 2.5), (3, 5), (5, 3.5), (6, 6)]),
         {"label": "Trace"}),
        ("Text", "text", (axes, (2, 6), "Detector A"), {"label_style": {"color": color}}),
    ]

    settings = {
        "font.family": "DejaVu Sans",
        "svg.fonttype": "none",
        "svg.hashsalt": "xmarks-gallery",
    }
    with rc_context():
        rcdefaults()
        rcParams.update(settings)
        fig = Figure(figsize=(10.5, 4.7), dpi=96, layout="constrained")
        FigureCanvasAgg(fig)
        fig.suptitle("Annotations on a detector image", fontsize=15, color="#222222")
        for ax, (title, method, args, style) in zip(fig.subplots(2, 5).flat, marks, strict=True):
            panel = image.copy(deep=False)
            builder = annotate(panel)
            if method != "text":
                style = {**style, "stroke_color": color, "stroke_width": 2}
            getattr(builder, method)(*args, **style)
            ax.imshow(
                panel.values, extent=extent, origin="lower",
                cmap="Blues", vmin=0, vmax=2.3, interpolation="nearest", rasterized=True,
            )
            ax.set(title=title, xticks=[0, 5, 10], yticks=[0, 5, 10])
            ax.tick_params(labelsize=8, length=3)
            for spine in ax.spines.values():
                spine.set_color("#9DAFBC")
            layer = render_annotations(ax, panel)
            if layer.skipped:
                raise RuntimeError(f"{title} did not render: {layer.skipped}")

        fig.savefig(OUTPUT, metadata={"Date": None})
    # Matplotlib leaves trailing spaces in multiline SVG path attributes.
    svg = OUTPUT.read_text(encoding="utf-8")
    OUTPUT.write_text("\n".join(line.rstrip() for line in svg.splitlines()) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
