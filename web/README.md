# Browser studio

This static website runs the Photo / Ink drawing engine inside a browser worker. It starts with an empty canvas and asks visitors to choose their own photo; no images are bundled. The public edition has no application server, accounts, or image uploads. The optional local studio adds USB control through a loopback Python server.

For installation and USB plotting, follow the [easy setup instructions](../README.md#start-here). Use the extracted app folder: **`pen-plotter-app-main`** from the GitHub ZIP, or **`pen-plotter-app`** from the Windows package or Git.

To preview just the website after setup, open a terminal in the app folder (the folder containing `studio_server.py`, not the `web` subfolder), activate the Python environment created during setup, and run:

```sh
python -m http.server 8765 --directory web/dist
```

Visit <http://localhost:8765>. Opening `index.html` directly from disk will not work because the worker loads local resources over HTTP.

The worker loads [Pyodide 0.27.7](https://pyodide.org/en/0.27.7/usage/webworker.html), NumPy, SciPy, Pillow, and Matplotlib from its pinned official distribution on jsDelivr. The first visit downloads the runtime; later visits can use the browser's HTTP cache. A connection to that CDN is required to initialize the tools.

- `dist/photoplot.py` copies the root drawing engine.
- `dist/browser_bridge.py` adapts image buffers, settings, previews, and downloads. Its `drawing_png` function copies the notebook renderer.
- `dist/methods.json` contains the slider definitions and presets from `photo_explorer.py`.
- `dist/app.js`, `dist/engine.js`, and `dist/style.css` provide the interface, worker, and styles.

Keep the engine, PNG renderer, method definitions, and presets synchronized with the notebook when changing them. The static edition does not access the plotter. For local USB controls after setup, double-click **Open Photo Ink.bat** on Windows, or run `python studio_server.py --open` from the app folder with `.venv` activated on macOS/Linux. The server serves this same interface and enables `local-plotter.js`.

**Draw → Mosaic** makes square tile outlines sized by photo tones, with spacing, gap, gamma, blur, cutoff, and minimum size controls. **Size from** offers darkness, brightness, edges, and saturation. Each tile uses one ink when applying color layers. The preview, exports, and plotter all follow the same outlines. The optional `node web/browser_mosaic_smoke.cjs` check exercises presets, tone controls, color layers, ZIP export, and mobile layout using the same Playwright setup as the other browser checks below.

**Trace bitmap** runs unmodified **Potrace 1.16** as bundled WebAssembly. Inkscape-style brightness cutoff defaults to 0.45, with speckles 2, corners 1, and optimization tolerance 0.2. The worker uses the original RGBA image and Inkscape’s brightness/alpha calculation, with no resizing or image adjustments. Filled SVG paths retain holes and cubic curves; the Pen paths output uses those same curves as strokes. PNG exports render the curves, and path samples are used only for travel estimates. `dist/vendor/potrace/` includes the license, complete corresponding source, adapter, and reproducible build script. `dist/potrace.js` releases input and trace allocations after every call. No tracing server or image upload is involved. The browser smoke check compares unoptimized control points against the installed Inkscape library (error below 1e-8 pixels). With optimization enabled, floating-point differences can select different curve merges across platforms; the comparison fixture stays within 0.2 source pixels.

**Centerline trace** retains the previous sampled centerline/outline tracer and its Keep original black lines option. Photo adjustments and resolution settings are restored when leaving either tracing mode. Native notebook bitmap tracing requires libpotrace; macOS can use Inkscape’s bundled library, or set `PHOTO_INK_POTRACE_LIBRARY`.

For the optional tracing browser check, install the JavaScript Playwright package (`npm install --no-save playwright` from `web/`, then `npx playwright install chromium`), start the static server, and run `node web/browser_trace_smoke.cjs` from the repository root. It checks a transparent pen drawing, single centerlines, closed loops, closed ink outlines, original-resolution uploads above 1800 px, isolated dots, separate nearby lines, restoration of other styles' settings, ZIP downloads, and mobile layout. `PHOTO_INK_TEST_URL` and `PHOTO_INK_CHROME` work as in the other browser checks. Artifacts stay in a temporary directory.

`node web/browser_density_smoke.cjs` uses the same setup to check density above 1, the 15,000/40,000 Voronoi presets on a small image, fixed dot size, ZIP export and mobile controls. Stippling supports density up to 8 and spacing down to 1 px. Voronoi supports up to 100,000 dots; dense requests subdivide ink cells for integration instead of being capped at the original pixel count.

To deploy, enable GitHub Pages with **GitHub Actions** as its source. The repository's Pages workflow tests and publishes `dist/`; it works under a project URL such as `/photo-ink/` because resources use relative paths. No hosting credentials belong in the repository. The earlier ChatGPT Site is a separate deployment.

The Photo, Draw, and Plot & export stages share the same drawing state. Plot distances describe the visible geometry, not a hardware time estimate. `plotter-guide.html` is the published version of `docs/PLOTTER_WORKFLOW.md`; update both when the local AxiDraw workflow changes.

Run the web adapter checks from the repository root with `python -m unittest discover -s web -p 'test_*.py' -v`. JavaScript syntax checks are `node --check web/dist/app.js` and `node --check web/dist/engine.js`.

For the optional browser smoke check, install `requirements-browser-tests.txt`, run `python -m playwright install chromium`, and start the local HTTP server above. Run `python web/browser_smoke.py` in another terminal. It checks the empty state, a generated-image upload, Voronoi, color layers, ZIP download, desktop/mobile layout, and the AxiDraw guide. Its screenshots and downloads go to a temporary directory, outside the repository. Use `PHOTO_INK_TEST_URL` for another base URL (include the trailing slash) or `PHOTO_INK_CHROME` for an existing Chrome executable.

`dist/paper-guides.js` generates millimetre placement templates without loading Python or a photo. Run `node --test web/test_paper_guides.mjs` to check physical bounds and scale. The browser smoke check also exercises these guides, the terrain base toggle, and individual pen SVG downloads. The geometry and widget tests verify that frame removal and separated ink passes preserve registration.

`dist/text-writer.js` lays out simple and cursive stroke lettering entirely in JavaScript. `dist/stroke-fonts.js` contains licensed Hershey glyph geometry, with credits and terms in `dist/font-notices.html`. To regenerate the data, run `python web/build_stroke_fonts.py /path/to/svg_fonts` against the Hershey SVG font directory distributed with Inkscape or the upstream SVG Fonts collection. Source font SVG files are not included in this repository. Run `node --test web/test_*.mjs` for text layout, unsupported-character, overflow, and adjustable guide-label checks.

`python web/browser_text_smoke.py` checks both fonts, whole-page and detail previews, label height, text SVG download, and the complete simulated plotting flow, including saved distance calibration. It also checks native driver preview when installed, with serial access prohibited, and verifies that text writing still works when the photo runtime CDN is unavailable. Screenshots remain in a temporary directory.

Run `python web/browser_local_smoke.py` to check the full interface against a temporary local server with a fake USB driver. It covers test plotting, estimation, multiple inks, pause/home/resume, page reloads, and sending placement guides. It never uses a real plotter. `test_studio_server.py` additionally checks local access boundaries, fixed device selection, and stale requests.

With the JavaScript Playwright package installed, `node web/browser_origin_smoke.cjs` starts its own temporary server with a fake driver. It checks explanations for an outdated helper, disconnected USB, ambiguous devices and lost connections, plus recovery after a helper restart. It also checks setting zero without motion, absolute offsets, nudges, return to zero, browser reloads, distance calibration, frozen job origins, page bounds and mobile layout. Set `PHOTO_INK_PYTHON` to the Python executable with the app dependencies and `PHOTO_INK_CHROME` to an existing Chrome executable if needed. No USB device is opened.
