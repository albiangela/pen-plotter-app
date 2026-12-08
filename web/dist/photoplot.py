"""
photoplot: turn photos into pen-plotter line drawings and send them to an AxiDraw.

    import photoplot as pp

    photo = pp.Photo("/path/to/photo.jpg")         # loads + auto-detects what to trace
    drawing = pp.channel_lines(photo)               # or pp.ridgelines / pp.topo_contours
    drawing.preview()
    drawing.save_svg("out.svg", paper="A4", margin=15)   # true paper size, in mm

    plotter = pp.Plotter(model="A3", speed_pendown=25)
    plotter.estimate(drawing, paper="A4")           # time estimate, no movement
    plotter.plot(drawing, paper="A4")               # press the AxiDraw button (or Ctrl-C) to pause
    plotter.resume()                                # continue a paused plot

Drawing functions return a Drawing: polylines or single points in pixel units;
trace_bitmap returns a BitmapDrawing retaining Potrace's cubic Bézier curves
(photo coordinates, or a projected canvas for 3D views). Paper size, margins and orientation are only applied when saving
an SVG or plotting, so the same drawing can go on any paper.
"""

from __future__ import annotations

import time
from html import escape
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import to_hex
from matplotlib.figure import Figure
import numpy as np
from PIL import Image, ImageOps
from scipy.interpolate import CubicSpline
from scipy.ndimage import (binary_closing, correlate, gaussian_filter, gaussian_filter1d,
                           label, map_coordinates, sobel)
from scipy.spatial import cKDTree

# Portrait sizes in mm.
PAPER = {
    "A6": (105, 148),
    "A5": (148, 210),
    "A4": (210, 297),
    "A3": (297, 420),
    "A2": (420, 594),
    "letter": (215.9, 279.4),
    "legal": (215.9, 355.6),
    "tabloid": (279.4, 431.8),
    "B4": (250, 353),
    "B5": (176, 250),
    "4x6": (101.6, 152.4),
    "5x7": (127, 177.8),
    "8x10": (203.2, 254),
}

# AxiDraw model numbers used by the AxiDraw software.
MODELS = {"V3": 1, "A4": 1, "SE/A4": 1, "A3": 2, "SE/A3": 2, "XLX": 3, "MiniKit": 4, "A1": 5, "SE/A1": 5, "A2": 6, "SE/A2": 6}


# --------------------------------------------------------------------------------------
# Photo: loading and deciding what to trace
# --------------------------------------------------------------------------------------

def _paper_rgb(image):
    """Apply camera orientation and place transparent drawings on white paper."""
    image = ImageOps.exif_transpose(image)
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    return image.convert("RGB")


class Photo:
    """
    A photo plus automatic choices for the line drawings:

    feature:   "turquoise" (reef channels in colour photos), "bright" (light subject on dark),
               "dark" (dark subject on light)
    layout:    "texture" (pattern filling the frame, e.g. reef) or "subject" (one shape, e.g. a ray)
    direction: textures only: "vertical", "horizontal" or "none"

    Each is detected when left on "auto"; pass a value to override.
    """

    def __init__(self, path, feature="auto", layout="auto", direction="auto", verbose=True,
                 name=None):
        # PIL images let notebook uploads and adjusted previews stay in memory.
        if isinstance(path, Image.Image):
            self.path = Path(name or "photo")
            self.trace_image = ImageOps.exif_transpose(path).copy()
            self.img = _paper_rgb(path)
        else:
            self.path = Path(path)
            with Image.open(self.path) as source:
                self.trace_image = ImageOps.exif_transpose(source).copy()
                self.img = _paper_rgb(source)
        self.W, self.H = self.img.size
        if min(self.W, self.H) < 2:
            raise ValueError("Photos must be at least 2 pixels wide and high.")
        self.bw = ImageOps.autocontrast(self.img.convert("L"), cutoff=1)

        rgb = self._rgb(4)
        lum = rgb @ [0.299, 0.587, 0.114]
        colourful = (rgb.max(-1) - rgb.min(-1)).mean() > 0.08 and (rgb[..., 2] - rgb[..., 0]).std() > 0.05
        self.feature = feature if feature != "auto" else (
            "turquoise" if colourful else ("bright" if lum.mean() < 0.5 else "dark"))

        f = gaussian_filter(self.feature_map(4), 3)
        g = np.hypot(sobel(f, 0), sobel(f, 1))
        self.edge_coverage = float((g > 0.2 * np.percentile(g, 99.5)).mean())  # share of frame with edges
        self.layout = layout if layout != "auto" else ("texture" if self.edge_coverage > 0.1 else "subject")

        ratio = (sobel(f, 1) ** 2).sum() / ((sobel(f, 0) ** 2).sum() + 1e-12)
        self.direction = direction if direction != "auto" else (
            "none" if self.layout == "subject" else
            "vertical" if ratio > 1.5 else "horizontal" if ratio < 1 / 1.5 else "none")

        if verbose:
            print(self)

    def __repr__(self):
        return (f"Photo({self.path.name}, {self.W}x{self.H}) tracing: {self.feature} | "
                f"layout: {self.layout} (edge coverage {self.edge_coverage:.2f}) | direction: {self.direction}")

    @property
    def name(self):
        return self.path.stem

    def _rgb(self, ds):
        return np.asarray(self.img.resize(self.sample_size(ds), Image.LANCZOS), float) / 255

    def sample_size(self, ds):
        if ds <= 0:
            raise ValueError("downsample must be positive")
        return max(2, int(self.W / ds)), max(2, int(self.H / ds))

    def feature_map(self, ds, feature=None):
        """Downsampled map where the thing to draw (channels, subject) is HIGH."""
        rgb = self._rgb(ds)
        lum = rgb @ [0.299, 0.587, 0.114]
        return {"turquoise": rgb[..., 2] - rgb[..., 0], "bright": lum, "dark": -lum}[feature or self.feature]

    def show(self, bw=True, width=12):
        plt.figure(figsize=(width, width * self.H / self.W))
        plt.imshow(self.bw if bw else self.img, cmap="gray" if bw else None)
        plt.axis("off")
        plt.show()


def _detrend(f, scale):
    """Remove large-scale gradients and even out faint vs strong areas."""
    f = f - gaussian_filter(f, scale)
    return f / (np.sqrt(gaussian_filter(f ** 2, scale)) + 1e-6)


def _otsu(f):
    """Threshold that best splits f into two groups."""
    hist, edges = np.histogram(f, 256)
    mids = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(hist)
    w1 = w0[-1] - w0
    m0 = np.cumsum(hist * mids) / np.maximum(w0, 1)
    m1 = (np.sum(hist * mids) - np.cumsum(hist * mids)) / np.maximum(w1, 1)
    return mids[np.argmax(w0 * w1 * (m0 - m1) ** 2)]


def _contour_segments(field, levels):
    levels = np.unique(levels)
    levels = levels[(levels > field.min()) & (levels < field.max())]
    if not len(levels):
        return []
    # Do not close or reuse a caller's active notebook figure.
    cs = Figure().subplots().contour(field, levels=levels)
    return [seg for segs in cs.allsegs for seg in segs if len(seg) > 2]


def _pixel_scale(photo, field):
    return np.array([(photo.W - 1) / (field.shape[1] - 1),
                     (photo.H - 1) / (field.shape[0] - 1)])


# --------------------------------------------------------------------------------------
# Drawing: a set of polylines, with preview / export / plot-ordering helpers
# --------------------------------------------------------------------------------------

class Drawing:
    """Paths in pixel units, y down. A one-vertex path is an isolated round dot.

    Dot diameter follows the selected stroke width in previews and exports.
    SVG dots are filled circles; multi-vertex paths remain pen strokes.
    """

    def __init__(self, paths, width, height, name="drawing", *, source_paths=None,
                 path_layers=None, layer_colors=None):
        paths = list(paths)
        source_paths = paths if source_paths is None else list(source_paths)
        path_layers = ["Ink"] * len(paths) if path_layers is None else list(path_layers)
        if len(source_paths) != len(paths) or len(path_layers) != len(paths):
            raise ValueError("Every path needs matching source coordinates and a layer name.")
        palette = {"Ink": "black"} if layer_colors is None else layer_colors
        self.layer_colors = {key: to_hex(color) for key, color in palette.items()}
        self.paths, self.source_paths, self.path_layers = [], [], []
        for path, source, layer in zip(paths, source_paths, path_layers):
            path, source = np.asarray(path, float), np.asarray(source, float)
            if source.shape != path.shape or layer not in self.layer_colors:
                raise ValueError("Source coordinates must match the path, and its layer needs a color.")
            if len(path) > 0:
                self.paths.append(path)
                self.source_paths.append(source)
                self.path_layers.append(layer)
        self.width, self.height = width, height
        self.name = name

    @property
    def colors(self):
        return [self.layer_colors[layer] for layer in self.path_layers]

    def select_layers(self, names):
        """Keep selected pen layers on the same canvas for registered exports."""
        names = set(names)
        ids = [i for i, layer in enumerate(self.path_layers) if layer in names]
        return Drawing([self.paths[i] for i in ids], self.width, self.height, self.name,
                       source_paths=[self.source_paths[i] for i in ids],
                       path_layers=[self.path_layers[i] for i in ids],
                       layer_colors={k: v for k, v in self.layer_colors.items() if k in names})

    def __len__(self):
        return len(self.paths)

    def __repr__(self):
        return f"Drawing({self.name}: {self.summary()})"

    @property
    def n_points(self):
        return sum(len(p) for p in self.paths)

    @property
    def pen_down(self):
        return sum(np.hypot(*np.diff(p, axis=0).T).sum() for p in self.paths)

    @property
    def pen_up(self):
        return sum(np.hypot(*(b[0] - a[-1])) for a, b in zip(self.paths, self.paths[1:]))

    def summary(self, paper=None, margin=15, orientation="auto"):
        """Line count and travel; in mm on the page if paper is given, else in photo pixels."""
        unit = "dots" if self.paths and all(len(p) == 1 for p in self.paths) else "lines"
        if paper is None:
            return (f"{len(self)} {unit}, {self.n_points} points, "
                    f"pen-down {self.pen_down:.0f} px, pen-up {self.pen_up:.0f} px")
        scale = self.page_layout(paper, margin, orientation)[2]
        return (f"{len(self)} {unit} on {paper}: pen-down {self.pen_down * scale / 1000:.1f} m, "
                f"pen-up {self.pen_up * scale / 1000:.1f} m")

    def optimize(self):
        """Reorder (and flip) paths greedily to cut pen-up travel. Returns a new Drawing."""
        if not self.paths:
            return self
        starts = np.array([p[0] for p in self.paths])
        ends = np.array([p[-1] for p in self.paths])
        left = np.ones(len(self.paths), bool)
        pos = np.zeros(2)
        out, sources, layers = [], [], []
        for _ in range(len(self.paths)):
            ds = np.where(left, np.hypot(*(starts - pos).T), np.inf)
            de = np.where(left, np.hypot(*(ends - pos).T), np.inf)
            i_s, i_e = int(ds.argmin()), int(de.argmin())
            if ds[i_s] <= de[i_e]:
                i, p = i_s, self.paths[i_s]
            else:
                i, p = i_e, self.paths[i_e][::-1]
            left[i] = False
            out.append(p)
            sources.append(self.source_paths[i] if ds[i_s] <= de[i_e] else self.source_paths[i][::-1])
            layers.append(self.path_layers[i])
            pos = p[-1]
        return Drawing(out, self.width, self.height, self.name, source_paths=sources,
                       path_layers=layers, layer_colors=self.layer_colors)

    # ----- display / raster export -----

    def figure(self, lw=0.8, background=None, dpi=200):
        """Full-resolution figure (photo pixel size at the given dpi)."""
        fig = plt.figure(figsize=(self.width / dpi, self.height / dpi), dpi=dpi)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.axis("off")
        if background is not None:
            ax.imshow(background, cmap="gray", extent=(0, self.width, self.height, 0), vmin=0, vmax=255)
        dots, dot_colors = [], []
        for p, color in zip(self.paths, self.colors):
            if len(p) > 1:
                ax.plot(p[:, 0], p[:, 1], color=color, lw=lw, solid_capstyle="round", solid_joinstyle="round")
            else:
                dots.append(p[0])
                dot_colors.append(color)
        if dots:
            centers = np.asarray(dots)
            ax.scatter(centers[:, 0], centers[:, 1], s=lw ** 2, c=dot_colors, marker="o", linewidths=0)
        ax.set_xlim(0, self.width)
        ax.set_ylim(self.height, 0)
        return fig

    def preview(self, lw=1.0, background=None, width=12):
        """Show inline; background can be e.g. photo.bw to see lines over the photo."""
        print(self.summary())
        fig = self.figure(lw=lw, background=background, dpi=100)
        fig.set_size_inches(width, width * self.height / self.width)
        plt.show()

    def save_png(self, path, lw=0.8, background=None, dpi=200):
        fig = self.figure(lw=lw, background=background, dpi=dpi)
        fig.savefig(path, dpi=dpi, facecolor="white")
        plt.close(fig)
        return Path(path)

    # ----- paper layout / SVG -----

    def page_layout(self, paper="A4", margin=15, orientation="auto"):
        """(page_w_mm, page_h_mm, scale mm-per-px, offset_x, offset_y) to fit and centre on the page."""
        pw, ph = PAPER[paper] if isinstance(paper, str) else paper
        landscape = self.width >= self.height if orientation == "auto" else orientation == "landscape"
        if landscape != (pw >= ph):
            pw, ph = ph, pw
        scale = min((pw - 2 * margin) / self.width, (ph - 2 * margin) / self.height)
        ox = (pw - self.width * scale) / 2
        oy = (ph - self.height * scale) / 2
        return pw, ph, scale, ox, oy

    def to_svg(self, paper="A4", margin=15, orientation="auto", stroke_mm=0.3):
        """SVG text at true paper size (mm). The AxiDraw rotates portrait pages automatically."""
        pw, ph, scale, ox, oy = self.page_layout(paper, margin, orientation)
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{pw:g}mm" height="{ph:g}mm" viewBox="0 0 {pw:g} {ph:g}">',
            f'<g fill="none" stroke="black" stroke-width="{stroke_mm:g}" stroke-linecap="round" stroke-linejoin="round">',
        ]
        for index, (layer, color) in enumerate(self.layer_colors.items(), 1):
            lines.append(f'<g id="layer-{index}" inkscape:groupmode="layer" inkscape:label="{escape(layer, quote=True)}" stroke="{color}">')
            for p, name in zip(self.paths, self.path_layers):
                if name == layer:
                    if len(p) == 1:
                        x, y = p[0] * scale + [ox, oy]
                        lines.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{stroke_mm / 2:g}" fill="{color}" stroke="none"/>')
                    else:
                        pts = " ".join(f"{ox + x * scale:.3f},{oy + y * scale:.3f}" for x, y in p)
                        lines.append(f'<polyline points="{pts}"/>')
            lines.append('</g>')
        lines += ["</g>", "</svg>"]
        return "\n".join(lines)

    def save_svg(self, path, paper="A4", margin=15, orientation="auto", stroke_mm=0.3):
        path = Path(path)
        path.write_text(self.to_svg(paper, margin, orientation, stroke_mm), encoding="utf8")
        return path

    def pen_plan(self, **page):
        """Number only nonempty passes; retain the full page for every pen."""
        scale = self.page_layout(**{k: v for k, v in page.items() if k != 'stroke_mm'})[2]
        passes = []
        for name, color in self.layer_colors.items():
            layer = self.select_layers([name])
            if not len(layer):
                continue
            number = len(passes) + 1
            slug = ''.join(c.lower() if c.isascii() and c.isalnum() else '_' for c in name).strip('_') or 'ink'
            passes.append(dict(number=number, name=name, color=color, marks=len(layer),
                               file=f'layers/{number:02d}_{slug}.svg',
                               draw_mm=round(float(layer.pen_down * scale), 3),
                               travel_mm=round(float(layer.pen_up * scale), 3)))
        return dict(passes=passes, marks=sum(p['marks'] for p in passes),
                    draw_mm=round(sum(p['draw_mm'] for p in passes), 3),
                    travel_mm=round(sum(p['travel_mm'] for p in passes), 3))


class BitmapDrawing(Drawing):
    """Closed Potrace Béziers. Samples serve travel estimates; SVG keeps the curves."""

    def __init__(self, curves, width, height, name='bitmap', *, filled=True, ink='#000000'):
        from matplotlib.path import Path as MplPath
        self.curves = list(curves)
        self.filled, self.ink = filled, to_hex(ink)
        paths = []
        for vertices, codes in self.curves:
            # Adaptive subdivision is only for distance estimates and selection stats.
            # No sampled vertex is used to write the SVG or raster preview.
            polygons = MplPath(vertices, codes).to_polygons(closed_only=False)
            paths.extend(polygons)
        super().__init__(paths, width, height, name, layer_colors={'Ink': self.ink})

    def select_layers(self, names):
        return BitmapDrawing(self.curves if 'Ink' in names else [], self.width, self.height,
                             self.name, filled=self.filled, ink=self.ink)

    def recolor(self, ink):
        return BitmapDrawing(self.curves, self.width, self.height, self.name, filled=self.filled, ink=ink)

    def optimize(self):
        # Preserve Potrace contour order and winding, including nested holes.
        return self

    def paint(self, ax, scale=1, offset=(0, 0), linewidth=.8):
        from matplotlib.path import Path as MplPath
        from matplotlib.patches import PathPatch
        if not self.curves:
            return
        vertices = np.concatenate([p * scale + offset for p, _ in self.curves])
        codes = np.concatenate([c for _, c in self.curves])
        ax.add_patch(PathPatch(MplPath(vertices, codes), facecolor=self.ink if self.filled else 'none',
                               edgecolor='none' if self.filled else self.ink, linewidth=linewidth,
                               capstyle='round', joinstyle='round'))

    def figure(self, lw=.8, background=None, dpi=200):
        fig = plt.figure(figsize=(self.width / dpi, self.height / dpi), dpi=dpi)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.axis('off')
        if background is not None:
            ax.imshow(background, extent=(0, self.width, self.height, 0))
        self.paint(ax, linewidth=lw)
        ax.set_xlim(0, self.width)
        ax.set_ylim(self.height, 0)
        return fig

    def to_svg(self, paper='A4', margin=15, orientation='auto', stroke_mm=.3):
        pw, ph, scale, ox, oy = self.page_layout(paper, margin, orientation)
        paths = []
        for vertices, codes in self.curves:
            points, commands, i = vertices * scale + [ox, oy], [], 0
            while i < len(codes):
                code = codes[i]
                if code == 79:
                    commands.append('Z')
                    i += 1
                    continue
                count, command = (3, 'C') if code == 4 else (1, 'M' if code == 1 else 'L')
                commands.append(command + ' '.join(f'{x:.6f},{y:.6f}' for x, y in points[i:i+count]))
                i += count
            paths.append(' '.join(commands))
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{pw:g}mm" height="{ph:g}mm" viewBox="0 0 {pw:g} {ph:g}">',
                 '<g id="layer-1" inkscape:groupmode="layer" inkscape:label="Ink">']
        if self.filled and paths:
            # One compound path retains the winding of holes, as in Inkscape.
            lines.append(f'<path fill="{self.ink}" fill-rule="nonzero" stroke="none" d="{" ".join(paths)}"/>')
        elif paths:
            lines.extend(f'<path fill="none" stroke="{self.ink}" stroke-width="{stroke_mm:g}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/>' for d in paths)
        return '\n'.join(lines + ['</g>', '</svg>'])


def trace_bitmap(photo, cutoff=.45, speckles=2, corners=1., optimize=.2,
                 optimize_curves=True, invert=False, output='filled', downsample=1):
    """Inkscape-style Brightness cutoff using Potrace, at original resolution.

    Higher cutoff includes lighter pixels. Speckles is Potrace's largest ignored
    area; 0 keeps single pixels. Corners and optimize map to alphamax/opttolerance.
    Filled SVG retains the original ink shape; a physical pen follows its boundaries.
    Output 'paths' previews those same curves with the chosen pen width.
    """
    from potrace_backend import brightness_mask, trace
    if (not np.isfinite([cutoff, speckles, corners, optimize]).all()
            or not 0 <= cutoff <= 1 or speckles < 0 or int(speckles) != speckles
            or not 0 <= corners <= 1.3334 or optimize < 0
            or output not in ('filled', 'paths')
            or not isinstance(invert, (bool, np.bool_))
            or not isinstance(optimize_curves, (bool, np.bool_))):
        raise ValueError('Use cutoff 0–1, whole nonnegative speckles, corners 0–1.3333, '
                         'nonnegative optimization, and filled or paths output.')
    mask = brightness_mask(getattr(photo, 'trace_image', photo.img), cutoff)
    if invert:
        mask = ~mask
    curves = trace(mask, speckles, corners, optimize_curves, optimize)
    return BitmapDrawing(curves, photo.W, photo.H, f'{photo.name}_bitmap', filled=output == 'filled')


def pen_change_instructions(plan):
    """Operator instructions accompanying an exported, ordered set of SVGs."""
    lines = ['PHOTO / INK — PEN ORDER', '',
             'Each pass uses one physical pen. Preview colors identify your chosen inks.',
             'Keep the paper, backing sheet, and machine fixed for the entire drawing.',
             'Use the numbered files below at their original size. Do not fit each layer to its marks.',
             'drawing.svg combines every color; it does NOT pause for pen changes.',
             '', 'From the repository folder, estimate and plot each selected layer with axidraw_job.py.',
             'Use --model A4 or --model A3 and your calibrated pen settings.',
             'Wait for status "completed" and the raised pen to stop before changing it.',
             'If status is "paused" or "homed", resume that SAME job and finish it first.',
             'An interrupted or failed job is not a completed pass. Do not advance to the next color.', '']
    for p in plan['passes']:
        lines += [f"PASS {p['number']} / {len(plan['passes'])}: {p['name']} — {p['color']}",
                  f"  Load this pen, then plot {p['file']} ({p['marks']} marks).",
                  '  After status "completed": change to the next listed pen.' if p != plan['passes'][-1]
                  else '  After status "completed": the drawing is finished.', '']
    return '\n'.join(lines)


# --------------------------------------------------------------------------------------
# Drawing styles
# --------------------------------------------------------------------------------------

def _thin_ink(mask):
    """Topology-preserving, two-pass thinning to one-pixel-wide ink strokes."""
    ink = np.pad(mask.astype(np.uint8), 1)
    codes = np.arange(256)[:, None]
    neighbors = (codes & (1 << np.arange(8))) != 0  # N, NE, E, SE, S, SW, W, NW
    count = neighbors.sum(axis=1)
    transitions = (~neighbors & np.roll(neighbors, -1, axis=1)).sum(axis=1)
    north, east, south, west = neighbors[:, ::2].T
    removable = (count >= 2) & (count <= 6) & (transitions == 1)
    tables = (removable & ~(north & east & south) & ~(east & south & west),
              removable & ~(north & east & west) & ~(north & south & west))
    weights = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], dtype=np.uint8)
    while True:
        changed = False
        for table in tables:
            remove = (ink != 0) & table[correlate(ink, weights, mode="constant")]
            if remove.any():
                ink[remove] = 0
                changed = True
        if not changed:
            return ink[1:-1, 1:-1].astype(bool)


def _ink_paths(skeleton):
    """Walk every skeleton edge once, splitting strokes at junctions and gaps."""
    height, width = skeleton.shape
    graph = {int(i): [] for i in np.flatnonzero(skeleton)}
    for node in graph:
        y, x = divmod(node, width)
        for dx, dy in ((1, 0), (0, 1), (1, 1), (-1, 1)):
            if not (0 <= x + dx < width and y + dy < height):
                continue
            other = node + dy * width + dx
            if other not in graph:
                continue
            # A diagonal beside an orthogonal connection is a shortcut, not a branch.
            if dx and dy and (node + dx in graph or node + dy * width in graph):
                continue
            graph[node].append(other)
            graph[other].append(node)

    visited = set()
    paths = []

    def walk(start, neighbor):
        path = [start]
        previous, current = start, neighbor
        while True:
            visited.add((min(previous, current), max(previous, current)))
            path.append(current)
            if current == start or len(graph[current]) != 2:
                break
            following = next(n for n in graph[current] if n != previous)
            previous, current = current, following
        paths.append(np.array([(node % width, node // width) for node in path], dtype=float))

    for node, neighbors in graph.items():
        if not neighbors:
            paths.append(np.array([[node % width, node // width]], dtype=float))
        elif len(neighbors) != 2:
            for other in neighbors:
                if (min(node, other), max(node, other)) not in visited:
                    walk(node, other)
    # Components without endpoints are closed loops.
    for node, neighbors in graph.items():
        for other in neighbors:
            if (min(node, other), max(node, other)) not in visited:
                walk(node, other)
    return paths


def _simplify_ink(path, tolerance):
    """Iterative Ramer-Douglas-Peucker simplification; preserve loop closure."""
    if tolerance == 0 or len(path) < 3:
        return path
    if np.array_equal(path[0], path[-1]):
        split = int(np.argmax(np.linalg.norm(path - path[0], axis=1)))
        # A small loop must not collapse into an out-and-back segment.
        tolerance = min(tolerance, np.linalg.norm(path[split] - path[0]) / 4)
        return np.concatenate((_simplify_ink(path[:split + 1], tolerance)[:-1],
                               _simplify_ink(path[split:], tolerance)))
    keep = {0, len(path) - 1}
    pending = [(0, len(path) - 1)]
    while pending:
        first, last = pending.pop()
        if last - first < 2:
            continue
        delta = path[last] - path[first]
        points = path[first + 1:last] - path[first]
        length2 = float(delta @ delta)
        fraction = np.clip(points @ delta / length2, 0, 1) if length2 else np.zeros(len(points))
        distances = np.linalg.norm(points - fraction[:, None] * delta, axis=1)
        index = int(np.argmax(distances))
        if distances[index] > tolerance:
            split = first + 1 + index
            keep.add(split)
            pending.extend(((first, split), (split, last)))
    return path[sorted(keep)]


def original_trace_settings(settings):
    """Use the original black ink consistently in notebook, browser and exports."""
    if settings['method'] == 'bitmap':
        return {**settings, 'working_size': 'original',
                'adjustments': dict(brightness=1, contrast=1, invert=False),
                'parameters': {**settings['parameters'], 'downsample': 1},
                'colors': dict(mode='single', ink='#000000')}
    if settings["method"] != "trace" or not settings["parameters"].get("preserve", False):
        return settings
    return {**settings, "working_size": "original",
            "adjustments": dict(brightness=1, contrast=1, invert=False),
            "parameters": {**settings["parameters"], "polarity": "dark", "downsample": 1,
                           "despeckle": 0, "gap_close": 0, "smooth": 0, "simplify": 0},
            "colors": dict(mode="single", ink="#000000")}


def trace_lines(photo, threshold=0.5, despeckle=6, gap_close=0, simplify=0.6,
                smooth=1.0, polarity="auto", downsample=1, mode="centerline", preserve=False):
    """Vectorize a bitmap as ink centerlines or closed ink outlines.

    Threshold is minimum ink strength (0..1); lower it to include faint marks.
    Despeckle removes connected ink islands smaller than this area in working pixels.
    Gap closing is an optional morphological closing radius in sampled pixels.
    Smooth softens pixel stair steps; simplify bounds deviation from that smoothed path.
    Both use working pixels. Centerline follows strokes once, preserving junctions.
    Outline follows both sides of ink, preserving holes and closing border shapes.
    Outlines are unfilled pen paths; stroke width is set on export. These are sampled
    vector paths, not Inkscape's Potrace Bezier curves. A scan does not retain pen order.
    Preserve uses dark ink at native resolution, without removing small marks, closing
    gaps, smoothing, or simplification. Centerline still reduces thick ink to pen paths;
    it cannot retain the scan's varying stroke widths with one fixed-width pen.
    """
    if not isinstance(preserve, (bool, np.bool_)):
        raise ValueError("Preserve original lines must be true or false.")
    if preserve:
        despeckle = gap_close = smooth = simplify = 0
        downsample, polarity = 1, "dark"
    if (not np.isfinite([threshold, despeckle, gap_close, simplify, smooth, downsample]).all()
            or not 0 < threshold < 1 or despeckle < 0 or int(despeckle) != despeckle
            or not 0 <= gap_close <= 5 or int(gap_close) != gap_close
            or simplify < 0 or smooth < 0 or downsample < 1):
        raise ValueError("Trace needs a cutoff between 0 and 1, nonnegative speckle area, smoothing and simplification, "
                         "a whole gap radius from 0 to 5, and downsample at least 1.")
    if polarity not in ("auto", "dark", "bright"):
        raise ValueError("Trace ink must be auto, dark, or bright.")
    if mode not in ("centerline", "outline"):
        raise ValueError("Trace mode must be centerline or outline.")
    gray = np.asarray(photo.img.convert("L").resize(photo.sample_size(downsample), Image.Resampling.LANCZOS), float) / 255
    if np.ptp(gray) < 1e-6 and (mode == "centerline" or polarity == "auto"):
        return Drawing([], photo.W, photo.H, f"{photo.name}_trace")
    if polarity == "auto":
        border = np.concatenate((gray[0], gray[-1], gray[:, 0], gray[:, -1]))
        polarity = "dark" if np.median(border) >= 0.5 else "bright"
    ink = (1 - gray if polarity == "dark" else gray) >= threshold
    scale = _pixel_scale(photo, ink)
    # Remove dust before closing so isolated specks cannot be joined to a real stroke.
    if despeckle:
        components, _ = label(ink, structure=np.ones((3, 3)))
        areas = np.bincount(components.ravel()) * float(np.prod(scale))
        keep = areas >= despeckle
        keep[0] = False
        ink = keep[components]
    if gap_close:
        radius = int(gap_close)
        padded = np.pad(ink, radius + 1)
        padded = binary_closing(padded, structure=np.ones((3, 3)), iterations=radius)
        ink = padded[radius + 1:-radius - 1, radius + 1:-radius - 1]
    if mode == "outline":
        # A white border makes every silhouette (including cropped ink) a closed
        # contour. Inner contours retain holes without joining them to outer ones.
        raw_paths = [np.clip(path - 1, [0, 0], np.array(ink.shape[::-1]) - 1)
                     for path in _contour_segments(np.pad(ink, 1).astype(float), [0.5])]
        # Clipping at the image boundary can create repeated consecutive vertices.
        raw_paths = [path[np.r_[True, np.any(np.diff(path, axis=0) != 0, axis=1)]]
                     for path in raw_paths]
    else:
        skeleton = _thin_ink(ink)
        if preserve and ink.any():
            # Thinning can consume a tiny solid island (notably a 2×2 dot).
            # Retain one source-ink pixel for every otherwise lost component.
            islands, count = label(ink, structure=np.ones((3, 3)))
            represented = np.zeros(count + 1, dtype=bool)
            represented[islands[skeleton]] = True
            represented[0] = True
            if not represented.all():
                ys, xs = np.nonzero(~represented[islands])
                _, first = np.unique(islands[ys, xs], return_index=True)
                skeleton[ys[first], xs[first]] = True
        raw_paths = _ink_paths(skeleton)
    paths = []
    for path in raw_paths:
        path *= scale
        if smooth and len(path) > 2:
            # Keep junctions/endpoints fixed so independently smoothed branches still meet.
            closed = np.array_equal(path[0], path[-1])
            points = path[:-1] if closed else path
            sample_step = np.linalg.norm(np.diff(path, axis=0), axis=1).mean()
            softened = gaussian_filter1d(points, smooth / sample_step, axis=0,
                                         mode="wrap" if closed else "nearest")
            if closed:
                # The start of a loop can also be the junction of an attached branch.
                if mode == "centerline":
                    softened[0] = path[0]
                path = np.vstack((softened, softened[0]))
            else:
                softened[[0, -1]] = path[[0, -1]]
                path = softened
        paths.append(_simplify_ink(path, simplify))
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_trace")


def topo_contours(photo, n_levels=18, sigma=14, downsample=4, optimize=True):
    """Topographic-map lines: brightness as height, percentile-spaced iso-lines."""
    small = np.asarray(photo.bw.resize(photo.sample_size(downsample), Image.LANCZOS), float) / 255
    field = gaussian_filter(small, sigma)
    levels = np.unique(np.percentile(field, np.linspace(0, 100, n_levels + 2)[1:-1]))
    paths = [seg * _pixel_scale(photo, field) for seg in _contour_segments(field, levels)]
    drawing = Drawing(paths, photo.W, photo.H, f"{photo.name}_topo")
    return drawing.optimize() if optimize else drawing


def channel_lines(photo, downsample=4, along=16, across=2.5, detrend=30, percentile=82,
                  subject_levels=1, min_span=0.25, smooth=6, step=8, optimize=True):
    """
    Minimal flowing lines.
    texture: edges of reef channels (blur along the channel direction, keep long lines).
    subject: outline of the subject (+ subject_levels-1 nested lines inside).

    along/across/detrend are in downsampled pixels; if you halve downsample, double them
    to get the same look at finer resolution.
    """
    f = photo.feature_map(downsample)
    if photo.layout == "texture":
        sigma = {"vertical": (along, across), "horizontal": (across, along)}.get(photo.direction, across)
        field = _detrend(gaussian_filter(f, sigma), detrend)
        levels = [np.percentile(field, percentile)]
    else:
        # log scale so a dimly lit part of the subject still separates from a mostly black background
        field = gaussian_filter(f, across)
        field = np.log((field - field.min()) / (np.ptp(field) + 1e-12) + 0.01)
        levels = list(np.linspace(_otsu(field), np.percentile(field, 99.5), subject_levels + 1)[:-1])

    def span(seg):
        if photo.direction == "vertical":
            return np.ptp(seg[:, 1]) / photo.H
        if photo.direction == "horizontal":
            return np.ptp(seg[:, 0]) / photo.W
        return max(np.ptp(seg[:, 0]), np.ptp(seg[:, 1])) / max(photo.W, photo.H)

    def smooth_path(s):
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(s, axis=0).T))]
        closed = np.allclose(s[0], s[-1])
        t = np.linspace(0, d[-1], max(3 if closed else 2, int(np.ceil(d[-1] / step)) + 1))
        r = np.c_[np.interp(t, d, s[:, 0]), np.interp(t, d, s[:, 1])]
        if closed:
            r = r[:-1]
        if smooth > 0 and len(r) > 2:
            r = gaussian_filter1d(r, smooth, axis=0, mode="wrap" if closed else "nearest")
        if closed:
            r = np.vstack([r, r[0]])
        return r

    segs = [seg * _pixel_scale(photo, field) for seg in _contour_segments(field, levels)]
    paths = [smooth_path(s) for s in segs if span(s) >= min_span]
    drawing = Drawing(paths, photo.W, photo.H, f"{photo.name}_channel_lines")
    if not drawing.paths:
        print("Nothing kept: lower min_span, or (texture) lower percentile.")
    return drawing.optimize() if optimize else drawing


def ridgelines(photo, downsample=4, spacing=14, amp=0.10, blur=6, detrend=40, invert="auto",
               gap_percentile=85, min_seg=12):
    """
    Stacked horizontal lines pushed up by a height map, with hidden-line removal.
    texture: traced features are valleys with white gaps (reef channels).
    subject: the subject rises as a hill, no gaps.
    spacing is in full-size pixels; lower = denser, darker, slower to plot.
    """
    f = photo.feature_map(downsample)
    texture = photo.layout == "texture"
    if texture:
        f = _detrend(f, detrend)
    inv = texture if invert == "auto" else invert

    height = gaussian_filter(f, blur) * (-1 if inv else 1)
    height = (height - height.min()) / (np.ptp(height) + 1e-12)
    if texture and gap_percentile < 100:
        gap = gaussian_filter(f, 1.5) > np.percentile(f, gap_percentile)
    else:
        gap = np.zeros_like(height, bool)

    rows, cols = height.shape
    xs = np.arange(cols)
    lift = amp * rows
    horizon = np.full(cols, np.inf)  # highest point drawn so far in each column
    paths, sources = [], []
    for i, y0 in enumerate(np.arange(rows - 1, -lift, -spacing / downsample)):  # front to back
        r = int(np.clip(round(y0), 0, rows - 1))
        y = y0 - lift * height[r]
        visible = (y < horizon) & ~gap[r] & (y >= 0) & (y < rows)
        horizon = np.minimum(horizon, y)
        idx = np.flatnonzero(visible)
        runs = [s for s in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1) if len(s) >= min_seg]
        if i % 2:  # serpentine: alternate direction each row to cut pen-up travel
            runs = [s[::-1] for s in runs[::-1]]
        paths += [np.c_[xs[s], y[s]] * _pixel_scale(photo, height) for s in runs]
        sources += [np.c_[xs[s], np.full(len(s), r)] * _pixel_scale(photo, height) for s in runs]
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_ridgelines", source_paths=sources)


def crosshatch(photo, spacing=8, angle=30, layers=3, threshold=0.18, blur=1,
               min_length=3, downsample=2):
    """Shade dark areas with straight pen strokes, adding directions in deeper shadows.

    spacing/min_length are photo pixels; angle is degrees; threshold is the
    minimum darkness (0–1) that receives ink. Each extra layer requires darker tone.
    """
    if spacing <= 0 or min_length < 0 or not 1 <= layers <= 4 or not 0 <= threshold < 1:
        raise ValueError("Use positive spacing, 1–4 layers, and threshold in [0, 1).")
    gray = np.asarray(photo.bw.resize(photo.sample_size(downsample), Image.LANCZOS), float) / 255
    darkness = gaussian_filter(1 - gray, blur)
    scale = _pixel_scale(photo, darkness)
    corners = np.array([[0, 0], [photo.W - 1, 0], [0, photo.H - 1], [photo.W - 1, photo.H - 1]])
    paths = []
    for layer, offset in enumerate([0, 90, 45, -45][:layers]):
        theta = np.deg2rad(angle + offset)
        direction = np.array([np.cos(theta), np.sin(theta)])
        normal = np.array([-direction[1], direction[0]])
        along, across = corners @ direction, corners @ normal
        t = np.arange(along.min(), along.max() + 1, max(0.5, downsample / 2))
        cutoff = threshold + (1 - threshold) * layer / layers
        for i, distance in enumerate(np.arange(across.min(), across.max() + spacing, spacing)):
            points = t[:, None] * direction + distance * normal
            inside = ((points >= 0) & (points <= [photo.W - 1, photo.H - 1])).all(axis=1)
            values = map_coordinates(darkness, (points / scale)[:, ::-1].T, order=1, mode="nearest")
            idx = np.flatnonzero(inside & (values >= cutoff))
            runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
            strokes = [points[[r[0], r[-1]]] for r in runs
                       if len(r) > 1 and t[r[-1]] - t[r[0]] >= min_length]
            paths.extend([p[::-1] for p in strokes[::-1]] if i % 2 else strokes)
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_crosshatch")


def _property_map(photo, property, blur, downsample):
    """A 0–1 image property shared by tone-based drawing methods."""
    if property not in ("darkness", "brightness", "edges", "saturation"):
        raise ValueError("property must be darkness, brightness, edges, or saturation")
    if property == "saturation":
        rgb = photo._rgb(downsample)
        maximum = rgb.max(axis=-1)
        field = (maximum - rgb.min(axis=-1)) / np.maximum(maximum, 1e-12)
        return gaussian_filter(field, blur)
    gray = np.asarray(photo.bw.resize(photo.sample_size(downsample), Image.LANCZOS), float) / 255
    field = gaussian_filter(gray, blur)
    if property == "darkness":
        field = 1 - field
    elif property == "edges":
        field = np.hypot(sobel(field, axis=0), sobel(field, axis=1))
        # Keep sparse edges visible; flat images stay empty.
        scale = max(float(np.percentile(field, 99)), float(field.max()) * 0.1, 1e-12)
        field = np.clip(field / scale, 0, 1)
    return field


def _visible_3d_paths(paths, triangles, keep_attributes=False):
    """Clip projected XYZ polylines against opaque triangles; larger Z is nearer.

    Intersect each edge with triangle barycentric/depth half-spaces, then remove
    the union of hidden intervals. This preserves exact vector intersections
    without a raster depth buffer. A screen-space index limits candidate faces.
    keep_attributes retains columns after XYZ, interpolated at clipping points.
    """
    if not len(paths):
        return []
    triangles = np.asarray(triangles, float)
    columns = [0, 1, *range(3, paths[0].shape[1])] if keep_attributes else [0, 1]
    origin = triangles[:, 0, :2]
    sides = triangles[:, 1:, :2] - origin[:, None, :]
    determinant = sides[:, 0, 0] * sides[:, 1, 1] - sides[:, 0, 1] * sides[:, 1, 0]
    span = max(float(np.ptp(triangles[..., :2], axis=(0, 1)).max()), 1.0)
    keep = np.abs(determinant) > span ** 2 * 1e-12
    triangles, origin, sides, determinant = triangles[keep], origin[keep], sides[keep], determinant[keep]
    if not len(triangles):
        return [p[:, columns].copy() for p in paths]
    inverse = np.stack([np.column_stack([sides[:, 1, 1], -sides[:, 1, 0]]),
                        np.column_stack([-sides[:, 0, 1], sides[:, 0, 0]])], axis=1)
    inverse /= determinant[:, None, None]
    lower, upper = triangles[..., :2].min(axis=1), triangles[..., :2].max(axis=1)
    start = lower.min(axis=0)
    tile = span / 32
    buckets = {}
    for i, (lo, hi) in enumerate(zip(lower, upper)):
        first, last = np.floor((np.array([lo, hi]) - start) / tile).astype(int)
        for x in range(first[0], last[0] + 1):
            for y in range(first[1], last[1] + 1):
                buckets.setdefault((x, y), []).append(i)
    epsilon = max(float(np.ptp(triangles[..., 2])), span) * 1e-8

    def visible_intervals(a, b):
        lo, hi = np.minimum(a[:2], b[:2]), np.maximum(a[:2], b[:2])
        first, last = np.floor((np.array([lo, hi]) - start) / tile).astype(int)
        candidates = set()
        for x in range(first[0], last[0] + 1):
            for y in range(first[1], last[1] + 1):
                candidates.update(buckets.get((x, y), ()))
        if not candidates:
            return [(0.0, 1.0)]
        ids = np.fromiter(candidates, dtype=int)
        ids = ids[((lower[ids] <= hi) & (upper[ids] >= lo)).all(axis=1)]
        if not len(ids):
            return [(0.0, 1.0)]

        def half_spaces(point):
            weights = np.einsum('nij,nj->ni', inverse[ids], point[:2] - origin[ids])
            weights = np.column_stack([1 - weights.sum(axis=1), weights])
            depth = (weights * triangles[ids, :, 2]).sum(axis=1) - point[2] - epsilon
            return np.column_stack([weights + 1e-10, depth])

        values = half_spaces(a)
        slopes = half_spaces(b) - values
        moving = np.abs(slopes) > 1e-12
        crossing = np.divide(-values, slopes, out=np.zeros_like(values), where=moving)
        enter = np.maximum(0, np.where(moving & (slopes > 0), crossing, -np.inf).max(axis=1))
        leave = np.minimum(1, np.where(moving & (slopes < 0), crossing, np.inf).min(axis=1))
        intersects = (leave - enter > 1e-9) & ~((~moving) & (values < 0)).any(axis=1)
        intervals = sorted(zip(enter[intersects], leave[intersects]))
        visible, cursor = [], 0.0
        for left, right in intervals:
            if left > cursor + 1e-9:
                visible.append((cursor, left))
            cursor = max(cursor, right)
            if cursor >= 1:
                break
        if cursor < 1 - 1e-9:
            visible.append((cursor, 1.0))
        return visible

    result = []
    for path in paths:
        run = []
        for a, b in zip(path[:-1], path[1:]):
            if np.linalg.norm(b[:2] - a[:2]) < span * 1e-10:
                continue
            for left, right in visible_intervals(a, b):
                p, q = (a + left * (b - a))[columns], (a + right * (b - a))[columns]
                if run and np.linalg.norm(run[-1] - p) > span * 1e-9:
                    result.append(np.asarray(run))
                    run = []
                if not run:
                    run.append(p)
                run.append(q)
        if len(run) > 1:
            result.append(np.asarray(run))
    return result


def terrain_3d(photo, style="landscape", grid_size=36, relief=0.35, azimuth=35,
               elevation=30, blur=2.0, gamma=1.0, threshold=0.03,
               property="brightness", street_gap=20, hidden_lines=True, downsample=2,
               show_base=True):
    """An angled, orthographic height map as plotter-ready vector lines.

    landscape draws a continuous surface grid; city draws separated flat-roof
    blocks. Image tones describe height, not reconstructed scene depth.
    grid_size is the number of cells along the photo's longest side (2–100).
    relief is maximum height / longest side; elevation is degrees above ground
    (5–85), azimuth rotates around it. street_gap is the empty percentage of a
    city cell (1–80). Blur uses downsampled pixels. Hidden lines are clipped
    geometrically, and the result has its own canvas fitted to the projection.
    show_base=False removes the ground rectangle, landscape perimeter strokes,
    and corner supports, preserving interior grid lines and canvas placement.
    """
    values = (grid_size, relief, azimuth, elevation, blur, gamma, threshold, street_gap, downsample)
    if (not np.isfinite(values).all() or int(grid_size) != grid_size or not 2 <= grid_size <= 100
            or not 0 <= relief <= 2 or not 5 <= elevation <= 85 or blur < 0 or gamma <= 0
            or not 0 <= threshold < 1 or not 1 <= street_gap <= 80 or downsample <= 0):
        raise ValueError("Use 2–100 grid cells, relief in [0, 2], elevation in [5, 85], "
                         "nonnegative blur, positive gamma/downsample, threshold in [0, 1), "
                         "and street_gap in [1, 80].")
    if style not in ("landscape", "city"):
        raise ValueError("style must be landscape or city")
    field = _property_map(photo, property, blur, downsample)
    field = np.clip((field - threshold) / (1 - threshold), 0, 1) ** gamma
    longest = max(photo.W, photo.H)
    nx, ny = max(1, round(grid_size * photo.W / longest)), max(1, round(grid_size * photo.H / longest))
    xs, ys = np.linspace(0, photo.W - 1, nx + 1), np.linspace(0, photo.H - 1, ny + 1)
    paths, faces = [], []

    def heights(x, y):
        coords = np.array([y * (field.shape[0] - 1) / (photo.H - 1),
                           x * (field.shape[1] - 1) / (photo.W - 1)])
        return map_coordinates(field, coords, order=1, mode="nearest") * relief * longest

    def quad(a, b, c, d):
        faces.extend(([a, b, c], [a, c, d]))

    ground = np.array([[0, 0, 0], [photo.W - 1, 0, 0],
                       [photo.W - 1, photo.H - 1, 0], [0, photo.H - 1, 0]], float)
    quad(*ground)
    if style == "landscape":
        xx, yy = np.meshgrid(xs, ys)
        mesh = np.stack([xx, yy, heights(xx, yy)], axis=-1)
        paths.extend(mesh if show_base else mesh[1:-1])
        columns = mesh.transpose(1, 0, 2)
        paths.extend(columns if show_base else columns[1:-1])
        for row in range(ny):
            for col in range(nx):
                quad(mesh[row, col], mesh[row, col + 1], mesh[row + 1, col + 1], mesh[row + 1, col])
        # Solid perimeter walls hide the far side beneath elevated terrain.
        for boundary in (mesh[0], mesh[-1], mesh[:, 0], mesh[:, -1]):
            floor = boundary.copy()
            floor[:, 2] = 0
            for i in range(len(boundary) - 1):
                quad(boundary[i], boundary[i + 1], floor[i + 1], floor[i])
                if show_base and max(boundary[i, 2], boundary[i + 1, 2]) > longest * 1e-8:
                    paths.append(floor[i:i + 2])
        if show_base:
            for corner in (mesh[0, 0], mesh[0, -1], mesh[-1, -1], mesh[-1, 0]):
                paths.append(np.array([corner, [corner[0], corner[1], 0]]))
    else:
        if show_base:
            paths.append(ground[[0, 1, 2, 3, 0]])
        xx, yy = np.meshgrid((xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2)
        zz = heights(xx, yy)
        hx = (xs[1] - xs[0]) * (1 - street_gap / 100) / 2
        hy = (ys[1] - ys[0]) * (1 - street_gap / 100) / 2
        for x, y, z in zip(xx.flat, yy.flat, zz.flat):
            if z <= longest * 1e-8:
                continue
            floor = np.array([[x - hx, y - hy, 0], [x + hx, y - hy, 0],
                              [x + hx, y + hy, 0], [x - hx, y + hy, 0]])
            roof = floor + [0, 0, z]
            paths.extend([floor[[0, 1, 2, 3, 0]], roof[[0, 1, 2, 3, 0]]])
            quad(*roof)
            for i in range(4):
                j = (i + 1) % 4
                paths.append(np.array([floor[i], roof[i]]))
                quad(floor[i], floor[j], roof[j], roof[i])

    a, e = np.deg2rad([azimuth, elevation])
    camera = np.array([[np.cos(a), -np.sin(a), 0],
                       [np.sin(e) * np.sin(a), np.sin(e) * np.cos(a), -np.cos(e)],
                       [np.cos(e) * np.sin(a), np.cos(e) * np.cos(a), np.sin(e)]])
    projected = [np.column_stack([p @ camera.T, p[:, :2]]) for p in paths]
    triangles = np.asarray(faces) @ camera.T
    lines = (_visible_3d_paths(projected, triangles, keep_attributes=True) if hidden_lines
             else [p[:, [0, 1, 3, 4]] for p in projected])
    lo, hi = triangles[..., :2].min(axis=(0, 1)), triangles[..., :2].max(axis=(0, 1))
    padding = longest * 0.015
    size = hi - lo + 2 * padding
    lines = [p for p in lines if np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1).sum() > longest * 1e-8]
    return Drawing([p[:, :2] - lo + padding for p in lines], *size, name=f"{photo.name}_3d_{style}",
                   source_paths=[p[:, 2:] for p in lines])


def color_layers(drawing, photo, mode="subject", source="auto", threshold=0.15, n_layers=3,
                 colors=("#94a3b8", "#0f766e", "#d97706", "#7c3aed"),
                 visible=(True, True, True, True), ink="#000000"):
    """Color existing paths as a single ink, subject/background, or 2–4 tone bands.

    Subject separation is a tone threshold. Auto uses the median image-border
    brightness to choose a bright subject on dark, or a dark subject on light.
    Source coordinates carried by projected drawings keep colors attached to
    the image when the camera rotates. Boundaries are located by sampling at
    most one source pixel apart; paths split where the interpolated tone crosses
    a threshold. Existing vertices are preserved, with no added connecting ink.
    """
    if mode not in ("single", "subject", "bands"):
        raise ValueError("mode must be single, subject, or bands")
    if source not in ("auto", "brightness", "darkness", "saturation"):
        raise ValueError("source must be auto, brightness, darkness, or saturation")
    if not np.isfinite([threshold, n_layers]).all() or not 0 <= threshold <= 1 or int(n_layers) != n_layers or not 2 <= n_layers <= 4:
        raise ValueError("Use a threshold in [0, 1] and 2–4 tone layers.")
    n_layers = int(n_layers)
    if mode == "single":
        if isinstance(drawing, BitmapDrawing):
            return drawing.recolor(ink)
        return Drawing(drawing.paths, drawing.width, drawing.height, drawing.name,
                       source_paths=drawing.source_paths, layer_colors={"Ink": ink})
    names = ["Background", "Subject"] if mode == "subject" else [f"Tone {i + 1}" for i in range(n_layers)]
    if len(colors) < len(names) or len(visible) < len(names):
        raise ValueError("Supply a color and visibility value for each layer.")
    palette = dict(zip(names, colors))
    if source == "auto":
        gray = np.asarray(photo.bw, float) / 255
        border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
        source = "brightness" if np.median(border) < 0.5 else "darkness"
    field = _property_map(photo, source, blur=1, downsample=1)
    cuts = np.array([threshold]) if mode == "subject" else np.arange(1, n_layers) / n_layers
    paths, sources, labels = [], [], []

    def interpolate(points, positions):
        indices = np.minimum(np.floor(positions).astype(int), len(points) - 2)
        fractions = positions - indices
        return points[indices] + fractions[:, None] * (points[indices + 1] - points[indices])

    for path, original in zip(drawing.paths, drawing.source_paths):
        if len(path) == 1:
            value = map_coordinates(field, original[:, ::-1].T, order=1, mode="nearest")[0]
            layer = int(np.searchsorted(cuts, value, side="right"))
            if visible[layer]:
                paths.append(path)
                sources.append(original)
                labels.append(names[layer])
            continue
        count = len(original) - 1
        steps = np.maximum(1, np.ceil(np.linalg.norm(np.diff(original, axis=0), axis=1))).astype(int)
        starts = np.repeat(np.cumsum(steps) - steps, steps)
        positions = np.append(np.repeat(np.arange(count), steps)
                              + (np.arange(steps.sum()) - starts) / np.repeat(steps, steps), count)
        samples = interpolate(original, positions)
        values = map_coordinates(field, samples[:, ::-1].T, order=1, mode="nearest")
        crossings = [0.0, float(count)]
        for cutoff in cuts:
            ids = np.flatnonzero((values[:-1] < cutoff) != (values[1:] < cutoff))
            fractions = (cutoff - values[ids]) / (values[ids + 1] - values[ids])
            crossings.extend(positions[ids] + fractions * (positions[ids + 1] - positions[ids]))
        crossings = np.unique(crossings)
        for left, right in zip(crossings[:-1], crossings[1:]):
            if right - left < 1e-10:
                continue
            layer = int(np.searchsorted(cuts, np.interp((left + right) / 2, positions, values), side="right"))
            if not visible[layer]:
                continue
            vertices = np.arange(int(np.floor(left)) + 1, int(np.ceil(right)))
            knots = np.r_[left, vertices, right]
            paths.append(interpolate(path, knots))
            sources.append(interpolate(original, knots))
            labels.append(names[layer])
    return Drawing(paths, drawing.width, drawing.height, drawing.name, source_paths=sources,
                   path_layers=labels, layer_colors={name: palette[name] for i, name in enumerate(names) if visible[i]})


def point_art(photo, spacing=5, density=1.0, jitter=0.9, gamma=1.0, blur=1.0,
              threshold=0.03, seed=7, property="auto", downsample=2):
    """Stipple the photo with separate, fixed-size points, never joined by lines.

    At density <= 1, each spacing-sized cell has one candidate whose acceptance
    follows tone, gamma, and density. Above 1, density creates more candidates
    (spacing / sqrt(density)) while preserving the tone acceptance curve.
    Jitter (0–1) scatters candidates within their cells; seed is repeatable.
    Auto selects brightness on dark image borders and darkness on light ones.
    Spacing is in photo pixels, blur in downsampled pixels. Dot diameter is set
    by stroke_mm when exporting, or lw when calling Drawing.preview().
    """
    values = (spacing, density, jitter, gamma, blur, threshold, seed, downsample)
    if (not np.isfinite(values).all() or spacing <= 0 or not 0 <= density <= 8
            or not 0 <= jitter <= 1 or gamma <= 0 or blur < 0 or not 0 <= threshold < 1
            or seed < 0 or int(seed) != seed or downsample <= 0):
        raise ValueError("Use positive spacing/gamma/downsample, density in [0, 8], jitter in [0, 1], "
                         "nonnegative blur, threshold in [0, 1), and a nonnegative integer seed.")
    if property == "auto":
        gray = np.asarray(photo.bw, float) / 255
        border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
        property = "brightness" if np.median(border) < 0.5 else "darkness"
    field = _property_map(photo, property, blur, downsample)
    candidate_spacing = spacing / np.sqrt(max(1, density))
    nx, ny = max(1, int(photo.W / candidate_spacing)), max(1, int(photo.H / candidate_spacing))
    if nx * ny > 4_000_000:
        raise ValueError("This combination creates over 4 million possible dots. Increase Dot spacing or lower Dot density.")
    cell = np.array([photo.W / nx, photo.H / ny])
    x, y = np.meshgrid(np.arange(nx) + 0.5, np.arange(ny) + 0.5)
    rng = np.random.default_rng(int(seed))
    centers = np.column_stack([x.ravel(), y.ravel()]) * cell
    centers += rng.uniform(-0.45, 0.45, centers.shape) * cell * jitter
    values = map_coordinates(field, (centers / _pixel_scale(photo, field))[:, ::-1].T,
                             order=1, mode="nearest")
    strength = np.clip((values - threshold) / (1 - threshold), 0, 1)
    kept = rng.random(len(centers)) < min(1, density) * strength ** gamma
    centers = centers[kept]
    # Serpentine order reduces travel without ever connecting the dots.
    rows = np.floor(centers[:, 1] / cell[1]).astype(int)
    order = np.lexsort((np.where(rows % 2, -centers[:, 0], centers[:, 0]), rows))
    return Drawing([center[None, :] for center in centers[order]], photo.W, photo.H,
                   name=f"{photo.name}_points")


def voronoi_stipple(photo, n_points=2500, iterations=15, gamma=1.0, blur=1.0,
                    threshold=0.03, seed=7, property="auto", downsample=2):
    """Place isolated dots using sampled, tone-weighted Lloyd relaxation.

    Each iteration assigns tone samples to their nearest dot (Voronoi cells),
    then moves each dot to its cell's weighted centroid. Squared tone weights
    encourage dot density to follow the selected image property. The seed
    fixes the initial weighted sample; iterations=0 returns that arrangement.
    Blank tones return no dots. The tone grid is limited to 600 pixels along
    its longest side; downsample can reduce it further. For dense drawings,
    subdivide its nonzero cells to provide at least eight integration samples
    per requested dot. This supports up to 100,000 dots even on small images,
    without inventing image detail. Dot diameter is controlled by export stroke_mm.
    """
    values = (n_points, iterations, gamma, blur, threshold, seed, downsample)
    if (not np.isfinite(values).all() or not 1 <= n_points <= 100_000 or int(n_points) != n_points
            or iterations < 0 or int(iterations) != iterations or gamma <= 0 or blur < 0
            or not 0 <= threshold < 1 or seed < 0 or int(seed) != seed or downsample <= 0):
        raise ValueError("Use an integer dot count from 1 to 100,000, nonnegative integer iterations/seed, "
                         "positive gamma/downsample, nonnegative blur, and threshold in [0, 1).")
    if property == "auto":
        gray = np.asarray(photo.bw, float) / 255
        border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
        property = "brightness" if np.median(border) < 0.5 else "darkness"
    sample_step = max(downsample, max(photo.W, photo.H) / 600)
    field = _property_map(photo, property, blur, sample_step)
    strength = np.clip((field - threshold) / (1 - threshold), 0, 1) ** gamma
    # Normalize before squaring to avoid underflow in very faint images.
    maximum = float(strength.max())
    if maximum == 0:
        return Drawing([], photo.W, photo.H, name=f"{photo.name}_voronoi")
    strength /= maximum
    weights = strength ** 2
    ys, xs = np.nonzero(weights > 0)
    rng = np.random.default_rng(int(seed))
    subdivisions = max(1, int(np.ceil(np.sqrt(8 * n_points / len(xs)))))
    if subdivisions == 1:
        samples = np.column_stack([xs, ys]) * _pixel_scale(photo, field)
        weights = weights[ys, xs]
        probability = strength[ys, xs]
    else:
        # Refine only ink cells, so a sparse sketch does not need a huge full-page
        # raster. One sample per subcell stays unique at image boundaries.
        offsets = (np.arange(subdivisions) + .5) / subdivisions
        x0, x1 = np.maximum(0, xs - .5), np.minimum(field.shape[1] - 1, xs + .5)
        y0, y1 = np.maximum(0, ys - .5), np.minimum(field.shape[0] - 1, ys + .5)
        sx = x0[:, None] + (x1 - x0)[:, None] * offsets
        sy = y0[:, None] + (y1 - y0)[:, None] * offsets
        sample_x = np.broadcast_to(sx[:, None, :], (len(xs), subdivisions, subdivisions)).ravel().copy()
        sample_y = np.broadcast_to(sy[:, :, None], (len(xs), subdivisions, subdivisions)).ravel().copy()
        # Stratified jitter prevents dense dots from locking onto a regular
        # integration grid. Each sample remains inside its own subcell.
        sample_x += rng.uniform(-.45, .45, len(sample_x)) * np.repeat(x1 - x0, subdivisions ** 2) / subdivisions
        sample_y += rng.uniform(-.45, .45, len(sample_y)) * np.repeat(y1 - y0, subdivisions ** 2) / subdivisions
        probability = map_coordinates(strength, [sample_y, sample_x], order=1, mode="nearest")
        # Boundary cells cover half the width of interior cells. Include that
        # area when integrating weighted centroids, not just their sample count.
        area = np.repeat((x1 - x0) * (y1 - y0), subdivisions ** 2)
        weights = probability ** 2 * area
        probability *= area
        samples = np.column_stack([sample_x, sample_y]) * _pixel_scale(photo, field)
    probability /= probability.sum()
    count = min(int(n_points), len(samples))
    centers = samples[rng.choice(len(samples), size=count, replace=False, p=probability)].copy()
    for _ in range(int(iterations)):
        # A nearest-neighbour query gives raster Voronoi labels without a
        # sample-by-dot distance matrix or browser-incompatible thread pool.
        labels = cKDTree(centers).query(samples, workers=1)[1]
        mass = np.bincount(labels, weights=weights, minlength=count)
        occupied = mass > 0
        updated = centers.copy()
        for axis in (0, 1):
            weighted_sum = np.bincount(labels, weights=weights * samples[:, axis], minlength=count)
            updated[occupied, axis] = weighted_sum[occupied] / mass[occupied]
        movement = np.max(np.linalg.norm(updated - centers, axis=1))
        centers = updated
        if movement < 0.01:
            break
    # Keep pen travel orderly without connecting any of the dots.
    row_height = max(1.0, np.sqrt(photo.W * photo.H / count))
    rows = np.floor(centers[:, 1] / row_height).astype(int)
    order = np.lexsort((np.where(rows % 2, -centers[:, 0], centers[:, 0]), rows))
    return Drawing([center[None, :] for center in centers[order]], photo.W, photo.H,
                   name=f"{photo.name}_voronoi")


def mosaic(photo, spacing=16, gap=15, gamma=1.0, blur=1.0, threshold=0.03,
           min_size=0.5, property="darkness", downsample=2):
    """Closed square tiles whose side lengths follow the photo's tones.

    Spacing and minimum tile size are working-photo pixels. Gap is the percent
    of spacing left between full-size tiles; gamma < 1 enlarges midtone tiles.
    The centered square grid fits inside the photo, including small images.
    Tones are sampled at tile centers, with blur in downsampled pixels. Each
    tile carries its center as source coordinates so color layers keep the
    entire outline in one ink. Tiles are outlines, with no solid fill.
    """
    values = (spacing, gap, gamma, blur, threshold, min_size, downsample)
    if (not np.isfinite(values).all() or spacing <= 0 or not 0 <= gap < 100
            or gamma <= 0 or blur < 0 or not 0 <= threshold < 1
            or min_size < 0 or downsample <= 0):
        raise ValueError("Use positive spacing/gamma/downsample, gap in [0, 100), "
                         "threshold in [0, 1), and nonnegative blur/min_size.")
    counts = np.maximum(1, np.floor(np.array([photo.W, photo.H]) / spacing))
    if not np.isfinite(counts).all() or np.prod(counts) > 250_000:
        raise ValueError("This creates over 250,000 possible tiles. Increase Tile spacing.")
    nx, ny = map(int, counts)
    field = _property_map(photo, property, blur, downsample)
    pixel_scale = _pixel_scale(photo, field)
    xs = (np.arange(nx) - (nx - 1) / 2) * spacing + photo.W / 2
    ys = (np.arange(ny) - (ny - 1) / 2) * spacing + photo.H / 2
    max_size = min(spacing, photo.W, photo.H) * (1 - gap / 100)
    corners = np.array([[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5], [-.5, -.5]])
    paths, sources = [], []
    for row, y in enumerate(ys):
        # Alternate direction between rows to reduce pen-up travel.
        centers = np.column_stack([xs if row % 2 == 0 else xs[::-1], np.full(nx, y)])
        samples = map_coordinates(field, (centers / pixel_scale)[:, ::-1].T,
                                  order=1, mode="nearest")
        strengths = np.clip((samples - threshold) / (1 - threshold), 0, 1)
        sizes = max_size * strengths ** gamma
        for center, size in zip(centers, sizes):
            if size <= 0 or size < min_size:
                continue
            paths.append(center + size * corners)
            sources.append(np.repeat(center[None, :], len(corners), axis=0))
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_mosaic", source_paths=sources)


def circle_halftone(photo, spacing=12, radius_scale=0.45, gamma=1.0, blur=1.0,
                    min_radius=0.25, threshold=0.03, property="darkness",
                    grid="staggered", downsample=2, overlap=0):
    """Closed circle outlines whose radii follow a sampled image property.

    property: "darkness", "brightness", "edges", or "saturation".
    spacing/min_radius are photo pixels; radius_scale is the maximum radius as
    a fraction of spacing before overlap. overlap (0–200) enlarges radii by
    that percentage, allowing neighbouring circles to intersect without moving
    their centres. Radii at the image boundary are limited to keep circles whole.
    At overlap=0, radius_scale <= 0.5 keeps circles separate. gamma < 1
    enlarges midtone circles; gamma > 1 emphasizes only strong values. Values
    below threshold, zero radii, and circles smaller than min_radius are omitted.
    blur is in downsampled pixels. grid is "staggered" or "square".
    """
    values = (spacing, radius_scale, gamma, blur, min_radius, threshold, downsample, overlap)
    if (not np.isfinite(values).all() or spacing <= 0 or not 0 < radius_scale <= 0.5
            or gamma <= 0 or blur < 0 or min_radius < 0 or not 0 <= threshold < 1
            or downsample <= 0 or not 0 <= overlap <= 200):
        raise ValueError("Use positive spacing/gamma/downsample, radius_scale in (0, 0.5], "
                         "threshold in [0, 1), overlap in [0, 200], and nonnegative blur/min_radius.")
    if grid not in ("staggered", "square"):
        raise ValueError("grid must be staggered or square")

    field = _property_map(photo, property, blur, downsample)
    pixel_scale = _pixel_scale(photo, field)
    row_spacing = spacing * np.sqrt(3) / 2 if grid == "staggered" else spacing
    paths = []
    for row, y in enumerate(np.arange(spacing / 2, photo.H - spacing / 2 + 1e-9, row_spacing)):
        offset = spacing / 2 if grid == "staggered" and row % 2 else 0
        xs = np.arange(spacing / 2 + offset, photo.W - spacing / 2 + 1e-9, spacing)
        if row % 2:
            xs = xs[::-1]  # serpentine order reduces travel between circles
        centers = np.column_stack([xs, np.full(len(xs), y)])
        samples = map_coordinates(field, (centers / pixel_scale)[:, ::-1].T, order=1, mode="nearest")
        strengths = np.clip((samples - threshold) / (1 - threshold), 0, 1)
        radii = spacing * radius_scale * (1 + overlap / 100) * strengths ** gamma
        for center, radius in zip(centers, radii):
            radius = min(radius, center[0], center[1], photo.W - center[0], photo.H - center[1])
            if radius <= 0 or radius < min_radius:
                continue
            # Short chords keep large circles smooth. Multiples of four retain
            # the exact cardinal points, and the final point closes the path.
            segments = 4 * max(3, int(np.ceil(np.pi * radius / 3)))
            angles = np.linspace(0, 2 * np.pi, segments, endpoint=False)
            circle = center + radius * np.column_stack([np.cos(angles), np.sin(angles)])
            paths.append(np.vstack([circle, circle[0]]))
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_circles")


def circle_scribble(photo, spacing=10, radius=4.0, density=1.5, irregularity=0.7,
                    gamma=0.8, blur=1.0, threshold=0.05, seed=7,
                    property="darkness", downsample=2, radius_variation=None,
                    regular_rows=0):
    """Shade with continuous wandering strokes made of small circular loops.

    Stronger property values produce larger, more frequent loops. spacing is
    the average distance between strokes in photo pixels; radius is the
    strongest tone's nominal loop radius, and density is turns per spacing
    at full strength.
    irregularity (0–1) bends strokes in both axes across several neighbouring
    rows, varies their spacing, and changes turning speed.
    At zero the strokes follow evenly spaced horizontal rows.
    radius_variation (0–1) independently varies tone-based loop radii by up
    to that fraction: 0.5 gives 50–150% of the nominal radius. Zero keeps only
    tone-based changes; None retains the legacy value of 0.65 * irregularity.
    regular_rows (0–100) keeps that percentage of rows horizontal, with no
    random turning-speed variation, while still allowing radius variation.
    Intermediate percentages mix regular and wandering rows.
    A fixed seed reproduces the same scribble. Strokes break at weak areas
    rather than connecting across them. Loops under 0.15 px radius are omitted.
    """
    if radius_variation is None:
        radius_variation = 0.65 * irregularity
    values = (spacing, radius, density, irregularity, gamma, blur, threshold, downsample,
              radius_variation, regular_rows)
    if (not np.isfinite(values).all() or min(spacing, radius, density, gamma, downsample) <= 0
            or not 0 <= irregularity <= 1 or blur < 0 or not 0 <= threshold < 1
            or not 0 <= radius_variation <= 1 or not 0 <= regular_rows <= 100):
        raise ValueError("Use positive spacing/radius/density/gamma/downsample, irregularity in [0, 1], "
                         "radius_variation in [0, 1], regular_rows in [0, 100], "
                         "threshold in [0, 1), and nonnegative blur.")
    if not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    field = _property_map(photo, property, blur, downsample)
    pixel_scale = _pixel_scale(photo, field)
    rng = np.random.default_rng(seed)
    rows = np.arange(spacing / 2, photo.H - spacing / 2 + 1e-9, spacing)
    regular = np.zeros(len(rows), dtype=bool)
    # A separate stream keeps selection reproducible without changing the
    # existing all-wandering pattern. The percentage rounds to whole rows.
    row_order = np.random.default_rng([seed, 1]).permutation(len(rows))
    regular[row_order[:int(np.floor(len(rows) * regular_rows / 100 + 0.5))]] = True
    # At least 24 samples per turn, even at the fastest irregular turning rate.
    max_wander = irregularity if (~regular).any() else 0
    step = min(1.0, spacing / (24 * density * (1 + 0.75 * max_wander)))
    xs = np.linspace(0, photo.W - 1, max(2, int(np.ceil((photo.W - 1) / step)) + 1))
    guide_step = min(1.0, spacing / 8)
    guide_x = np.linspace(0, photo.W - 1, max(2, int(np.ceil((photo.W - 1) / guide_step)) + 1))

    def noise(positions, scale, channels):
        # Smooth, nonperiodic bends; random knot spacing avoids another visible grid.
        count = max(2, int(np.ceil(positions[-1] / (0.65 * scale))))
        gaps = rng.uniform(0.65, 1.35, count) * scale
        knots = np.r_[0, np.cumsum(gaps)]
        anchors = rng.uniform(-1, 1, (len(knots), channels))
        return CubicSpline(knots, anchors, bc_type="natural")(positions).T

    paths = []
    for row, y in enumerate(rows):
        wander = 0 if regular[row] else irregularity
        if wander:
            # Combine local sideways detours with broader vertical sweeps. Do
            # not clamp the centreline: an excursion outside the photo lifts
            # the pen instead of accumulating straight strokes along its edge.
            drift_x, drift_y = noise(guide_x, 2 * spacing, 2)
            broad_y, = noise(guide_x, 7 * spacing, 1)
            guide = np.column_stack([
                guide_x + 2.0 * spacing * wander * drift_x,
                y + spacing * wander * (3.5 * drift_y + 3.0 * broad_y + rng.uniform(-0.45, 0.45)),
            ])
            distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(guide, axis=0), axis=1))]
            travel = np.linspace(0, distance[-1], max(2, int(np.ceil(distance[-1] / step)) + 1))
            centers = np.column_stack([np.interp(travel, distance, coord) for coord in guide.T])
        else:
            travel = xs
            centers = np.column_stack([xs, np.full(len(xs), y)])
        # Generate the same noise regardless of its amplitude so changing
        # radius variation leaves the centreline and turning pattern intact.
        size_noise, speed_noise = np.clip(noise(travel, spacing, 2), -1, 1)
        # Sample tones at the wandering centres, and advance loops by actual
        # distance travelled so turns stay smooth on steep bends and backtracking.
        samples = map_coordinates(field, (centers / pixel_scale)[:, ::-1].T, order=1, mode="nearest")
        strength = np.clip((samples - threshold) / (1 - threshold), 0, 1) ** gamma
        radii = radius * strength * (1 + radius_variation * size_noise)
        cx, cy = centers.T
        radii = np.minimum.reduce([radii, cx, photo.W - cx, cy, photo.H - cy])
        rate = density / spacing * (0.25 + 0.75 * strength) * (1 + 0.75 * wander * speed_noise)
        phase = 2 * np.pi * (np.cumsum(rate) * (travel[1] - travel[0]) + rng.uniform() * wander)
        stroke = centers + radii[:, None] * np.column_stack([np.cos(phase), np.sin(phase)])
        active = np.flatnonzero(radii >= 0.15)
        runs = np.split(active, np.flatnonzero(np.diff(active) > 1) + 1)
        segments = [stroke[run] for run in runs if len(run) >= 3]
        paths.extend([p[::-1] for p in segments[::-1]] if row % 2 else segments)
    return Drawing(paths, photo.W, photo.H, f"{photo.name}_scribble")


# --------------------------------------------------------------------------------------
# AxiDraw
# --------------------------------------------------------------------------------------

class Plotter:
    """
    Talks to an AxiDraw through the official Python API (pyaxidraw), no Inkscape needed.

    model: "A4"/"V3" (1), "A3" (2), "XLX" (3), "MiniKit" (4), "A1" (5), "A2" (6), or the number.
    options: any AxiDraw option, e.g. speed_pendown=25, speed_penup=75, pen_pos_up=60,
             pen_pos_down=30, accel=75, reordering=0, const_speed=False.

    Install once:  python -m pip install https://cdn.evilmadscientist.com/dl/ad/public/AxiDraw_API.zip
    """

    def __init__(self, model="A4", port=None, save_dir=None, **options):
        self.model = MODELS.get(model, model)
        self.port = port
        self.options = options
        self.save_dir = Path(save_dir) if save_dir else None
        self.last_output = None  # SVG returned by the last plot; holds resume data after a pause

    def _axidraw(self, svg=None, mode="plot", **extra):
        from pyaxidraw import axidraw

        ad = axidraw.AxiDraw()
        ad.plot_setup(svg)
        ad.options.mode = mode
        ad.options.model = self.model
        if self.port:
            ad.options.port = self.port
        for k, v in {**self.options, **extra}.items():
            setattr(ad.options, k, v)
        return ad

    def _svg(self, drawing, paper, margin, orientation):
        if isinstance(drawing, Drawing):
            svg = drawing.to_svg(paper, margin, orientation)
            if self.save_dir:
                self.save_dir.mkdir(parents=True, exist_ok=True)
                (self.save_dir / f"{drawing.name}_{paper}.svg").write_text(svg, encoding="utf8")
            return svg
        return str(drawing)  # path to an existing SVG file

    def estimate(self, drawing, paper="A4", margin=15, orientation="auto"):
        """Simulate the plot (no movement). Returns (seconds, pen-down metres, total metres)."""
        ad = self._axidraw(self._svg(drawing, paper, margin, orientation), preview=True, report_time=False)
        ad.plot_run()
        print(f"estimated {time.strftime('%H:%M:%S', time.gmtime(ad.time_estimate))} "
              f"(pen-down {ad.distance_pendown:.1f} m, total {ad.distance_total:.1f} m, {ad.pen_lifts} pen lifts)")
        return ad.time_estimate, ad.distance_pendown, ad.distance_total

    def plot(self, drawing, paper="A4", margin=15, orientation="auto"):
        """
        Plot a Drawing (fitted to paper) or an SVG file path.
        Pause with the AxiDraw's button or Ctrl-C; then resume() or home().
        """
        ad = self._axidraw(self._svg(drawing, paper, margin, orientation))
        ad.keyboard_pause = True
        self.last_output = ad.plot_run(True)
        print(f"done in {time.strftime('%H:%M:%S', time.gmtime(ad.time_elapsed))} "
              f"(pen-down {ad.distance_pendown:.1f} m)")
        return self.last_output

    def resume(self):
        """Continue a plot that was paused."""
        if not self.last_output:
            raise RuntimeError("Nothing to resume: plot() something first.")
        ad = self._axidraw(self.last_output, mode="res_plot")
        ad.keyboard_pause = True
        self.last_output = ad.plot_run(True)

    def home(self):
        """Return the carriage to home (after a pause, keeps resume data)."""
        if self.last_output:
            ad = self._axidraw(self.last_output, mode="res_home")
            self.last_output = ad.plot_run(True)
        else:
            self.manual("walk_home")

    def manual(self, cmd):
        """AxiDraw manual command, e.g. "raise_pen", "lower_pen", "walk_home", "disable_xy", "fw_version"."""
        self._axidraw(mode="manual", manual_cmd=cmd).plot_run()

    def pen_up(self):
        self.manual("raise_pen")

    def pen_down(self):
        self.manual("lower_pen")

    def toggle(self):
        """Toggle pen up/down (handy for checking pen height)."""
        self._axidraw(mode="toggle").plot_run()

    def cycle(self):
        """Lower then raise the pen once (for setting pen height)."""
        self._axidraw(mode="cycle").plot_run()

    def motors_off(self):
        """Raise pen and release the motors so the carriage can be moved by hand."""
        self._axidraw(mode="align").plot_run()

    def sysinfo(self):
        self._axidraw(mode="sysinfo").plot_run()
