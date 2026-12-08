# From the studio to an AxiDraw A4/A3

The studio runs in two ways. The public GitHub Pages edition creates drawings and downloads SVGs. Run `studio_server.py` on your computer to use the same interface with **Send to AxiDraw**, pen controls, estimation, pause/resume, and prompts between colors. The local server calls the official AxiDraw Python API through `axidraw_job.py`; your browser does not implement a USB driver.

## Install local plotting support

Keep the folder name supplied by your download. No renaming is needed.

1. Open [the GitHub repository](https://github.com/albiangela/pen-plotter-app) and choose **Code → Download ZIP**, or use the supplied `pen-plotter-app-windows.zip` package.
2. Extract the ZIP. The GitHub download contains **`pen-plotter-app-main`**; the Windows package contains **`pen-plotter-app`**.
3. Put the extracted app folder in **Documents**. Open it and check that `Install Photo Ink.bat`, `studio_server.py`, and `requirements.txt` are directly inside. Do not run setup from inside the ZIP.

### Windows

For **64-bit Intel/AMD Windows 10 or 11**:

1. In the app folder, double-click **Install Photo Ink.bat**.
2. Keep the setup window open and wait. It installs Python and the required packages, including the AxiDraw driver, then opens the studio.
3. Next time, double-click the **Photo Ink** desktop shortcut or **Open Photo Ink.bat** in the app folder.

### macOS or Linux

With **Python 3.12** installed, open Terminal and run these lines one at a time:

```sh
cd ~/Documents/pen-plotter-app-main
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-axidraw.txt
python studio_server.py --open
```

The commands use the GitHub ZIP folder. For a Git clone or Windows package, use `~/Documents/pen-plotter-app` instead. If the folder is elsewhere, use its actual path. If `python3.12` is not found, install Python 3.12 before continuing.

### Once the studio opens

The address is <http://127.0.0.1:8766/>. Keep the console or Terminal window open while using it; press **Ctrl+C** there to stop it. On Windows, answer **Y** if asked to terminate the batch job. Internet access is needed for setup and for loading the photo tools. Installation does not move the plotter.

If you move or rename an installed copy, stop the studio and delete only its Python environment folder (`.venv-windows` on Windows or `.venv` on macOS/Linux), then repeat setup at the new location. Saved jobs remain in your home folder under `.photo-ink`.

## What to learn from PlotterForge

The reference is [AdrienLF/plotterforge](https://github.com/AdrienLF/plotterforge), reviewed at commit [`35a287f`](https://github.com/AdrienLF/plotterforge/tree/35a287f03ca17d63a63be1773406d23471e8964b).

Its useful separation is:

```text
Image and style → page geometry → pen passes → frozen job → device driver
                                       ↓             ↓
                                   SVG export    progress / resume
```

| Read this source | What it teaches | How Photo / Ink applies it |
| --- | --- | --- |
| [PlotterPanel.svelte](https://github.com/AdrienLF/plotterforge/blob/35a287f03ca17d63a63be1773406d23471e8964b/frontend/src/components/panels/PlotterPanel.svelte) | Keep estimates, preview, machine setup, and pen timing distinct. | The Plot stage reviews geometry, page size, and pen passes; the guide explains local setup. |
| [plotter/jobs.py](https://github.com/AdrienLF/plotterforge/blob/35a287f03ca17d63a63be1773406d23471e8964b/plotter/jobs.py) | Freeze job inputs and save progress separately from the editable artwork. | Each local job stores its source SVG, machine settings, status, and returned driver data. |
| [plotter/worker.py](https://github.com/AdrienLF/plotterforge/blob/35a287f03ca17d63a63be1773406d23471e8964b/plotter/worker.py) | Treat pen changes and stopping as job state transitions. | The local studio freezes a job and waits for a new Start pass action after every color. |
| [plotter/grbl.py](https://github.com/AdrienLF/plotterforge/blob/35a287f03ca17d63a63be1773406d23471e8964b/plotter/grbl.py) | Give the device one owner and handle errors and timeouts at the transport boundary. | The local helper uses a process lock and delegates USB transport to `pyaxidraw`. |

PlotterForge's driver sends GRBL G-code. Your AxiDraw uses a different controller protocol. Its homing, pen-Z commands, and reset bytes should not be transplanted into an AxiDraw driver. Use the [official AxiDraw Python API](https://axidraw.com/doc/py_api/) for SVG plotting, calibrated pen controls, preview, and resume.

One detail to watch when studying any controller: a command being accepted is not always proof that the carriage has finished moving. GRBL has a motion planner queue; its [interface documentation](https://github.com/gnea/grbl/wiki/Grbl-v1.1-Interface) distinguishes responses and status reports. A durable resume checkpoint must represent confirmed physical progress. Our AxiDraw helper uses the driver's returned SVG instead of inventing a path counter.

## Plot directly from the program

On Windows, double-click **Open Photo Ink.bat** in the app folder. On macOS/Linux, open Terminal and run:

```sh
cd ~/Documents/pen-plotter-app-main
source .venv/bin/activate
python studio_server.py --open
```

Use the actual app folder path if its name or location differs. This opens <http://127.0.0.1:8766/>. Keep the launcher running. The public Pages edition links to this local studio; it does not remotely operate your machine.

1. Connect the AxiDraw by USB and power, put the carriage at its starting corner, and secure the sheet. Open **Plot & export** and select A4 or A3. USB detection only lists devices; it does not move them. If several are connected, select the intended port.
2. Use the visible **Control the pen** section. Click **Raise pen ↑** or **Lower pen ↓** to move only the pen holder. The **Raised position (%)** and **Lowered position (%)** fields set the targets; changing a field alone does not move it. Click its button to apply the new value. Adjust the pen mounting to check clearance and light contact. Drawing and travel speed are under **Drawing speed & setup**.
3. For a first test, choose **Machine test · 20 mm square** under **Drawing to send**. It needs no photo and draws a square with diagonals 20–40 mm from the starting corner. For artwork, choose **Current drawing**. **Paper guides → Use in local plotter** selects a guide instead.
4. Click **Estimate** for an offline simulation. Click **Send to AxiDraw** to save a fixed copy of the selected drawing and settings. Sending alone does not move hardware.
5. Load the indicated pen and click **Pen loaded — start pass 1**. After that pass finishes, the program asks for the next pen and waits for you to start it. The pen list shows completed, current, and pending passes.
6. Use **Pause**, then **Resume this pen** or **Return home**. These use the driver's native pause/resume data. Pause is a request that takes effect at a driver boundary, not an instantaneous emergency stop; the physical pause button remains available.

If the pen buttons move in the opposite direction, click **Swap up/down**. This exchanges the two position values without moving the pen; then click **Raise pen** to test. Both numeric orders are supported (for example, up 30% and down 60%). The chosen positions apply to manual controls and all future plotting passes, and are remembered in this browser for the selected machine model and detected USB port. A queued job keeps its original settings, so clear and resend it before plotting with a changed calibration.

Editing a photo after sending cannot change the active job. Refreshing the page recovers its status without restarting it, although the original photo editor clears on reload. Model, port, speed, and pen settings remain fixed for that job. The selected USB port cannot silently change between colors. The status shows pass boundaries rather than an invented percentage of physical progress. An old estimate stays labelled with its original drawing name; re-estimate after editing.

The **Plot timer** appears over the preview and in the current job. It records total elapsed plotting time and the current pen's time, excluding pauses, pen changes, and a separate Return home operation. Refreshing the page or restarting after a normal pause preserves it. Run **Estimate before Send** with the same drawing and machine settings to also see approximate time remaining. If an estimate is exceeded, elapsed time keeps counting; wait for the driver's completion or pen-change prompt. A crash can lose time since the last checkpoint, so recovered time is marked as a lower bound. Jobs started before this update have no retrospective timer. Restart the helper after an existing job finishes to load an update.

The queue and per-pass jobs are private files under `~/.photo-ink/`. A normal pause can resume, including after restarting the local server. A process crash, USB loss, or power loss is treated as interrupted unless the driver already saved a confirmed pause or completion. Restore the machine position before clearing an interrupted job and sending another. Return home before clearing a normally paused job. Use one studio at a time and do not operate it simultaneously from the CLI or another plotter program.

## Move the starting point before a drawing

In **Plot & export → Drawing starting point**, place the carriage physically at its machine home corner and click **Carriage is at home — set zero**. This records the reference without moving anything. Enter **X offset (mm)** and **Y offset (mm)**, then click **Move pen to offset**. Alternatively, select a nudge distance (0.1, 1, 5, or 10 mm) and use the X/Y arrows. **Return to zero** moves back to the recorded machine home. Each movement raises the pen first, using your pen-height and distance calibration.

Offsets are absolute distances from that reference. X is the long machine axis and Y is the short axis; positive values move away from home. These axes stay the same when portrait artwork rotates. For example, X 20 / Y 10 places the next drawing's origin 20 mm along X and 10 mm along Y. Moving to X 25 / Y 10 from there travels only another 5 mm along X. The drawing keeps its page margins relative to this new origin. Editing a number alone sends no movement; apply it before **Estimate → Send → Start pass**.

The entire rotated page must fit inside the remaining machine travel. The studio shows the remaining page area and prevents sending an overflowing page. Choose a smaller paper size or reduce the offset if needed. The 20 mm test square uses a 60 × 60 mm page; full-machine placement guides require zero offset. SVG downloads keep their page coordinates; the physical starting offset is stored in the local job, not translated into exported paths.

Every completed pen pass returns to the applied starting point, and **Return home** during a paused job also returns to that job's starting offset. Finish or clear the job before changing its origin. Saved-job selections retain the original starting offset, model, USB device, and distance calibration; the studio requires the same applied origin before sending them. This is separate from **Offset selected lines**, which shifts selected paths within the page.

Browser reloads retain the tracked position. After an idle helper restart, an interrupted positioning move, or a detected USB disconnect, restore the carriage to machine home and set zero again. Do the same after moving the carriage by hand or cycling power, which the app cannot reliably detect. A saved active job can continue through its existing pause/resume workflow if the carriage and sheet have stayed fixed. Return to zero before changing distance calibration. Restart the helper after an existing job finishes to load this update.

The implementation uses the official driver's [millimetre walk commands](https://axidraw.com/doc/py_api/#manual_cmd). The app checks the tracked start and target, raises the pen first, and keeps exclusive device access for the complete two-axis move. Hardware tests still require your machine; automated positioning checks use a simulated driver.

## Prepare a page

The selector's **Offset selected lines** controls move the next pass by signed X/Y millimetres. Positive X moves right, positive Y moves down in the page view; negative values move left or up. Select lines first, enter the offset, and compare the ink-colored shifted preview with the dashed gray originals. **Reset offset** returns to the original positions. Offsets are limited to ±50 mm and are blocked if the selected paths would extend outside the page. Zoom affects only the view. The downloaded SVG and local plotter use the same shifted paths, with the original page size and saved distance calibration. Use **Use in local plotter → Estimate → Send → Start pass** to plot the reviewed result. Editing an offset invalidates a prepared selection; use it again before sending. Queued jobs remain fixed, and loading another source resets offsets to zero.

For a second layer over an existing plot, open **Select lines → Load saved local job**. **All pen passes · full drawing** shows the complete drawing by default, including subject and background inks. Use **Show pen passes** to focus on one ink if needed, then click individual lines to toggle them. Highlighted lines are included; faded lines are omitted. **Fit** displays the entire page, including portrait pages. Use zoom to separate dense paths, Shift-click to add a range in SVG order, or enter first/last line numbers. Each line is a complete SVG path or mark, including dots. A selection across inks becomes one new pen pass with the source geometry and any selected X/Y offset.

To select groups, use **Selection tool → Brush select** or **Box select** above the preview. Brush selects whole paths along your sweep; Box selects paths crossing or inside the rectangle, including lines whose endpoints are outside. Adjust the brush radius to change how many nearby lines you catch. Choose **Drag action → Remove from selection** to subtract a group, or **Undo selection** to reverse one complete drag (up to 20 changes). Escape cancels an active drag. The tools work with mouse, pen, and touch. Zoom in for finer control, then use **Pan preview** to move around without editing the selection. Brush and box outlines are visual guides. Exported paths use their original coordinates plus any X/Y offset; page size stays fixed.

Choose the second ink, click **Use in local plotter**, then **Estimate → Send to AxiDraw → Start pass**. Load the matching physical pen. Keep the paper and machine home position fixed: the new SVG keeps the full original page and path geometry, with any selected X/Y offset added as a translation. Saved-job selections also retain the original model, USB port, and distance calibration. Selection never changes the original queued drawing. An active first job must finish before the second is sent. The selector can also load the current preview or an exported Photo / Ink SVG; for these sources, use the same machine calibration as the first pass. Refreshing clears an unsent selection; reload the saved job to select again. Imported SVGs must use simple self-contained geometry, without styles, clipping, or linked content.

1. In **Photo**, choose your image and paper. Keep **A4** for the A4 machine; the A3 can also use smaller pages.
2. In **Draw**, choose a style and tune it. **Ink & color layers** sets visible pen passes.
3. In **Plot & export**, select the intended AxiDraw model and review the pass list and page dimensions.
4. Download **All files**. For multiple colors, use the SVGs in `layers/` one at a time, keeping the sheet fixed between passes.

The browser's draw/travel figures measure the prepared geometry. They omit the trip from home, trips between pen passes, acceleration, pen timing, and any reordering by another program. They are not a machine time estimate. For stippling, exported circles can be traced as tiny outlines by an SVG driver; a filled preview circle does not imply a native stationary pen tap. Test the pen and dot size on scrap paper.

## When to change the pen

Multi ink means one physical pen per color pass. **Plot & export** shows the order, color swatch, and SVG download for every nonempty visible layer. Two, three, and four colors follow the same procedure; hidden or empty layers are skipped and the remaining passes are numbered consecutively.

1. Download **All files** and unzip it. Read `PEN_ORDER.txt`; `pen-plan.json` records the same ordered colors, mark counts, and filenames.
2. Load the first pen and plot `layers/01_…svg` with your selected model and calibrated pen heights.
3. Wait until the helper prints **Pass completed** and reports `"status": "completed"`. Let the raised pen stop before replacing it. Keep the sheet and carriage fixed and adjust the replacement pen to the same writing height.
4. Plot the next numbered SVG. Repeat until the last pass finishes.

A **paused**, **homed**, failed, or interrupted job is not a finished pass. Resume the same job after a normal pause; finish that color before moving on. The public website cannot observe USB. The local studio observes pass completion and prompts for each replacement pen; neither edition invents a live pen-change countdown. The combined `drawing.svg` plots all colors using the installed pen and contains no automatic pause commands. Use the individual SVGs for separate inks. Each preserves the complete original page and offsets, so do not crop or fit individual layers to their marks.

## Draw a paper placement guide

Open **Paper guides** in the top bar, without uploading a photo. Choose A4 or A3 and select your paper outlines. The initial selection includes the A-series sizes that fit and US Letter. B4/B5, US Legal, and 4 × 6, 5 × 7, and 8 × 10 inch photo sizes are also available. Oversized formats are disabled; Tabloid is 431.8 mm long and exceeds the nominal A3 travel of 430 mm.

Choose **Label height (mm)** to set the actual height of the guide lettering, from 1 to 20 mm. It starts at 4 mm. This changes paper-size labels, HOME, and the ruler's text; rectangles and the ruler length keep their original dimensions. Check the preview when using large lettering with closely nested formats. Turning off **Draw text labels** leaves the independent ruler control available.

Download the guide SVG, estimate it with the matching machine, and plot it once on a fixed backing sheet using one fine pen. **Draw text labels** and **Draw calibration ruler** are separate controls: leave the ruler on and labels off for a ruler without any text. Choose a **10 mm** or **100 mm** ruler; 100 mm gives a more precise scale check. Measure between the centers of its two end ticks after plotting to verify scale. Labels and ruler marks use vector strokes, so they plot without installed fonts. The full machine canvas is intentional: **do not resize, center, crop, or fit this SVG to the selected rectangles**.

All rectangles share the machine home corner. Position the actual paper with its long edge along the long axis of the machine, matching the corresponding outline. The path centers are 0.1 mm inside the true paper boundary, keeping the A3 outline within the driver’s travel; a 0.2 mm pen puts the outside of its ink on the nominal paper edge. With a different pen width, allow for this small inset. Keep the machine and backing sheet fixed for subsequent artwork, and select the same paper size in **Photo & page**. Smaller sheets align at the shared corner, not at the center of the machine.

The local helper automatically rotates portrait artwork to this landscape machine footprint. This changes the artwork orientation on the sheet without changing the guide’s physical paper dimensions. If using different plotting software, keep the same origin, scale, and rotation settings. The placement guide is a paper reference; it does not mechanically home or calibrate the machine.

## Write text with the plotter

Open **Write text** in the top bar. Type or paste up to 5,000 characters, then choose **Simple single-stroke** or **Cursive single-stroke**. Both styles use Hershey vector lettering, including uppercase, lowercase, common Latin accents, numbers and punctuation. Unsupported characters are listed explicitly instead of being silently dropped. The editor works without a photo or the Python photo runtime.

Set **Capital letter height (mm)**, paper, orientation, machine and alignment. The height is measured on a capital H; accents and descending strokes can extend beyond it. **Spacing, position & ink** controls line spacing, extra letter spacing, margins, right/down offsets, pen width and ink color. Word wrapping is enabled by default and preserves explicit line breaks. The editor reports overflow before export; it does not shrink the text or clip words to make them fit. Use **Whole page** to review position and **Lettering detail** to inspect strokes; preview zoom does not change the exported page.

Download **text SVG**, or click **Use in local plotter** to select the prepared text under **Drawing to send**. Then use **Estimate → Send to AxiDraw → Pen loaded — start pass**. Text is already converted to pen paths and needs no installed fonts on the plotting computer. The local machine's saved distance calibration applies to text just as it does to drawings and guides. Editing the text after selecting it requires **Use in local plotter** again; queued jobs always keep their frozen copy. The editor clears on reload, and local jobs are stored under `~/.photo-ink/`.

## Correct a measured distance mismatch

In the local studio, open **Plot & export → Distance calibration**. The default **Motor distance** is **100%**. If the 100 mm ruler measures 80 mm, set **125%** (`100 ÷ 80 × 100`) and click **Save for this USB device**. For a later adjustment, use `new percentage = current percentage × intended length ÷ measured length`. Calibration applies equally to both axes and is saved locally for the selected USB port; reconnecting at a different port may require selecting the calibration again. Saving does not open USB or move the machine.

Start a new **Machine test · 20 mm square** and measure both sides before plotting a full guide. A uniform correction is appropriate when both axes have the same proportional error; unequal or inconsistent errors need further diagnosis. The SVG dimensions and paper limits stay unchanged: the local driver adjusts motor steps per millimetre, with speed and acceleration limits reduced when necessary. Queued and paused jobs retain their original calibration for every pen pass and resume. Finish or clear an old job before sending a newly calibrated one. Command-line jobs use an explicit `--distance-scale 1.25` for the same 125% correction; the browser's saved USB profile is not automatically applied to CLI jobs.

## Use command-line plotting (optional)

The local studio buttons are enough for normal plotting. To use the commands below, first open a terminal in the app folder and activate the environment created during setup:

- **Windows:** open the app folder in File Explorer, type `cmd` in the address bar, and press Enter. Run `.venv-windows\Scripts\activate.bat`.
- **macOS/Linux:** open Terminal, run `cd ~/Documents/pen-plotter-app-main`, then `source .venv/bin/activate`. Adjust the path if needed.

Put your exported SVG in the app folder or use its full path in the commands.

**Machine model and USB port are separate choices.** `--model A4` chooses driver model 1; `--model A3` chooses model 2. If both machines are connected, choose the correct serial device using `--port /path/to/device` instead of relying on automatic device selection. List ports without moving anything using `python -m serial.tools.list_ports`.

## Estimate first

```sh
python axidraw_job.py estimate drawing.svg --model A4
```

This calls the official driver with `preview=True`, so it does not connect to or move the plotter. It reports estimated seconds, drawing distance, total distance, and pen lifts. Change to `--model A3` for the larger machine. The helper accepts self-contained vector SVGs with dimensions in millimetres and rejects pages larger than the nominal model area (300 × 218 mm for A4; 430 × 297 mm for A3). This also permits Letter on A4 and Legal on A3. Geometry must remain inside the actual travel limits; ordinary drawing margins and the guide’s 0.1 mm inset provide clearance.

AxiDraw speed values are driver percentages, not millimetres per second. Pen positions are servo settings, not physical heights. Defaults are starting settings, not a calibration for every pen.

## Calibrate, then plot

Secure the paper and place the carriage at the machine's normal starting corner following its setup instructions. Set the pen so that it clears the paper when raised and writes without excessive pressure when lowered. The following commands physically move the pen:

```sh
python axidraw_job.py pen-up --model A4 --pen-pos-up 60 --pen-pos-down 30
python axidraw_job.py pen-down --model A4 --pen-pos-up 60 --pen-pos-down 30
python axidraw_job.py pen-up --model A4 --pen-pos-up 60 --pen-pos-down 30
```

Replace those values with your calibrated settings. Then run one selected SVG:

```sh
python axidraw_job.py plot drawing.svg --model A4 --speed-pendown 25 --speed-penup 75 --pen-pos-up 60 --pen-pos-down 30
```

`plot` starts physical movement. It first saves a private job under `~/.photo-ink/jobs/` and prints its ID. It preserves the input SVG and chosen settings, enables keyboard pausing, and keeps the reviewed path order. Portrait pages use the official driver's automatic rotation; confirm the paper orientation before starting. The helper does not automatically unlock, home, or recalibrate the machine.

## Pause, home, and resume

Press the AxiDraw's physical pause button or Ctrl-C in the terminal running the job. The official API pauses at its supported boundary and returns an updated SVG containing resume information. The helper saves that SVG before marking the job paused.

```sh
python axidraw_job.py status JOB_ID
python axidraw_job.py home JOB_ID
python axidraw_job.py resume JOB_ID
```

Replace `JOB_ID` with the printed ID. `home` is optional and uses `res_home`; it saves the updated resume SVG before a subsequent `resume`. Resume uses `res_plot` with the same model, port, pen positions, and speeds. Do not move the paper or carriage by hand between these steps.

A power loss, USB disconnect, or terminated process is not treated as an ordinary pause. Such jobs remain interrupted and are not automatically resumable. Inspect the machine state and the driver's recovery guidance before deciding how to continue. The physical pause button remains available. The local studio also has a Pause button; the public static edition has no live device controls.

The helper's device lock coordinates Photo / Ink processes. Close other plotter software before using it: another application does not honor our lock. Job files contain artwork and should stay private; they are not published to GitHub.

## Local connection implementation

`studio_server.py` serves only `web/dist/` and listens on `127.0.0.1`. Device operations require the local page's origin and a session token; the server grants no cross-origin access. It rejects foreign Host headers and iframe embedding. No public endpoint or incoming-network binding is provided.

The background worker runs one operation at a time and shares the CLI's device lock. Pen passes carry a job ID and pass index, so a stale or duplicate Start request cannot accidentally begin the next color. The queue keeps SVGs and settings fixed and uses the existing helper's durable per-pass resume files. Browser pausing relays to the installed official API's `transmit_pause_request` after the driver initializes its event; native keyboard signal handling is disabled in worker threads. This was checked against API 3.9.6. Drivers missing that pause interface are rejected before plotting.

Automated HTTP and browser tests use fake drivers, including pause/resume, duplicate starts, reload recovery, missing USB devices, and color changes. Official-driver preview is also checked without opening USB. Physical behavior still needs validation with your machine and pen.
