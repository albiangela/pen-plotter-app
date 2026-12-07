# Photo → pen & ink

The public browser version is live at **[Photo / Ink](https://photo-ink-studio.albi-angela.chatgpt.site)**. Share that link with anyone. It includes all nine methods, color layers, SVG/PNG downloads, and a ZIP with separate color SVGs and settings. Photos are processed in each visitor's browser. The first visit downloads the drawing tools; no notebook installation is needed. Website source is in `web/`.

**First time here?** Follow the [easy setup instructions](README.md#start-here) or [Windows steps](WINDOWS.md). The GitHub ZIP extracts to **`pen-plotter-app-main`**; the Windows package extracts to **`pen-plotter-app`**. Keep the supplied folder name. For the notebook, follow [Run the notebook](README.md#run-the-notebook-optional), then open `photo-plotters.ipynb` inside that folder, select the environment created during setup, and run the first two code cells.

If widgets are missing, run this in the notebook opened from the app folder, then restart its kernel:

```python
%pip install -r requirements.txt
```

Load an image using its path or the upload button. Choose topographic contours, channel / subject outlines, ridgelines, **3D landscape / skyline**, crosshatching, **Single point art · stippling**, **Voronoi stippling**, circle halftone, or circle scribble. The notebook starts in the 3D method with subject/background colors. Sliders update on release. Turn off **Auto update** to change several settings before clicking **Update preview**. Each method remembers its own slider values; presets reset only that method's sliders.

**Single point art · stippling** builds the image from separate, filled round dots. All dots have the same size, with stronger image values producing more dots. Choose it from **Method**, then try the **Detailed** preset for finer detail.

- **Dots from** selects automatic light/dark subject tones, darkness, brightness, edges, or saturation. Automatic uses brightness when the photo border is dark, and darkness when it is light.
- **Dot spacing px** controls the candidate spacing; smaller values add more dots. **Dot density** sets the fraction of candidates used at full strength. Gamma below 1 adds dots in midtones; blur and cutoff simplify faint detail.
- **Scatter** moves candidates within their cells; 0 makes a regular grid and 1 gives the most irregular arrangement. **Variation seed** produces another repeatable pattern.
- **Dot size mm** controls the printed diameter independently of density. It updates the preview and exports without moving the dots. Preview zoom enlarges the view; exported size remains in millimetres.

Single ink, subject/background colors, and tone layers all work with stippling. Each dot belongs to one color layer. SVG exports store dots as filled circles, with no connecting lines; separate layer SVGs preserve the same positions and diameters. In Python, `pp.point_art(photo, spacing=3, property="auto", seed=7)` returns a drawing with one vertex per dot. Set `stroke_mm=0.45` when saving its SVG to obtain 0.45 mm dots.

**Voronoi stippling** uses weighted Lloyd relaxation: image samples are assigned to their nearest dot, then each dot moves to the weighted center of its region. This makes spacing more even while following photo tones. Choose **Dot count**, then increase **Relaxation steps** to refine the arrangement; zero steps shows the initial seeded placement. Try **Minimal** for 1,000 dots / 8 steps, **Balanced** for 2,500 / 15, or **Detailed** for 6,000 / 25. **Dots from**, gamma, blur, cutoff, seed, dot size, and color layers work as in single point art. Recoloring reuses the relaxed geometry.

The implementation samples a grid of at most 600 pixels along the longest side and uses squared tone weights. Downsample can reduce this further. Small or sparse images may contain fewer usable samples than the requested dot count. More dots and steps take longer. SVG exports contain individual filled circles, with no Voronoi polygon edges. In Python, use `pp.voronoi_stipple(photo, n_points=2500, iterations=15, seed=7)`. The method follows the weighted-centroid approach described in [Adrian Secord’s Weighted Voronoi Stippling](https://www.cs.ubc.ca/labs/imager/tr/2002/secord2002b/).

**Color layers**, above the preview, works with every drawing method:

- **Single ink** uses one chosen pen color.
- **Subject + background** uses two independently chosen colors, initially teal for the subject and slate gray for the background strokes. **Automatic contrast** detects whether the image border is light or dark and selects the opposite tones as the subject. Adjust **Subject cutoff** to include more or less of it, or set **Split from** explicitly to brightness, darkness, or saturation. This is a tone-based mask; busy backgrounds may need manual cutoff tuning.
- **Tone layers** divides the selected image property into two, three, or four equal bands, each with its own color. Tone 1 contains the weakest values; the last layer contains the strongest.

Each layer has a visibility checkbox and a stroke count. Colors follow the original photo coordinates in the angled 3D and ridgeline views, so they stay attached to the subject as it moves. Color edits reuse the existing geometry; with auto update off, click **Update preview** before saving. Layers color existing strokes, so a method that omits the background will have no background strokes to recolor. Empty regions and the paper remain white.

SVG and PNG exports use the visible layers and selected colors. The SVG contains named color groups, and multi-color exports include a `layers/` folder with one SVG per nonempty visible layer. Every layer uses the same canvas and paper placement for separate pen passes. Color settings are saved in `settings.json`; the workbench does not change physical pens automatically.

**3D landscape / skyline** turns the photo into a height map viewed at an angle. **Landscape** draws a continuous surface grid; **City skyline** draws flat-roof blocks with streets between them. **Height from** selects brightness (the default), darkness, edges, or colour saturation. These are artistic heights derived from the image, rather than a reconstruction of the photographed scene.

- **View rotation °** turns the model around; **View elevation °** lowers or raises the camera. Try 35° rotation and 20° elevation for a skyline, or 30–40° elevation for an overview of terrain.
- **Relief** sets the maximum height as a fraction of the image's longest side. **Grid cells** sets the number of cells along that side; more cells add detail and take longer to render. Use **Terrain blur** to smooth hills and **Height gamma** above 1 to emphasize peaks. **Height cutoff** flattens weak values.
- **Street gap %** is available for city blocks and controls the empty space between buildings. **Hide lines behind surfaces** removes occluded lines; turn it off for a transparent wireframe.

The 3D projection has its own canvas, fitted to include the whole model. Its visible vector paths are shared by the preview, SVG, PNG, and plotter. The photo overlay is disabled for this method because it cannot align with the angled projection.

```python
import photoplot as pp

photo = pp.Photo("/path/to/your/photo.jpg")
landscape = pp.terrain_3d(photo, style="landscape", grid_size=60, blur=4,
                         azimuth=35, elevation=30, relief=0.30)
city = pp.terrain_3d(photo, style="city", grid_size=36, blur=2,
                    azimuth=35, elevation=20, relief=0.35)
landscape.preview()
```

**Circle scribble** shades with connected small circular loops. Use **Shade from** to follow darkness, brightness, edges, or colour saturation; stronger values make loops larger and more frequent. **Stroke spacing px** controls the average distance between strokes, **Loop radius px** sets the nominal radius at full strength, and **Loop density** sets turns per stroke-spacing distance at full strength.

- **Radius variation** changes loop sizes independently of the row shape. At 0, radii follow only the image tones; at 0.5 they vary smoothly between 50% and 150% of the tone-based radius (before limiting at the image boundary). The default is 0.45.
- **Stroke wander** (formerly Irregularity) bends strokes sideways and vertically, with broad sweeps, local backtracking, uneven spacing, and varied turning speeds. At 0, all rows stay horizontal; try 0.7–1.0 for a loose scribble. The default is 0.7.
- **Regular rows %** keeps some or all rows horizontal while the rest wander. Use 100 for all regular rows, 50 for a mixture, or 0 for all wandering rows. The percentage rounds to whole rows; their selection is repeatable with the seed. Radius variation works on both types. For regular rows with no random loop-size variation, set Regular rows to 100 and Radius variation to 0; image tones still control shading.

**Variation seed** gives another repeatable pattern, and is saved with the settings. Gamma, blur, and cutoff control the tones. Strokes lift across faint or empty regions, and stay inside the image. Try the **Detailed** preset for a tighter scribble, then zoom in to inspect the loops. In Python, `irregularity` controls stroke wandering, `radius_variation` controls loop-size variation, and `regular_rows` is the percentage of regular rows. Omitting `radius_variation` retains the earlier coupling to irregularity; the workbench always saves it explicitly.

**Circle halftone** draws small closed circle outlines whose radii follow darkness (the default), brightness, edge strength, or colour saturation. Choose the property with **Size from** and arrange circles on a square or staggered grid. **Circle spacing px** controls density; **Radius / spacing** sets the largest radius relative to that spacing before overlap. **Overlap %** increases radii by 0–200% while keeping centres fixed: 0 preserves separate circles, 50 makes radii 1.5 times larger, and 100 doubles them. Neighbours intersect once their radii add up to more than the spacing. Circles near the image boundary are limited to stay whole and inside the image. **Tone gamma** below 1 enlarges midtone circles; values above 1 emphasize stronger values. **Tone blur** smooths the sampled property, **Tone cutoff** removes weak values, and **Min radius px** skips circles too small to draw. For a bright subject on a dark background, try **Brightness** to leave the background empty. The same closed paths are used for previews, SVGs, and plotting.

**Preview zoom ×** above the images enlarges the drawing from 1× to 8×. When zoomed in, use **Left ↔ right %** and **Top ↔ bottom %** to move around the page; **Fit page** resets the view. Paths are rendered again at the selected scale for a sharp preview. Zoom and position change only the view: SVG and PNG exports always include the entire page, and the original photo stays as an overview. Loading a new photo resets the view.

**Pin comparison** keeps a frozen preview at its current zoom alongside your next experiment. **Photo & working resolution** controls brightness, contrast, inversion, and working size. **Paper & preview** sets paper size, orientation, margin, pen width, and a photo overlay. Channel outlines and ridgelines also offer automatic or manual subject / texture detection.

The working size limits the photo's longest side to 600, 1000, or 1800 pixels, without upscaling. It controls detail in both preview and exported vectors. Pixel-based spacing refers to the working image; blur and terrain sampling use downsampled pixels. Set the working size first, then tune the method. Increasing the size can change the drawing's density.

**Save SVG + PNG** writes a new timestamped folder under `output/` containing:

- `drawing.svg`: the visible paths in named color groups on the selected paper, in millimetres.
- `drawing.png`: the same colors and paper layout at 180 dpi, with a white background.
- `settings.json`: source reference, method, parameters, adjustments, and page settings.
- `layers/`: one registered SVG per visible, nonempty color layer when using subject/background or tone layers.

The optional photo overlay is shown only in the preview. Exports never overwrite earlier versions. Uploaded images remain in memory; save your original separately if you want to reproduce an uploaded-image session. The JSON is a settings record, not an image backup or an automatic session importer.

The latest valid drawing is available as `explorer.drawing`. It becomes `None` when settings change with auto update off, preventing accidental use of stale geometry. Use `explorer.drawing.optimize()` to reorder paths before plotting if needed. The workbench does not move the AxiDraw; optional plotting commands are commented out at the end of the notebook.

In Python, `pp.color_layers(drawing, photo, mode="subject", threshold=0.15)` assigns colors to existing paths. Use `mode="bands", n_layers=4` for four tone layers, and pass `colors=["#94a3b8", "#0f766e", "#d97706", "#7c3aed"]` to choose their colors. `drawing.path_layers` names each stroke's layer, `drawing.layer_colors` stores the palette, and `drawing.select_layers(["Subject"])` keeps one layer on the original canvas. Optimization preserves colors and source coordinates.

You can also launch the workbench from any notebook in this folder:

```python
from photo_explorer import PhotoExplorer

explorer = PhotoExplorer("/path/to/photo.jpg", output_dir="output")
explorer.show();
```

Run the geometry, controls, and export checks with:

```sh
python -m unittest -v test_photo_explorer
```
