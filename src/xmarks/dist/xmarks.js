(() => {
  "use strict";

  const {register_models} = Bokeh.require("base");
  const {Line, LineView} = Bokeh.require("models/glyphs/line");
  const {Scatter, ScatterView} = Bokeh.require("models/glyphs/scatter");

  // Keep the scientific glyphs' WebGL support and paint these glyphs inline
  // with the other annotation children on the Canvas or SVG context.
  class CanvasLineView extends LineView {}
  class CanvasScatterView extends ScatterView {}
  Object.defineProperty(CanvasLineView.prototype, "load_glglyph", {value: undefined});
  Object.defineProperty(CanvasScatterView.prototype, "load_glglyph", {value: undefined});

  class CanvasLine extends Line {
    static __qualified__ = "xmarks.CanvasLine";
    static __module__ = "xmarks";
    static __name__ = "CanvasLine";
  }
  CanvasLine.prototype.default_view = CanvasLineView;

  class CanvasScatter extends Scatter {
    static __qualified__ = "xmarks.CanvasScatter";
    static __module__ = "xmarks";
    static __name__ = "CanvasScatter";
  }
  CanvasScatter.prototype.default_view = CanvasScatterView;

  register_models([CanvasLine, CanvasScatter]);
})();
