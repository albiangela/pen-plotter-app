# Photo / Ink

Turn a photo into pen-and-ink artwork, with a browser studio, an interactive notebook, and a local AxiDraw A4/A3 workflow.

Load a PNG, JPG, or WebP scan and choose **Draw → Trace bitmap**. This uses **Potrace 1.16**, the tracing engine behind Inkscape’s **Brightness cutoff**, with the original image resolution and Bézier curves. The default cutoff is **0.45**, Speckles **2**, Smooth corners **1.00**, and Optimize tolerance **0.20**. Raise the cutoff to include lighter pixels; set Speckles to 0 to keep tiny marks. **Filled ink** preserves silhouettes and holes; **Pen paths** previews their boundaries at your pen width. The plotter follows those boundaries; solid fills are not automatically hatched. **Centerline trace** remains available for following each stroke once. Reload the page and original image after updating.

[Open the studio](https://albiangela.github.io/pen-plotter-app/) · [Windows setup](WINDOWS.md) · [Drawing guide](GUIDE.md) · [AxiDraw workflow](docs/PLOTTER_WORKFLOW.md)

## Start here

**Just want to make a drawing?** [Open Photo / Ink in your browser](https://albiangela.github.io/pen-plotter-app/). There is nothing to install. To control an AxiDraw by USB, install the local studio below.

### Get the app folder

Keep the folder name that comes with your download:

- **GitHub download:** open [the repository](https://github.com/albiangela/pen-plotter-app), click **Code → Download ZIP**, and extract `pen-plotter-app-main.zip`. The app folder is **`pen-plotter-app-main`**.
- **Windows package:** extract `pen-plotter-app-windows.zip`. The app folder is **`pen-plotter-app`**.

Put the extracted app folder in **Documents** before installing. Open it: you should see `Install Photo Ink.bat`, `studio_server.py`, and `requirements.txt` directly inside. Do not run setup from inside the ZIP. There is no need to rename it. Existing installations can keep their current folder name.

If you prefer Git, run this from the directory where you want to keep the app:

```sh
git clone https://github.com/albiangela/pen-plotter-app.git
```

Git creates a folder named `pen-plotter-app`.

### Windows: install and open

For **64-bit Intel/AMD Windows 10 or 11**:

1. Open the extracted app folder.
2. Double-click **Install Photo Ink.bat** and wait for setup to finish. It installs Python and the required packages, then opens the studio.
3. Next time, double-click the **Photo Ink** desktop shortcut or **Open Photo Ink.bat** in the app folder.

Keep the console window open while using the studio. Press **Ctrl+C** there to stop it. Internet access is needed for setup and for loading the photo tools. See [Windows help](WINDOWS.md) if anything goes wrong.

### macOS or Linux: install and open

1. Have **Python 3.12** installed, then put the extracted app folder in **Documents** as described above.
2. Open **Terminal** and run these commands, one line at a time:

```sh
cd ~/Documents/pen-plotter-app-main
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-axidraw.txt
python studio_server.py --open
```

The commands use the GitHub ZIP folder. If you cloned with Git or used the Windows package, use `~/Documents/pen-plotter-app` instead. If you saved it elsewhere, use its actual path. If `python3.12` is not found, install Python 3.12 before continuing. Setup needs internet access and includes the AxiDraw driver.

The studio opens at <http://127.0.0.1:8766/>. Keep Terminal open; press **Ctrl+C** there to stop it. To open the studio another day, run:

```sh
cd ~/Documents/pen-plotter-app-main
source .venv/bin/activate
python studio_server.py --open
```

Keep the app folder in the same location after setup. If you move or rename an installed macOS/Linux copy, stop the studio, delete only `.venv` inside the app folder, and repeat the setup commands at the new location.

## What you can make

The studio has a dark workspace, a large paper preview, and **Photo → Draw → Plot & export** stages, informed by [PlotterForge](https://github.com/AdrienLF/plotterforge). The Plot stage reviews the page, color passes, and drawing/travel distances before export. See [Acknowledgments](ACKNOWLEDGMENTS.md).

- Drawing methods: bitmap and centerline tracing, topographic contours, channel outlines, ridgelines, angled 3D landscapes and city skylines, crosshatching, single point art (stippling), Voronoi stippling, mosaics, circle halftones, and circle scribbles.
- Single ink, separate subject/background colors, or two to four tone layers, with individual colors and visibility.
- SVG and PNG downloads, plus a ZIP containing the drawing, settings, and registered SVGs for separate color passes.
- Repeatable seeds, presets, paper sizes, margins, and pen widths.
- Direct plotting from the local studio: official-driver estimation, live plotting timer, pen controls, saved jobs, pause/resume, and a prompt before every color pass.
- **Write text**: simple single-stroke and cursive lettering, adjustable capital height, word wrapping, spacing, alignment and page position. Preview and download pen-path SVGs or send text directly from the local studio.
- **Select lines**: click individual paths, brush across a group, or drag a box to redraw them in another ink. Add or remove groups, undo a selection, zoom and pan through dense drawings, or select a numbered range. Load the current preview, the saved local job, or an exported Photo / Ink SVG. Selected paths keep their geometry, with optional millimetre offsets for a second layer.
- Paper placement guides with independently adjustable label height and optional calibration rulers.

The website processes images in your browser. Photo drawing downloads its Python runtime on the first visit; a connection to the runtime CDN is needed to initialize it. Text writing and paper guides work without that runtime or a photo. The notebook runs locally on your computer. No images or example artwork are bundled in this repository.

## Run the notebook (optional)

Complete the local studio setup above first. Then open a terminal in the app folder and activate its Python environment:

- **Windows:** open the app folder in File Explorer, type `cmd` in the address bar, and press Enter. Run `.venv-windows\Scripts\activate.bat`.
- **macOS/Linux:** open Terminal, run `cd ~/Documents/pen-plotter-app-main`, then `source .venv/bin/activate`. Adjust the path if you kept the folder elsewhere.

In that same terminal, run:

```sh
python -m pip install jupyterlab
jupyter lab photo-plotters.ipynb
```

You can also open `photo-plotters.ipynb` from the app folder in VS Code and select the environment created during setup.

Run the first two code cells to open the workbench. Choose your own photo using the path field or upload button, then choose a method and adjust its controls. Exports go into timestamped folders under `output/`.

## Use the Python engine

```python
import photoplot as pp

photo = pp.Photo("/path/to/your/photo.jpg")
drawing = pp.point_art(photo, spacing=2, density=2, property="auto", seed=7)
drawing = pp.color_layers(drawing, photo, mode="subject")
drawing.save_svg("drawing.svg", stroke_mm=0.45)
```

For stronger stippling, choose **Detailed**, then increase **Dot density** (up to 8) or reduce spacing. Voronoi uses **15,000 dots** in Balanced and **40,000** in Detailed, with a maximum of **100,000**, including for small images. Dot size remains independent.

For relaxed Voronoi dots, use `pp.voronoi_stipple(photo, n_points=15000, iterations=15, seed=7)`. See the [guide](GUIDE.md) for controls, 3D views, and color separation. Subject separation uses image tones; it is not semantic object detection. The 3D views derive artistic heights from image values.

For **Mosaic**, choose **Draw → Mosaic**. Square tile outlines grow with the photo's tones. **Tile spacing** controls detail, **Tile gap** leaves white space between full-size tiles, and **Size from** selects darkness, brightness, edges, or saturation. Try **Detailed** for finer tiles. Each tile stays in one color layer; SVG, PNG, and separate pen passes use the same outlines. Python: `pp.mosaic(photo, spacing=16, gap=15)`.

## Use your AxiDraw A4/A3

**Plot & export → Drawing starting point** lets you move the raised pen before a new drawing. With the carriage physically at its machine home corner, click **Carriage is at home — set zero**. Enter X/Y offsets in millimetres and click **Move pen to offset**, or use the nudge arrows. **Return to zero** moves back with the pen raised. X follows the machine’s long axis; Y follows its short axis, including for portrait artwork. The applied offset becomes the next drawing’s origin, with its normal page margins. Each pen pass returns there. The complete page must fit within the remaining travel. Restart the local helper after an existing job finishes to load these controls.

Offsets stay fixed for a queued job and are retained when selecting a saved job for another ink pass. Browser reloads retain the position. After an idle helper restart, an interrupted positioning move, a disconnect, or manually moving the carriage or cycling power, restore machine home and set zero again. Return to zero before changing distance calibration. The machine test uses a 60 × 60 mm page so you can test offsets without a photo.

The local studio setup above includes the official driver. On Windows, double-click **Open Photo Ink.bat** in the app folder. On macOS/Linux, use the three reopening commands above.

In **Plot & export**, choose your model and USB device. Use **Estimate**, then **Send to AxiDraw** and **Pen loaded — start pass**. The built-in 20 mm machine test works without a photo. Paper guides can also be sent directly. Estimation does not move hardware; Start, Resume, Return home, and pen controls do. The command-line helper remains available for exported SVGs. Read the [AxiDraw guide](docs/PLOTTER_WORKFLOW.md) for pen calibration, selecting a USB port, multi-color passes, and saved resume state. Job artwork stays under `~/.photo-ink/`.

The **Plot timer** appears over the preview and in the current job. It records total elapsed plotting time and the current pen's time, excluding pauses, pen changes, and a separate Return home operation. Refreshing the page or restarting after a normal pause preserves it. Run **Estimate before Send** with the same drawing and machine settings to also see approximate time remaining. If an estimate is exceeded, elapsed time keeps counting; wait for the driver's completion or pen-change prompt. A crash can lose time since the last checkpoint, so recovered time is marked as a lower bound. Jobs started before this update have no retrospective timer. Restart the helper after an existing job finishes to load an update.

To plot an SVG made elsewhere (Inkscape, Illustrator, Affinity, Figma, vpype, or your own code), click **Open SVG** in the local studio's top bar. Each layer becomes a pen pass, in file order: Inkscape layers by their names, otherwise top-level groups (Illustrator layers), otherwise one pass per stroke color. **Plot & export** lists the layers with a preview. Untick any you do not want, set the pen color shown at each pen change, then **Estimate → Send → Start pass**. One job plots up to four pens; send further layers as a second job with the paper kept in place. Page size comes from the file in mm, cm, in, or pt. Pixel sizes are read at 96 per inch, or 72 per inch when that gives a standard paper size (Illustrator). CSS styles and `<use>` copies are resolved. Hidden layers, text, embedded images, and clipping are left out, and the panel lists anything skipped: convert text to paths before exporting. **Select lines → Open an SVG** uses the same import, so each layer also appears there as its own pass.

For a second layer, open **Select lines → Load saved local job**, click the paths to highlight, choose the new ink, and click **Use in local plotter**. Then use **Estimate → Send → Start pass** after loading that pen. Only selected paths are included. Keep the sheet fixed and the same machine home position: page size and path shape stay unchanged, and selected coordinates shift only by the X/Y offset you specify. A selection from a saved job also retains its original model, USB device, and distance calibration. You can prepare a selection while a job runs, but sending waits until it finishes. Selection and imported SVGs stay in this browser until downloaded or sent; reopening the selector preserves the draft, while refreshing clears it. Load the saved job again after a refresh. Each selectable line is one complete SVG path or mark; this does not cut a line midway. SVGs with linked content, styles, or clipping must first be converted to simple paths.

To grab several lines, choose **Brush select** or **Box select** in the **Selection tool** menu above the preview. Brush across the lines, or drag a rectangle across them: every touched whole path is included, even if its endpoints lie outside the box. **Drag action → Remove from selection** subtracts lines; **Undo selection** reverses one complete drag (up to 20 changes). Brush radius is measured in screen pixels, so zooming in lets you target smaller groups. **Pan preview** moves a zoomed view without editing the selection. Escape cancels an active drag. Mouse, pen, and touch use the same tools.

Saved jobs open with **All pen passes · full drawing**, including both subject and background inks. Use **Show pen passes** to focus on one ink if needed. **Fit** displays the entire page in the available preview area, including portrait pages; zooming only changes the editor view. Selections across inks become one new pen pass while preserving the source geometry and applying any selected offset.

Under **Offset selected lines**, enter signed **X / Y offsets in mm** (up to ±50 mm). Positive X moves right, positive Y moves down in the page view; negative values move left or up. The shifted pass appears in the chosen ink color against dashed gray original positions. Selection tools still act on the original paths. **Reset offset** restores their original positions. Offsets that put selected paths outside the page are flagged and cannot be downloaded or sent. Use **Use in local plotter → Estimate → Send → Start pass** to plot the previewed shift with the saved calibration. Changing the offset requires using the selection again; an already queued job keeps its frozen copy. Loading another drawing resets the offset to zero.

## Run or host the website

After setup, open a terminal in the app folder, activate the same Python environment as above, and run:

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

Tests generate temporary patterns in memory instead of using bundled images. They cover drawing geometry, ink centerline tracing, 3D occlusion, color layers, notebook controls, all web styles, SVG/PNG/ZIP exports, and AxiDraw job state using a fake driver. They do not operate hardware. GitHub Actions runs these checks on pushes and pull requests.

`photoplot.py` is the drawing engine and `photo_explorer.py` provides notebook controls. The web edition includes a copy of the engine, a small Python adapter, and generated method definitions. Keep those copies synchronized when changing drawing behavior or controls.

The 3D terrain controls include **Show rectangular frame**; uncheck it for a drawing without the base frame. **Plot & export** lists the numbered pen changes, with individual SVG downloads and `PEN_ORDER.txt` in the archive. **Paper guides** generates nested, labelled paper outlines for a fixed backing sheet without needing a photo. See [the AxiDraw workflow](docs/PLOTTER_WORKFLOW.md) for placement and pen changes.

Saved drawing chooser: **Select lines → Browse saved drawings** lets you choose **Full saved project** or **Latest plot job**. Review the title, page dimensions, layer names, colors, and line counts, then click **Load chosen drawing**. Loading resets the selection draft and offsets without sending a job or moving the plotter.
