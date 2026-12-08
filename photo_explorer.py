"""Interactive notebook workbench for photoplot. Run PhotoExplorer(path).show()."""

from __future__ import annotations

import io
import json
import re
import time
from datetime import datetime
from html import escape
from pathlib import Path

import ipywidgets as w
import numpy as np
from IPython.display import display
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from PIL import Image, ImageEnhance, ImageOps

import photoplot as pp


def _slider(label, value, low, high, step=1):
    cls = w.IntSlider if all(isinstance(v, int) for v in (value, low, high, step)) else w.FloatSlider
    options = dict(description=label, value=value, min=low, max=high, step=step,
                   continuous_update=False, style={"description_width": "125px"},
                   layout=w.Layout(width="100%"))
    if cls is w.FloatSlider:
        options["readout_format"] = ".2f"
    return cls(**options)


METHODS = {
    "bitmap": ("Trace bitmap · Brightness cutoff", "Inkscape-style Brightness cutoff with Potrace. Traces filled black shapes at original resolution, retaining Bézier curves and holes. Raise the cutoff to include lighter pixels. Speckles 0 keeps tiny marks. A physical pen follows shape boundaries; filled areas are not automatically hatched.", {
        "cutoff": ("Brightness cutoff", .45, 0., 1., .01),
        "speckles": ("Speckles px²", 2, 0, 100),
        "corners": ("Smooth corners", 1., 0., 1.3333, .01),
        "optimize": ("Optimize tolerance", .2, 0., 1., .01),
    }),
    "trace": ("Centerline trace", "Keep original black lines uses the source resolution, keeps small marks and gaps, and turns smoothing, simplification and photo adjustments off. Centerline follows each ink stroke; Pen width sets its printed thickness. Ink cutoff selects which pixels count as ink. Turn preservation off only when you want cleanup or styling. Outline traces ink boundaries instead of centers. For Inkscape Brightness cutoff, choose Trace bitmap.", {
        "threshold": ("Ink cutoff", 0.5, 0.05, 0.95, 0.05),
        "despeckle": ("Remove specks px²", 6, 0, 100),
        "gap_close": ("Close gaps px", 0, 0, 3),
        "smooth": ("Smooth lines px", 1.0, 0.0, 3.0, 0.1),
        "simplify": ("Simplify px", 0.6, 0.0, 3.0, 0.1),
    }),
    "topo": ("Topographic contours", "Brightness becomes a height map. More levels add lines; more blur simplifies shapes.", {
        "n_levels": ("Contour levels", 18, 2, 60),
        "sigma": ("Blur", 3.0, 0.0, 20.0, 0.5),
    }),
    "channels": ("Channel / subject outlines", "Trace a subject's silhouette or flowing texture. Choose what to trace below, or use automatic detection.", {
        "along": ("Along blur", 12.0, 0.0, 40.0, 0.5),
        "across": ("Across blur", 2.0, 0.0, 15.0, 0.25),
        "detrend": ("Local contrast", 30.0, 1.0, 80.0, 1.0),
        "percentile": ("Texture cutoff %", 75, 5, 98),
        "subject_levels": ("Nested outlines", 3, 1, 15),
        "min_span": ("Minimum span", 0.03, 0.0, 0.5, 0.01),
        "smooth": ("Line smoothing", 2.0, 0.0, 12.0, 0.5),
        "step": ("Point spacing px", 3, 1, 16),
    }),
    "ridges": ("Ridgelines", "Stacked lines rise into terrain. Smaller spacing adds density; relief controls the height of the hills.", {
        "spacing": ("Line spacing px", 6, 2, 30),
        "amp": ("Relief", 0.10, 0.0, 0.4, 0.01),
        "blur": ("Terrain blur", 3.0, 0.0, 20.0, 0.5),
        "detrend": ("Local contrast", 30.0, 1.0, 80.0, 1.0),
        "gap_percentile": ("Gap cutoff %", 90, 30, 100),
        "min_seg": ("Minimum run", 4, 2, 30),
    }),
    "terrain3d": ("3D landscape / skyline", "Photo tones become heights in an angled 3D view. Choose a smooth landscape or city blocks. Rotate the view, lower the elevation for a skyline, and raise the relief for taller peaks. Hidden lines are removed from both preview and exports.", {
        "grid_size": ("Grid cells", 36, 8, 80, 2),
        "relief": ("Relief", 0.35, 0.0, 0.8, 0.025),
        "azimuth": ("View rotation °", 35, -180, 180, 5),
        "elevation": ("View elevation °", 30, 5, 85, 5),
        "blur": ("Terrain blur", 2.0, 0.0, 12.0, 0.5),
        "gamma": ("Height gamma", 1.0, 0.2, 3.0, 0.1),
        "threshold": ("Height cutoff", 0.03, 0.0, 0.9, 0.01),
        "street_gap": ("Street gap %", 20, 5, 60, 5),
    }),
    "hatch": ("Crosshatching", "Shadows become straight strokes. Extra layers add directions in darker areas; higher cutoff leaves more white.", {
        "spacing": ("Line spacing px", 7, 2, 30),
        "angle": ("Angle °", 30, 0, 175, 5),
        "layers": ("Hatch layers", 3, 1, 4),
        "threshold": ("Shadow cutoff", 0.18, 0.0, 0.90, 0.02),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "min_length": ("Minimum stroke", 3, 0, 30),
    }),
    "points": ("Single point art · stippling", "Separate round dots form the image. Raise Dot density above 1 to add more dots while keeping tonal differences, or reduce Dot spacing. Detailed gives stronger ink coverage. Dot size controls printed diameter independently; gamma below 1 adds dots in midtones. Automatic chooses light or dark tones from the photo border.", {
        "spacing": ("Dot spacing px", 3, 1, 24),
        "density": ("Dot density", 1.5, 0.1, 8.0, 0.1),
        "jitter": ("Scatter", 0.9, 0.0, 1.0, 0.05),
        "gamma": ("Tone gamma", 1.0, 0.2, 3.0, 0.1),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "threshold": ("Tone cutoff", 0.03, 0.0, 0.9, 0.01),
        "seed": ("Variation seed", 7, 0, 99),
    }),
    "voronoi": ("Voronoi stippling", "Raise Dot count for stronger ink coverage, up to 100,000 dots. Detailed starts at 40,000. Dots relax into even, tone-guided spacing; more steps refine placement without adding dots. Small images can use the full count. Dot size controls printed diameter independently; gamma below 1 adds weight to midtones.", {
        "n_points": ("Dot count", 15000, 100, 100000, 100),
        "iterations": ("Relaxation steps", 15, 0, 50),
        "gamma": ("Tone gamma", 1.0, 0.2, 3.0, 0.1),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "threshold": ("Tone cutoff", 0.03, 0.0, 0.9, 0.01),
        "seed": ("Variation seed", 7, 0, 99),
    }),
    "mosaic": ("Mosaic", "Square tile outlines grow with the selected photo tones. Smaller spacing adds detail; Tile gap leaves white space between full-size tiles. Gamma below 1 enlarges midtones. Each tile stays in one ink when using color layers. The pen draws the outlines without filling them.", {
        "spacing": ("Tile spacing px", 16, 4, 80),
        "gap": ("Tile gap %", 15, 0, 80, 5),
        "gamma": ("Tone gamma", 1.0, 0.2, 3.0, 0.1),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "threshold": ("Tone cutoff", 0.03, 0.0, 0.9, 0.01),
        "min_size": ("Min tile size px", 0.5, 0.0, 6.0, 0.1),
    }),
    "circles": ("Circle halftone", "Small circle outlines grow with the selected picture property. Overlap enlarges radii by that percentage so neighbours can intersect. Gamma below 1 enlarges midtones; tiny circles are skipped.", {
        "spacing": ("Circle spacing px", 12, 4, 40),
        "radius_scale": ("Radius / spacing", 0.45, 0.05, 0.50, 0.05),
        "overlap": ("Overlap %", 0, 0, 200, 5),
        "gamma": ("Tone gamma", 1.0, 0.2, 3.0, 0.1),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "threshold": ("Tone cutoff", 0.03, 0.0, 0.9, 0.01),
        "min_radius": ("Min radius px", 0.25, 0.0, 3.0, 0.05),
    }),
    "scribble": ("Circle scribble", "Stronger image values make larger, denser loops. Radius variation changes loop sizes independently: 0 follows only image tones, 0.5 varies radii by up to ±50%. Stroke wander 0 keeps horizontal rows. Regular rows % mixes regular and wandering rows; 100 keeps every row horizontal. Change the seed for another repeatable pattern.", {
        "spacing": ("Stroke spacing px", 10, 6, 32),
        "radius": ("Loop radius px", 4.0, 1.0, 14.0, 0.5),
        "radius_variation": ("Radius variation", 0.45, 0.0, 1.0, 0.05),
        "density": ("Loop density", 1.5, 0.25, 3.0, 0.25),
        "irregularity": ("Stroke wander", 0.7, 0.0, 1.0, 0.05),
        "regular_rows": ("Regular rows %", 0, 0, 100, 5),
        "gamma": ("Tone gamma", 0.8, 0.2, 3.0, 0.1),
        "blur": ("Tone blur", 1.0, 0.0, 10.0, 0.5),
        "threshold": ("Tone cutoff", 0.05, 0.0, 0.9, 0.01),
        "seed": ("Variation seed", 7, 0, 99),
    }),
}

PRESETS = {
    "bitmap": {"Minimal": {"speckles": 10, "optimize": .5},
               "Detailed": {"speckles": 0, "optimize": .1}},
    "trace": {"Minimal": {"threshold": 0.6, "despeckle": 20, "smooth": 1.5, "simplify": 1.2},
              "Detailed": {"threshold": 0.3, "despeckle": 2, "smooth": 0.5, "simplify": 0.3}},
    "topo": {"Minimal": {"n_levels": 8, "sigma": 7.0}, "Detailed": {"n_levels": 36, "sigma": 1.5}},
    "channels": {"Minimal": {"subject_levels": 1, "min_span": 0.12, "smooth": 4.0, "across": 4.0},
                 "Detailed": {"subject_levels": 6, "min_span": 0.01, "smooth": 1.0, "across": 1.0}},
    "ridges": {"Minimal": {"spacing": 12, "amp": 0.06, "blur": 6.0},
               "Detailed": {"spacing": 3, "amp": 0.16, "blur": 1.5}},
    "terrain3d": {"Minimal": {"grid_size": 20, "relief": 0.25, "blur": 4.0},
                  "Detailed": {"grid_size": 60, "relief": 0.40, "blur": 1.0}},
    "hatch": {"Minimal": {"spacing": 12, "layers": 1, "threshold": 0.30},
              "Detailed": {"spacing": 4, "layers": 4, "threshold": 0.12}},
    "points": {"Minimal": {"spacing": 6, "density": 1.0, "threshold": 0.10},
               "Detailed": {"spacing": 2, "density": 2.0, "gamma": 0.8, "blur": 0.5, "threshold": 0.01}},
    "voronoi": {"Minimal": {"n_points": 3000, "iterations": 8, "threshold": 0.08},
                "Detailed": {"n_points": 40000, "iterations": 25, "blur": 0.5, "threshold": 0.01}},
    "mosaic": {"Minimal": {"spacing": 28, "gap": 25, "threshold": 0.10},
               "Detailed": {"spacing": 8, "gap": 10, "gamma": 0.8, "blur": 0.5, "threshold": 0.01}},
    "circles": {"Minimal": {"spacing": 20, "radius_scale": 0.35, "threshold": 0.12},
                "Detailed": {"spacing": 7, "gamma": 0.7, "blur": 0.5, "threshold": 0.01}},
    "scribble": {"Minimal": {"spacing": 16, "radius": 3.0, "density": 1.0, "threshold": 0.12},
                 "Detailed": {"spacing": 6, "radius": 3.5, "density": 2.0, "blur": 0.5, "threshold": 0.02}},
}


def _png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def drawing_png(drawing, *, paper="A4", margin=15, orientation="auto", stroke_mm=0.3,
                background=None, opacity=0, dpi=100, zoom=1, pan_x=0.5, pan_y=0.5):
    """Render the page or a zoomed viewport, keeping the raster size constant.

    zoom >= 1; pan_x/pan_y in [0, 1] move from the left/top to right/bottom.
    Stroke width scales with zoom so the viewport enlarges the actual drawing.
    Export callers use the default zoom=1 for the complete page.
    """
    if not np.isfinite([zoom, pan_x, pan_y]).all() or zoom < 1 or not 0 <= pan_x <= 1 or not 0 <= pan_y <= 1:
        raise ValueError("Use zoom >= 1 and pan_x/pan_y between 0 and 1.")
    pw, ph, scale, ox, oy = drawing.page_layout(paper, margin, orientation)
    fig = Figure(figsize=(pw / 25.4, ph / 25.4), dpi=dpi, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    if background is not None and opacity > 0:
        ax.imshow(background, extent=(ox, ox + drawing.width * scale,
                                     oy + drawing.height * scale, oy), alpha=opacity)
    if isinstance(drawing, pp.BitmapDrawing):
        drawing.paint(ax, scale, (ox, oy), stroke_mm * 72 / 25.4 * zoom)
    strokes = [] if isinstance(drawing, pp.BitmapDrawing) else [(p, color) for p, color in zip(drawing.paths, drawing.colors) if len(p) > 1]
    paths = [p * scale + [ox, oy] for p, _ in strokes]
    ax.add_collection(LineCollection(paths, colors=[color for _, color in strokes] or "black", linewidths=stroke_mm * 72 / 25.4 * zoom,
                                    capstyle="round", joinstyle="round"))
    dots = [(p[0], color) for p, color in zip(drawing.paths, drawing.colors) if len(p) == 1]
    if dots:
        centers = np.asarray([p for p, _ in dots]) * scale + [ox, oy]
        ax.scatter(centers[:, 0], centers[:, 1], s=(stroke_mm * 72 / 25.4 * zoom) ** 2,
                   c=[color for _, color in dots], marker="o", linewidths=0)
    view_w, view_h = pw / zoom, ph / zoom
    left, top = (pw - view_w) * pan_x, (ph - view_h) * pan_y
    ax.set_xlim(left, left + view_w)
    ax.set_ylim(top + view_h, top)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=dpi, facecolor="white")
    return buffer.getvalue()


class PhotoExplorer:
    """Notebook UI. `drawing` is the current pp.Drawing, or None while stale.

    Calculations run when a slider is released. Turn off Auto update to batch
    edits, then click Update preview. Preview and exports share the same paths.
    """

    def __init__(self, source=None, output_dir="output"):
        self.source = None
        self.source_name = "photo"
        self.source_path = None
        self.photo = None
        self.drawing = None
        self._base_drawing = None
        self.last_export = None
        self._suspend = False
        self._dirty = True
        self._busy = False
        self._view_suspended = False
        self._render_settings = None
        self._trace_saved = {}

        self.path = w.Text(value=str(source or ""), placeholder="/path/to/photo.jpg",
                           layout=w.Layout(flex="1", min_width="240px"))
        self.load_button = w.Button(description="Load photo", icon="folder-open")
        self.upload = w.FileUpload(accept="image/*", multiple=False, description="Upload photo")
        self.source_info = w.HTML("Choose a photo path or upload an image to begin.")
        self.method = w.Dropdown(options=[(v[0], k) for k, v in METHODS.items()], value="topo",
                                 description="Method", layout=w.Layout(width="100%"))
        self.preset = w.Dropdown(options=["Balanced", "Minimal", "Detailed", "Custom"],
                                 description="Preset", layout=w.Layout(width="100%"))
        self.method_help = w.HTML()
        self.params = {key: {name: _slider(*spec) for name, spec in data[2].items()}
                       for key, data in METHODS.items()}
        self.parameter_box = w.VBox()
        self.trace_preserve = w.Checkbox(value=True, description="Keep original black lines",
                                         layout=w.Layout(width="100%"))
        self.trace_mode = w.Dropdown(options=[("Centerline · pen strokes", "centerline"),
                                             ("Outline · ink shapes", "outline")],
                                    value="centerline", description="Trace mode", layout=w.Layout(width="100%"))
        self.trace_polarity = w.Dropdown(options=[("Automatic", "auto"), ("Dark ink on light paper", "dark"),
                                                 ("Light ink on dark paper", "bright")],
                                        value="dark", description="Trace ink", layout=w.Layout(width="100%"))
        self.bitmap_output = w.Dropdown(options=[('Filled ink · Inkscape result', 'filled'),
                                                 ('Pen paths · boundaries', 'paths')],
                                        value='filled', description='Trace output', layout=w.Layout(width='100%'))
        self.bitmap_optimize = w.Checkbox(value=True, description='Optimize curves')
        self.bitmap_invert = w.Checkbox(value=False, description='Invert bitmap')
        self.bitmap_options = w.VBox([self.bitmap_output, self.bitmap_optimize, self.bitmap_invert])
        self.circle_property = w.Dropdown(options=[("Darkness", "darkness"), ("Brightness", "brightness"),
                                                   ("Edge strength", "edges"), ("Colour saturation", "saturation")],
                                          value="darkness", description="Size from", layout=w.Layout(width="100%"))
        self.circle_grid = w.Dropdown(options=[("Staggered", "staggered"), ("Square", "square")],
                                      value="staggered", description="Grid", layout=w.Layout(width="100%"))
        self.circle_options = w.VBox([self.circle_property, self.circle_grid])
        self.mosaic_property = w.Dropdown(options=self.circle_property.options,
                                          value="darkness", description="Size from", layout=w.Layout(width="100%"))
        self.terrain_style = w.Dropdown(options=[("Landscape", "landscape"), ("City skyline", "city")],
                                        value="landscape", description="3D style", layout=w.Layout(width="100%"))
        self.terrain_property = w.Dropdown(options=[("Brightness", "brightness"), ("Darkness", "darkness"),
                                                    ("Edge strength", "edges"), ("Colour saturation", "saturation")],
                                           value="brightness", description="Height from", layout=w.Layout(width="100%"))
        self.terrain_hidden = w.Checkbox(value=True, description="Hide lines behind surfaces", indent=False)
        self.terrain_base = w.Checkbox(value=True, description="Show rectangular frame", indent=False)
        self.terrain_options = w.VBox([self.terrain_style, self.terrain_property, self.terrain_hidden, self.terrain_base])
        self.point_property = w.Dropdown(options=[("Automatic", "auto"), ("Darkness", "darkness"),
                                                  ("Brightness", "brightness"), ("Edge strength", "edges"),
                                                  ("Colour saturation", "saturation")],
                                        value="auto", description="Dots from", layout=w.Layout(width="100%"))
        self.point_size = _slider("Dot size mm", 0.45, 0.10, 1.5, 0.05)
        self.point_options = w.VBox([self.point_property, self.point_size])
        self.resolution = w.Dropdown(options=[("Quick · 600 px", 600), ("Standard · 1000 px", 1000),
                                              ("Fine · 1800 px", 1800)], value=1000,
                                      description="Working size", style={"description_width": "125px"},
                                      layout=w.Layout(width="100%"))
        self.downsample = w.Dropdown(options=[1, 2, 4, 8], value=2, description="Downsample",
                                      style={"description_width": "125px"}, layout=w.Layout(width="100%"))
        self.brightness = _slider("Brightness", 1.0, 0.25, 2.5, 0.05)
        self.contrast = _slider("Contrast", 1.0, 0.25, 3.0, 0.05)
        self.invert_image = w.Checkbox(value=False, description="Invert photo tones")
        self.feature = w.Dropdown(options=[("Automatic", "auto"), ("Bright subject", "bright"),
                                           ("Dark subject", "dark"), ("Turquoise / blue", "turquoise")],
                                   description="Trace", layout=w.Layout(width="100%"))
        self.subject_layout = w.Dropdown(options=["auto", "subject", "texture"], description="Layout",
                                          layout=w.Layout(width="100%"))
        self.direction = w.Dropdown(options=["auto", "none", "vertical", "horizontal"],
                                     description="Direction", layout=w.Layout(width="100%"))
        self.relief_invert = w.Dropdown(options=[("Automatic", "auto"), ("Peaks", False), ("Valleys", True)],
                                        description="Relief type", layout=w.Layout(width="100%"))
        self.trace_info = w.HTML()
        self.tracing_box = w.VBox([self.feature, self.subject_layout, self.direction, self.trace_info])
        self.paper = w.Dropdown(options=list(pp.PAPER), value="A4", description="Paper")
        self.orientation = w.Dropdown(options=["auto", "portrait", "landscape"], description="Orientation")
        self.margin = _slider("Margin mm", 15, 0, 45)
        self.stroke = _slider("Pen width mm", 0.30, 0.05, 1.2, 0.05)
        self.overlay = _slider("Photo overlay", 0.0, 0.0, 0.8, 0.05)
        self.color_mode = w.Dropdown(options=[("Single ink", "single"), ("Subject + background", "subject"),
                                               ("Tone layers", "bands")], value="single", description="Color layers",
                                     layout=w.Layout(width="300px"))
        self.layer_source = w.Dropdown(options=[("Automatic contrast", "auto"), ("Brightness", "brightness"),
                                                ("Darkness", "darkness"), ("Colour saturation", "saturation")],
                                      value="auto", description="Split from", layout=w.Layout(width="300px"))
        self.layer_threshold = _slider("Subject cutoff", 0.15, 0.0, 1.0, 0.01)
        self.layer_count = _slider("Tone layers", 3, 2, 4)
        self.ink_color = w.ColorPicker(value="#000000", description="Ink", concise=False)
        self.layer_colors = [w.ColorPicker(value=color, concise=False, layout=w.Layout(width="150px"))
                             for color in ("#94a3b8", "#0f766e", "#d97706", "#7c3aed")]
        self.layer_visible = [w.Checkbox(value=True, indent=False, layout=w.Layout(width="120px")) for _ in range(4)]
        self.layer_rows = [w.HBox([visible, color], layout=w.Layout(align_items="center"))
                           for visible, color in zip(self.layer_visible, self.layer_colors)]
        self.layer_palette = w.HBox(self.layer_rows, layout=w.Layout(flex_flow="row wrap", grid_gap="8px"))
        self.layer_legend = w.HTML()
        self.layer_help = w.HTML("<small>Split the strokes by photo tones, then pick each pen color. Uncheck a layer to hide it. "
                                 "Colors and visible layers are saved in SVG and PNG exports. Empty regions and paper stay white.</small>")
        color_panel = w.VBox([
            w.HBox([self.color_mode, self.layer_source, self.ink_color], layout=w.Layout(flex_flow="row wrap")),
            self.layer_threshold, self.layer_count, self.layer_palette, self.layer_help, self.layer_legend,
        ])
        self.zoom = _slider("Preview zoom ×", 1.0, 1.0, 8.0, 0.25)
        self.pan_x = _slider("Left ↔ right %", 50, 0, 100)
        self.pan_y = _slider("Top ↔ bottom %", 50, 0, 100)
        self.pan_x.disabled = self.pan_y.disabled = True
        self.fit_button = w.Button(description="Fit page", icon="arrows-alt")
        self.pan_controls = w.HBox([self.pan_x, self.pan_y], layout=w.Layout(display="none", flex_flow="row wrap"))
        view_controls = w.VBox([
            color_panel,
            w.HBox([self.zoom, self.fit_button], layout=w.Layout(align_items="center")),
            self.pan_controls,
            w.HTML("<small>Zoom the drawing, then move around with the position sliders. Exports always include the whole page.</small>"),
        ])
        self.auto = w.Checkbox(value=True, description="Auto update on release", indent=False)
        self.update_button = w.Button(description="Update preview", icon="refresh", button_style="primary")
        self.pin_button = w.Button(description="Pin comparison", icon="thumb-tack", disabled=True)
        self.export_button = w.Button(description="Save SVG + PNG", icon="download", button_style="success", disabled=True)
        self.output_dir = w.Text(value=str(output_dir), description="Save folder", layout=w.Layout(width="100%"))
        self.status = w.HTML()
        self.export_status = w.HTML()
        self.original = w.Image(format="png", layout=w.Layout(width="100%", max_height="650px", object_fit="contain"))
        self.preview = w.Image(format="png", layout=w.Layout(width="100%", max_height="650px", object_fit="contain"))
        self.reference = w.Image(format="png", layout=w.Layout(width="100%", max_height="650px", object_fit="contain"))
        self.reference_label = w.HTML()
        self.source_view = w.ToggleButtons(options=["Original", "Adjusted"], value="Original")
        self.stats = w.HTML()
        self.reference_box = w.VBox([self.reference_label, self.reference],
                                    layout=w.Layout(display="none", flex="1", min_width="220px"))
        previews = w.HBox([
            w.VBox([w.HTML("<b>PHOTO</b>"), self.source_view, self.original], layout=w.Layout(flex="1", min_width="220px")),
            w.VBox([w.HTML("<b>DRAWING · PAPER PREVIEW</b>"), self.preview], layout=w.Layout(flex="1", min_width="220px")),
            self.reference_box,
        ], layout=w.Layout(flex_flow="row wrap", grid_gap="16px", align_items="flex-start"))
        adjustments = w.VBox([self.resolution, self.downsample,
                              w.HTML("<small>Working size sets detail for preview and export. Pixel settings use this size; blur uses downsampled pixels.</small>"),
                              self.brightness, self.contrast, self.invert_image])
        page = w.VBox([self.paper, self.orientation, self.margin, self.stroke, self.overlay,
                       w.HTML("<small>Photo overlay is for preview only. SVG and PNG contain the drawing on white.</small>")])
        accordion = w.Accordion(children=[adjustments, page], selected_index=None)
        accordion.set_title(0, "Photo & working resolution")
        accordion.set_title(1, "Paper & preview")
        sidebar = w.VBox([self.method, self.preset, self.method_help, self.tracing_box,
                          self.trace_preserve, self.trace_mode, self.trace_polarity, self.bitmap_options, self.circle_options, self.mosaic_property, self.terrain_options, self.point_options, self.parameter_box, self.relief_invert, accordion],
                         layout=w.Layout(width="340px", min_width="300px", padding="12px", border="1px solid #ddd"))
        self.widget = w.VBox([
            w.HTML("<h2 style='margin-bottom:4px'>Photo → pen & ink</h2><p>Explore a method, tune its sliders, and pin a version to compare.</p>"),
            w.HBox([self.path, self.load_button, self.upload], layout=w.Layout(flex_flow="row wrap", grid_gap="8px")),
            self.source_info,
            w.HBox([self.auto, self.update_button, self.pin_button], layout=w.Layout(flex_flow="row wrap", grid_gap="8px")),
            self.status,
            w.HBox([sidebar, w.VBox([view_controls, previews, self.stats], layout=w.Layout(flex="1", min_width="300px"))],
                   layout=w.Layout(flex_flow="row wrap", grid_gap="20px", align_items="flex-start")),
            self.output_dir, self.export_button, self.export_status,
        ], layout=w.Layout(width="100%"))

        self.load_button.on_click(lambda _: self.load(self.path.value))
        self.upload.observe(self._uploaded, names="value")
        self.update_button.on_click(lambda _: self.render())
        self.pin_button.on_click(lambda _: self.pin())
        self.export_button.on_click(lambda _: self.export())
        self.fit_button.on_click(lambda _: self.fit_preview())
        self.method.observe(self._method_changed, names="value")
        self.preset.observe(self._preset_changed, names="value")
        for controls in self.params.values():
            for control in controls.values():
                control.observe(self._parameter_changed, names="value")
        for control in (self.resolution, self.downsample, self.brightness, self.contrast,
                        self.invert_image, self.feature, self.subject_layout, self.direction, self.relief_invert,
                        self.circle_property, self.circle_grid, self.mosaic_property, self.terrain_style, self.terrain_property, self.terrain_hidden, self.terrain_base,
                        self.point_property, self.trace_polarity, self.trace_mode, self.trace_preserve,
                        self.bitmap_output, self.bitmap_optimize, self.bitmap_invert):
            control.observe(self._changed, names="value")
        for control in (self.paper, self.orientation, self.margin, self.stroke, self.overlay, self.point_size):
            control.observe(self._preview_changed, names="value")
        for control in (self.color_mode, self.layer_source, self.layer_threshold, self.layer_count,
                        self.ink_color, *self.layer_colors, *self.layer_visible):
            control.observe(self._colors_changed, names="value")
        for control in (self.zoom, self.pan_x, self.pan_y):
            control.observe(self._view_changed, names="value")
        self.source_view.observe(lambda _: self._show_source(), names="value")
        self.auto.observe(lambda _: self.render() if self.auto.value and self._dirty else None, names="value")
        self._update_controls()
        if source is not None:
            self.load(source)

    def show(self):
        display(self.widget)
        return self

    def _message(self, text, error=False):
        self.status.value = f'<span style="color:{"#b42318" if error else "inherit"}">{escape(text)}</span>'

    def load(self, source, name=None):
        """Load a path or a PIL image, retaining the current photo if loading fails."""
        try:
            if isinstance(source, Image.Image):
                trace_image = ImageOps.exif_transpose(source).copy()
                image = pp._paper_rgb(source)
                source_path = None
            else:
                source_path = str(Path(source).expanduser().resolve())
                with Image.open(source_path) as opened:
                    trace_image = ImageOps.exif_transpose(opened).copy()
                    image = pp._paper_rgb(opened)
            if min(image.size) < 2:
                raise ValueError("Please choose a photo at least 2 × 2 pixels.")
        except Exception as exc:
            self._message(f"Could not load photo: {exc}. The current photo is unchanged.", error=True)
            return False
        self.source, self.source_path = image, source_path
        self.trace_source = trace_image
        self.photo = None
        self.fit_preview(repaint=False)
        self.source_name = Path(name or source_path or "photo").stem
        self.source_info.value = f"<b>{escape(self.source_name)}</b> · {image.width:,} × {image.height:,} pixels"
        self._changed()
        self._show_source()
        return True

    def _uploaded(self, change):
        if not change["new"]:
            return
        # ipywidgets 8 uses a tuple; 7 used a filename -> metadata mapping.
        item = next(iter(change["new"].values())) if isinstance(change["new"], dict) else change["new"][0]
        try:
            with Image.open(io.BytesIO(bytes(item["content"]))) as image:
                self.load(image, name=item.get("name", item.get("metadata", {}).get("name", "upload")))
        except Exception as exc:
            self._message(f"Could not read uploaded photo: {exc}", error=True)

    def _update_controls(self):
        key = self.method.value
        preserve = key == "bitmap" or (key == "trace" and self.trace_preserve.value)
        suspended, self._suspend = self._suspend, True
        if preserve and not any(option[1] == 0 for option in self.resolution.options):
            self.resolution.options = (*self.resolution.options, ("Original image", 0))
        controls = {self.resolution: 0, self.brightness: 1, self.contrast: 1, self.invert_image: False,
                    self.color_mode: "single", self.ink_color: "#000000", self.trace_polarity: "dark",
                    **{self.params["trace"][name]: 0 for name in ("despeckle", "gap_close", "smooth", "simplify")}}
        for control, value in controls.items():
            if preserve:
                self._trace_saved.setdefault(control, control.value)
                control.value = value
            elif control in self._trace_saved:
                control.value = self._trace_saved.pop(control)
            control.disabled = preserve
        if not preserve and any(option[1] == 0 for option in self.resolution.options):
            self.resolution.options = tuple(option for option in self.resolution.options if option[1] != 0)
        self._suspend = suspended
        self.preset.disabled = preserve and key == "trace"
        self.trace_preserve.layout.display = "" if key == "trace" else "none"
        self.method_help.value = f"<p>{METHODS[key][1]}</p>"
        self.parameter_box.children = tuple(self.params[key].values())
        self.trace_polarity.layout.display = "" if key == "trace" else "none"
        self.trace_mode.layout.display = "" if key == "trace" else "none"
        self.bitmap_options.layout.display = "" if key == "bitmap" else "none"
        self.stroke.disabled = key == 'bitmap' and self.bitmap_output.value == 'filled'
        self.downsample.disabled = key in ("trace", "bitmap")
        self.downsample.tooltip = "Tracing uses the full working resolution to preserve thin strokes." if key == "trace" else ""
        uses_features = key in ("channels", "ridges")
        self.tracing_box.layout.display = "" if uses_features else "none"
        self.relief_invert.layout.display = "" if key == "ridges" else "none"
        self.circle_options.layout.display = "" if key in ("circles", "scribble") else "none"
        self.circle_property.description = "Shade from" if key == "scribble" else "Size from"
        self.circle_grid.layout.display = "" if key == "circles" else "none"
        self.mosaic_property.layout.display = "" if key == "mosaic" else "none"
        self.terrain_options.layout.display = "" if key == "terrain3d" else "none"
        self.point_options.layout.display = "" if key in ("points", "voronoi") else "none"
        self.stroke.layout.display = "none" if key in ("points", "voronoi") else ""
        self.params["terrain3d"]["street_gap"].layout.display = "" if self.terrain_style.value == "city" else "none"
        self.overlay.disabled = key == "terrain3d"
        self.overlay.tooltip = "The original photo cannot align with an angled 3D projection." if key == "terrain3d" else ""
        mode = self.color_mode.value
        self.ink_color.layout.display = "" if mode == "single" else "none"
        self.layer_source.layout.display = self.layer_palette.layout.display = "none" if mode == "single" else ""
        self.layer_threshold.layout.display = "" if mode == "subject" else "none"
        self.layer_count.layout.display = "" if mode == "bands" else "none"
        names = ["Background", "Subject"] if mode == "subject" else [f"Tone {i + 1}" for i in range(self.layer_count.value)]
        for i, row in enumerate(self.layer_rows):
            row.layout.display = "" if i < len(names) else "none"
            if i < len(names):
                self.layer_visible[i].description = names[i]
        layout = self.subject_layout.value
        if layout == "auto" and self.photo is not None:
            layout = self.photo.layout
        texture = layout == "texture"
        self.direction.layout.display = "" if key == "channels" and texture else "none"
        for name in ("along", "detrend", "percentile", "subject_levels"):
            self.params["channels"][name].layout.display = "" if (name == "subject_levels") != texture else "none"
        for name in ("detrend", "gap_percentile"):
            self.params["ridges"][name].layout.display = "" if texture else "none"

    def _method_changed(self, change):
        self._suspend = True
        self.preset.value = "Custom"  # each method remembers its own slider values
        self._suspend = False
        self._update_controls()
        self._changed()

    def _preset_changed(self, change):
        if self._suspend or change["new"] == "Custom" or (self.method.value == "trace" and self.trace_preserve.value):
            return
        key = self.method.value
        values = {name: spec[1] for name, spec in METHODS[key][2].items()}
        values.update(PRESETS[key].get(change["new"], {}))
        self._suspend = True
        for name, value in values.items():
            self.params[key][name].value = value
        self._suspend = False
        self._changed()

    def _parameter_changed(self, change):
        if self._suspend:
            return
        self._suspend = True
        self.preset.value = "Custom"
        self._suspend = False
        self._changed()

    def _changed(self, change=None):
        if self._suspend:
            return
        self._dirty = True
        self.drawing = None
        self._base_drawing = None
        self._update_controls()
        self.export_button.disabled = self.pin_button.disabled = True
        self.stats.value = ""
        self.layer_legend.value = ""
        self.export_status.value = ""
        if self.auto.value:
            self.render()
        else:
            self._message("Settings changed — click Update preview. The displayed drawing is the previous version.")

    def _colors_changed(self, change=None):
        if self._suspend:
            return
        self._update_controls()
        self._dirty = True
        self.drawing = None
        self.export_button.disabled = self.pin_button.disabled = True
        self.export_status.value = self.stats.value = self.layer_legend.value = ""
        if self.auto.value:
            self.render()  # reuse the geometry, including the expensive 3D projection
        else:
            self._message("Colors changed — click Update preview. The displayed drawing is the previous version.")

    def _show_source(self):
        image = self.photo.img if self.source_view.value == "Adjusted" and self.photo else self.source
        if image is not None:
            image = image.copy()
            image.thumbnail((900, 900))
            self.original.value = _png(image)

    def settings(self):
        key = self.method.value
        return pp.original_trace_settings({
            "version": 2, "source": self.source_path, "source_name": self.source_name,
            "method": key, "working_size": self.resolution.value,
            "adjustments": {"brightness": self.brightness.value, "contrast": self.contrast.value,
                            "invert": self.invert_image.value},
            "tracing": {"feature": self.feature.value, "layout": self.subject_layout.value,
                        "direction": self.direction.value},
            "parameters": {**{k: v.value for k, v in self.params[key].items()}, "downsample": 1 if key == "trace" else self.downsample.value,
                           **({"polarity": self.trace_polarity.value, "mode": self.trace_mode.value,
                               "preserve": self.trace_preserve.value} if key == "trace" else {}),
                           **({'output': self.bitmap_output.value, 'optimize_curves': self.bitmap_optimize.value,
                               'invert': self.bitmap_invert.value} if key == 'bitmap' else {}),
                           **({"invert": self.relief_invert.value} if key == "ridges" else {}),
                           **({"property": self.circle_property.value} if key in ("circles", "scribble") else {}),
                           **({"property": self.mosaic_property.value} if key == "mosaic" else {}),
                           **({"grid": self.circle_grid.value} if key == "circles" else {}),
                           **({"property": self.point_property.value} if key in ("points", "voronoi") else {}),
                           **({"style": self.terrain_style.value, "property": self.terrain_property.value,
                               "hidden_lines": self.terrain_hidden.value, "show_base": self.terrain_base.value} if key == "terrain3d" else {})},
            "page": self.page_settings(),
            "colors": self.color_settings(),
        })

    def color_settings(self):
        return dict(mode=self.color_mode.value, source=self.layer_source.value,
                    threshold=self.layer_threshold.value, n_layers=self.layer_count.value,
                    colors=[control.value for control in self.layer_colors],
                    visible=[control.value for control in self.layer_visible], ink=self.ink_color.value)

    def page_settings(self):
        return dict(paper=self.paper.value, margin=self.margin.value,
                    orientation=self.orientation.value,
                    stroke_mm=self.point_size.value if self.method.value in ("points", "voronoi") else self.stroke.value)

    def render(self):
        if self.source is None:
            self._message("Load a photo to start exploring.")
            return
        if self._busy:
            return
        self._busy = True
        self.export_button.disabled = self.pin_button.disabled = self.update_button.disabled = True
        self._message("Building drawing…")
        started = time.perf_counter()
        try:
            settings = self.settings()
            if self._base_drawing is None:
                image = self.source.copy()
                if settings["working_size"] != "original":
                    image.thumbnail((settings["working_size"], settings["working_size"]), Image.Resampling.LANCZOS)
                image = ImageEnhance.Brightness(image).enhance(settings["adjustments"]["brightness"])
                image = ImageEnhance.Contrast(image).enhance(settings["adjustments"]["contrast"])
                if settings["adjustments"]["invert"]:
                    image = ImageOps.invert(image)
                self.photo = pp.Photo(image, name=self.source_name, verbose=False, **settings["tracing"])
                if self.method.value == 'bitmap':
                    self.photo.trace_image = self.trace_source
                # Keep the adjustments; Photo's automatic contrast would undo them.
                self.photo.bw = image.convert("L")
                params = settings["parameters"]
                key = self.method.value
                if key in ("topo", "channels"):
                    params = {**params, "optimize": False}
                function = {"bitmap": pp.trace_bitmap, "trace": pp.trace_lines, "topo": pp.topo_contours, "channels": pp.channel_lines,
                            "ridges": pp.ridgelines, "hatch": pp.crosshatch,
                            "circles": pp.circle_halftone, "scribble": pp.circle_scribble, "mosaic": pp.mosaic,
                            "terrain3d": pp.terrain_3d, "points": pp.point_art,
                            "voronoi": pp.voronoi_stipple}[key]
                self._base_drawing = function(self.photo, **params)
            self.drawing = pp.color_layers(self._base_drawing, self.photo, **settings["colors"])
            self._dirty = False
            self._render_settings = settings
            self.trace_info.value = (f"<small>Using {self.photo.feature} · {self.photo.layout} · "
                                     f"{self.photo.direction}</small>")
            self._update_controls()
            self._show_source()
            self._paint()
            if len(self.drawing):
                self._message(f"Updated in {time.perf_counter() - started:.2f}s · {self.photo.W} × {self.photo.H} working pixels")
            else:
                self._message("No lines at these settings. Enable a color layer, try Detailed, or lower the cutoff / minimum size.")
        except Exception as exc:
            self._dirty = True
            self.drawing = None
            self.preview.value = b""
            self.stats.value = ""
            self._message(f"Could not build drawing: {exc}", error=True)
        finally:
            self._busy = False
            self.update_button.disabled = False
            self.export_button.disabled = self.pin_button.disabled = self._dirty or not bool(self.drawing)

    def _paint(self):
        self.preview.value = drawing_png(self.drawing, **self.page_settings(),
                                         background=self.photo.img,
                                         opacity=0 if self._render_settings["method"] == "terrain3d" else self.overlay.value, dpi=85,
                                         zoom=self.zoom.value, pan_x=self.pan_x.value / 100,
                                         pan_y=self.pan_y.value / 100)
        self._render_settings["page"] = self.page_settings()
        scale = self.drawing.page_layout(self.paper.value, self.margin.value, self.orientation.value)[2]
        dots = self._render_settings["method"] in ("points", "voronoi")
        unit = "dots" if dots else "strokes"
        detail = (f"{self.point_size.value:.2f} mm dots" if dots else
                  f"{self.drawing.n_points:,} points · {self.drawing.pen_down * scale / 1000:.2f} m of ink · {self.stroke.value:.2f} mm pen")
        self.stats.value = f"<p><b>{len(self.drawing):,} {unit}</b> · {detail} · {escape(self.paper.value)}</p>"
        self.layer_legend.value = " &nbsp; ".join(
            f'<span style="color:{color}">●</span> {escape(name)} · {self.drawing.path_layers.count(name):,} {unit}'
            for name, color in self.drawing.layer_colors.items())

    def _view_changed(self, change=None):
        if self._view_suspended:
            return
        zoomed = self.zoom.value > 1
        self.pan_x.disabled = self.pan_y.disabled = not zoomed
        self.pan_controls.layout.display = "" if zoomed else "none"
        # Viewing never regenerates paths or makes a pending edit exportable.
        self._preview_changed(change)

    def fit_preview(self, repaint=True):
        """Reset the drawing viewport without changing drawing or page settings."""
        self._view_suspended = True
        try:
            self.zoom.value = 1.0
            self.pan_x.value = self.pan_y.value = 50
        finally:
            self._view_suspended = False
        self.pan_x.disabled = self.pan_y.disabled = True
        self.pan_controls.layout.display = "none"
        if repaint:
            self._view_changed()

    def _preview_changed(self, change):
        if self.drawing is not None and not self._dirty:
            try:
                self._paint()
                self.export_status.value = ""
            except Exception as exc:
                self._dirty = True
                self.drawing = None
                self.export_button.disabled = self.pin_button.disabled = True
                self._message(f"Could not update preview: {exc}", error=True)

    def pin(self):
        if self._dirty or not self.drawing:
            return
        self.reference.value = bytes(self.preview.value)
        self.reference_label.value = (f"<b>PINNED · {escape(METHODS[self.method.value][0])}"
                                      f" · {self.zoom.value:g}×</b>")
        self.reference_box.layout.display = ""

    def export(self):
        """Save the exact displayed paths plus a settings record to a fresh folder."""
        if self._dirty or not self.drawing:
            self._message("Update the preview to a drawing with lines before saving.", error=True)
            return None
        try:
            root = Path(self.output_dir.value).expanduser()
            stem = re.sub(r"[^\w.-]+", "_", self.source_name).strip(".") or "photo"
            folder = root / f"{stem}_{self.method.value}_{datetime.now():%Y%m%d_%H%M%S_%f}"
            folder.mkdir(parents=True, exist_ok=False)
            self.drawing.save_svg(folder / "drawing.svg", **self.page_settings())
            (folder / "drawing.png").write_bytes(drawing_png(self.drawing, **self.page_settings(), dpi=180))
            settings = {**self._render_settings, "working_dimensions": [self.photo.W, self.photo.H]}
            (folder / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf8")
            plan = self.drawing.pen_plan(**self.page_settings())
            (folder / "pen-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf8")
            (folder / "PEN_ORDER.txt").write_text(pp.pen_change_instructions(plan), encoding="utf8")
            (folder / "layers").mkdir()
            for item in plan['passes']:
                self.drawing.select_layers([item['name']]).save_svg(folder / item['file'], **self.page_settings())
            self.last_export = folder.resolve()
            extra = " + per-color SVGs in layers/" if self._render_settings["colors"]["mode"] != "single" else ""
            self.export_status.value = f"<b>Saved drawing.svg, drawing.png and settings.json{extra}</b><br>{escape(str(self.last_export))}"
            return self.last_export
        except Exception as exc:
            self._message(f"Could not save drawing: {exc}", error=True)
            return None
