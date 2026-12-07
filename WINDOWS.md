# Photo / Ink for Windows

## Install and open

You need a **64-bit Intel/AMD Windows 10 or 11** PC and an internet connection. Setup installs Python for you if needed.

1. Open [the repository](https://github.com/albiangela/pen-plotter-app), click **Code → Download ZIP**, then right-click the downloaded `pen-plotter-app-main.zip` and choose **Extract All**.
2. Move the extracted **`pen-plotter-app-main`** folder into **Documents**, then open it. You should see **Install Photo Ink.bat** and **Open Photo Ink.bat** directly inside. If you see another folder first, open that folder. Do not run the files while they are still inside the ZIP.
3. Double-click **Install Photo Ink.bat**. Leave the setup window open and wait for it to finish.
4. The studio opens in your browser at <http://127.0.0.1:8766/>. You are ready to use it.

**Using the Windows package instead?** Extract `pen-plotter-app-windows.zip`. Its app folder is named **`pen-plotter-app`**; follow steps 2–4 with that folder. Keep the name supplied by your download—no renaming is needed. Existing installations can keep their current folder name.

## Open it next time

Double-click **Photo Ink** on your desktop or Start menu. You can also open the app folder and double-click **Open Photo Ink.bat**. You only need the installer again for an update or repair.

Keep the studio's console window open while using it. Press **Ctrl+C** there to stop the server. If Windows asks `Terminate batch job (Y/N)?`, press **Y**. Opening the launcher again reopens an already-running studio at <http://127.0.0.1:8766/>.

## What setup installs

Setup uses a working 64-bit Python 3.12 installation if it finds one. Otherwise, it downloads the signed [Python 3.12.10 installer](https://www.python.org/downloads/release/python-31210/) from python.org and installs it for your Windows user. It verifies the installer's publisher before running it. Python 3.12 is selected for compatibility with the [official AxiDraw API](https://www.axidraw.com/doc/py_api/).

The app's packages go in `.venv-windows` inside the app folder. Setup installs the drawing tools, notebook widget/kernel packages, and AxiDraw driver, then checks that the local server works. It also creates the **Photo Ink** shortcuts. You do not need to type any commands for normal installation.

Setup does not require an administrator on a normal personal Windows installation. Managed PCs may restrict PowerShell, downloads, or installing software. The launcher applies the PowerShell execution option to its own setup process only; it does not change your computer's execution policy.

Photo drawing loads its browser Python runtime from the internet. This package is not a fully offline installer. Text writing and paper guides do not need that runtime. Choose your AxiDraw's Windows COM port in **Plot & export** when using USB plotting; setup does not move the plotter. See [the plotter guide](docs/PLOTTER_WORKFLOW.md) for machine setup and pen calibration.

## Repair, update, or remove

- If a download or package installation fails, check the message, restore internet access, and run **Install Photo Ink.bat** again. Completed downloads and installed packages can be reused.
- **Move or rename the folder:** stop the studio, move or rename the app folder, delete only the `.venv-windows` folder inside it, and double-click **Install Photo Ink.bat** again. This recreates the environment and shortcuts at the new location.
- **Update:** stop the studio, extract the new package, and copy its contents into your existing app folder. `Install Photo Ink.bat` should remain directly inside the app folder, not inside a second nested folder. Run **Install Photo Ink.bat** again.
- If the app environment becomes unusable, delete only `.venv-windows` and rerun setup. Your saved jobs are separate, under `%USERPROFILE%\.photo-ink`.
- To remove the app, stop the studio, delete the extracted app folder and the **Photo Ink** desktop/Start menu shortcuts. Saved jobs remain in `%USERPROFILE%\.photo-ink`. If setup installed Python and you no longer need it for anything else, uninstall Python through Windows Settings.
- This package targets Intel/AMD 64-bit Windows. ARM and 32-bit Windows are not covered by this installer.

## Developer checks

The same two `.bat` files also work in a Git checkout named `pen-plotter-app`. Open PowerShell in that folder. To install without shortcuts or opening a browser:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-windows.ps1 -NoShortcut
```

An optional `-PythonExe 'C:\path\to\python.exe'` selects a specific 64-bit Python 3.12 for a new environment. Run `"Open Photo Ink.bat" --check` from Command Prompt to check imports and a temporary server without opening a browser or operating hardware. Run `python build_windows_package.py` to rebuild `dist/pen-plotter-app-windows.zip` from the application files. The Windows CI job installs dependencies, checks the batch launcher, and runs the server and job tests on Windows. The automatic Python download still needs a first-install check on a Windows machine with no existing Python.
