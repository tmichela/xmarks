# Development roadmap

The metadata package, schema validation and persistence API form the foundation. The next steps should add rendering without coupling scientific analysis code to a specific plotting library. These are proposed milestones; none of the rendering steps has been implemented in 0.1.0.

## 1. Shared renderer infrastructure

- Resolve an explicit pair of displayed coordinate references to the owning DataArray's coordinates and convert numeric, datetime and duration values through the same transforms as the data plot.
- Implement the common geometry calculations, axis permutation, style defaults and label anchor resolution in a backend-neutral module.
- Define a result/handle that exposes owned artists or models and skipped-annotation diagnostics, with update and removal support.
- Keep backend imports optional; importing the metadata API must still work without plotting dependencies.

**Acceptance:** common tests cover all ten primitives, numeric and temporal axes, swapped/reversed axes, absent coordinates and unsupported coordinate types.

## 2. Bokeh renderer

- Add an optional `renderers.bokeh` module using native annotations or glyphs where appropriate.
- Support all ten primitives and labels, including full-frame rules/bands and screen-space label offsets.
- Exclude annotations from autoscaling and keep them separate from rasterized scientific data.
- Handle style translations, clipping, drawing order and update/cleanup of owned models.

**Acceptance:** exercise native and rasterized plots, zoom, pan, resize, range recalculation, log scales and date/duration axes. Verify repeated updates do not duplicate models. Check all styles or document approximations.

## 3. HoloViews / Panel integration

- Add an optional `renderers.holoviews` module, initially targeting HoloViews' Bokeh backend through a plot hook.
- Apply annotations after rasterization/datashading; preserve the normal HoloViews plot options and data ranges.
- Integrate with dynamic maps, slices and Panel panes, including model lifecycle cleanup and axis changes.
- Test representative analysis previews, 1D curves and 2D images with the versions deployed in the consuming applications.

**Acceptance:** the same annotated xarray object renders correctly in a static and dynamic Panel preview, with annotations remaining vector-based and no duplicates after updates.

## 4. Matplotlib renderer

- Add an optional `renderers.matplotlib` module consuming the same resolved geometry and styles.
- Use appropriate transforms for frame-relative lines, bands and labels; ensure annotations do not modify future data autoscaling.
- Map screen-unit styles to Matplotlib units, preserving geometry, ordering and literal labels.

**Acceptance:** all primitives render with Agg; SVG and PDF exports preserve annotations as vector elements where supported; shared coordinate tests pass for both renderers.

## 5. Consumer integration and release

- Publish a compatibility matrix for supported Python/xarray and plotting-library versions, and add CI coverage for metadata tests, renderer tests and `mkdocs build --strict`.
- Add runnable examples and gallery outputs produced by the actual adapters, replacing or supplementing the explanatory diagrams.
- Integrate adapters into DAMNIT/Tinmad or other consuming applications without changing stored v1 metadata.
- Choose licensing and release metadata, and decide the distribution channel before publishing the standalone package.

## Deferred features

Keep these out of the initial renderer effort unless a concrete use case requires them: interactive annotation editing, categorical coordinate semantics, per-slice selectors, coordinate-unit conversion metadata, external references to large geometry, arbitrary coordinate systems, conditional annotations, and additional schema versions. Dense masks, fitted curves and measured contours should remain scientific data variables rather than being embedded in large JSON attributes.

See the [rendering contract](../reference/rendering.md) for implementation details.
