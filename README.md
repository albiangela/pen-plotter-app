# Photo / Ink

Turn a photo into pen-and-ink artwork, with a browser studio, an interactive notebook, and a local AxiDraw A4/A3 workflow.

[Open the studio](https://albiangela.github.io/pen-plotter-app/) · [Drawing guide](GUIDE.md) · [AxiDraw workflow](docs/PLOTTER_WORKFLOW.md) · [GitHub Pages setup](docs/GITHUB_PAGES.md)

The studio has a dark workspace, a large paper preview, and **Photo → Draw → Plot & export** stages, informed by [PlotterForge](https://github.com/AdrienLF/plotterforge). The Plot stage reviews the page, color passes, and drawing/travel distances before export. See [Acknowledgments](ACKNOWLEDGMENTS.md).

- Nine drawing methods: topographic contours, channel outlines, ridgelines, angled 3D landscapes and city skylines, crosshatching, single point art (stippling), Voronoi stippling, circle halftones, and circle scribbles.
- Single ink, separate subject/background colors, or two to four tone layers, with individual colors and visibility.
- SVG and PNG downloads, plus a ZIP containing the drawing, settings, and registered SVGs for separate color passes.
- Repeatable seeds, presets, paper sizes, margins, and pen widths.
- Direct plotting from the local studio: official-driver estimation, live plotting timer, pen controls, saved jobs, pause/resume, and a prompt before every color pass.
- **Write text**: simple single-stroke and cursive lettering, adjustable capital height, word wrapping, spacing, alignment and page position. Preview and download pen-path SVGs or send text directly from the local studio.
- **Select lines**: click individual paths, brush across a group, or drag a box to redraw them in another ink. Add or remove groups, undo a selection, zoom and pan through dense drawings, or select a numbered range. Load the current preview, the saved local job, or an exported Photo / Ink SVG. Selected paths keep their geometry, with optional millimetre offsets for a second layer.
- Paper placement guides with independently adjustable label height and optional calibration rulers.

The website processes images in your browser. Photo drawing downloads its Python runtime on the first visit; a connection to the runtime CDN is needed to initialize it. Text writing and paper guides work without that runtime or a photo. The notebook runs locally on your computer. No images or example artwork are bundled in this repository.

## Install the local studio on Windows

On 64-bit Intel/AMD Windows 10 or 11, extract the Windows ZIP (or keep this repository in a permanent folder) and double-click **Install Photo Ink.bat**. Setup installs Python 3.12 if needed, installs the dependencies in `.venv-windows`, creates desktop/Start menu shortcuts, and opens the studio. After setup, double-click **Photo Ink** or **Open Photo Ink.bat**. Keep the console window open while using the app. Internet access is required for installation and the photo runtime. See [Windows installation and troubleshooting](WINDOWS.md).

## Run the notebook

Use Python 3.10 or later. From the repository directory:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt jupyterlab
jupyter lab photo-plotters.ipynb
```

On Windows, activate with `.venv\Scripts\activate` instead. You can also open the notebook in VS Code and select the environment where you installed the requirements.

Run the first two code cells to open the workbench. Choose your own photo using the path field or upload button, then choose a method and adjust its controls. Exports go into timestamped folders under `output/`.

## Use the Python engine

```python
import photoplot as pp

photo = pp.Photo("/path/to/your/photo.jpg")
drawing = pp.point_art(photo, spacing=3, property="auto", seed=7)
drawing = pp.color_layers(drawing, photo, mode="subject")
drawing.save_svg("drawing.svg", stroke_mm=0.45)
```

For relaxed Voronoi dots, use `pp.voronoi_stipple(photo, n_points=2500, iterations=15, seed=7)`. See the [guide](GUIDE.md) for controls, 3D views, and color separation. Subject separation uses image tones; it is not semantic object detection. The 3D views derive artistic heights from image values.

## Use your AxiDraw A4/A3

Install the optional official driver in Python 3.10–3.12, then open the local studio:

```sh
python -m pip install -r requirements-axidraw.txt
python studio_server.py --open
```

In **Plot & export**, choose your model and USB device. Use **Estimate**, then **Send to AxiDraw** and **Pen loaded — start pass**. The built-in 20 mm machine test works without a photo. Paper guides can also be sent directly. Estimation does not move hardware; Start, Resume, Return home, and pen controls do. The command-line helper remains available for exported SVGs. Read the [AxiDraw guide](docs/PLOTTER_WORKFLOW.md) for pen calibration, selecting a USB port, multi-color passes, and saved resume state. Job artwork stays under `~/.photo-ink/`.

The **Plot timer** appears over the preview and in the current job. It records total elapsed plotting time and the current pen's time, excluding pauses, pen changes, and a separate Return home operation. Refreshing the page or restarting after a normal pause preserves it. Run **Estimate before Send** with the same drawing and machine settings to also see approximate time remaining. If an estimate is exceeded, elapsed time keeps counting; wait for the driver's completion or pen-change prompt. A crash can lose time since the last checkpoint, so recovered time is marked as a lower bound. Jobs started before this update have no retrospective timer. Restart the helper after an existing job finishes to load an update.

For a second layer, open **Select lines → Load saved local job**, click the paths to highlight, choose the new ink, and click **Use in local plotter**. Then use **Estimate → Send → Start pass** after loading that pen. Only selected paths are included. Keep the sheet fixed and the same machine home position: page size and path shape stay unchanged, and selected coordinates shift only by the X/Y offset you specify. A selection from a saved job also retains its original model, USB device, and distance calibration. You can prepare a selection while a job runs, but sending waits until it finishes. Selection and imported SVGs stay in this browser until downloaded or sent; reopening the selector preserves the draft, while refreshing clears it. Load the saved job again after a refresh. Each selectable line is one complete SVG path or mark; this does not cut a line midway. SVGs with linked content, styles, or clipping must first be converted to simple paths.

To grab several lines, choose **Brush select** or **Box select** in the **Selection tool** menu above the preview. Brush across the lines, or drag a rectangle across them: every touched whole path is included, even if its endpoints lie outside the box. **Drag action → Remove from selection** subtracts lines; **Undo selection** reverses one complete drag (up to 20 changes). Brush radius is measured in screen pixels, so zooming in lets you target smaller groups. **Pan preview** moves a zoomed view without editing the selection. Escape cancels an active drag. Mouse, pen, and touch use the same tools.

Saved jobs open with **All pen passes · full drawing**, including both subject and background inks. Use **Show pen passes** to focus on one ink if needed. **Fit** displays the entire page in the available preview area, including portrait pages; zooming only changes the editor view. Selections across inks become one new pen pass while preserving the source geometry and applying any selected offset.

Under **Offset selected lines**, enter signed **X / Y offsets in mm** (up to ±50 mm). Positive X moves right, positive Y moves down in the page view; negative values move left or up. The shifted pass appears in the chosen ink color against dashed gray original positions. Selection tools still act on the original paths. **Reset offset** restores their original positions. Offsets that put selected paths outside the page are flagged and cannot be downloaded or sent. Use **Use in local plotter → Estimate → Send → Start pass** to plot the previewed shift with the saved calibration. Changing the offset requires using the selection again; an already queued job keeps its frozen copy. Loading another drawing resets the offset to zero.

## Run or host the website

```sh
python -m http.server 8765 --directory web/dist
```

Open <http://localhost:8765>. No application server or build step is required. The included **Publish GitHub Pages** workflow validates the program and deploys `web/dist/` on pushes to `main`, once Pages is enabled for GitHub Actions. See [Pages setup](docs/GITHUB_PAGES.md) and [web/README.md](web/README.md). Physical plotter control runs locally and is separate from the public website.

## Check changes

```sh
python -m unittest -v test_photo_explorer test_axidraw_job test_studio_server
python -m unittest discover -s web -p 'test_*.py' -v
node --check web/dist/app.js
node --check web/dist/engine.js
node --check web/dist/local-plotter.js
node --test web/test_*.mjs
```

Tests generate temporary patterns in memory instead of using bundled images. They cover drawing geometry, 3D occlusion, color layers, notebook controls, all nine web styles, SVG/PNG/ZIP exports, and AxiDraw job state using a fake driver. They do not operate hardware. GitHub Actions runs these checks on pushes and pull requests.

`photoplot.py` is the drawing engine and `photo_explorer.py` provides notebook controls. The web edition includes a copy of the engine, a small Python adapter, and generated method definitions. Keep those copies synchronized when changing drawing behavior or controls.

The 3D terrain controls include **Show rectangular frame**; uncheck it for a drawing without the base frame. **Plot & export** lists the numbered pen changes, with individual SVG downloads and `PEN_ORDER.txt` in the archive. **Paper guides** generates nested, labelled paper outlines for a fixed backing sheet without needing a photo. See [the AxiDraw workflow](docs/PLOTTER_WORKFLOW.md) for placement and pen changes.

Saved drawing chooser: **Select lines → Browse saved drawings** lets you choose **Full saved project** or **Latest plot job**. Review the title, page dimensions, layer names, colors, and line counts, then click **Load chosen drawing**. Loading resets the selection draft and offsets without sending a job or moving the plotter.
