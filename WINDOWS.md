# Photo / Ink for Windows

## Install and open

1. Copy `Photo-Ink-Windows.zip` to a **64-bit Intel/AMD Windows 10 or 11** PC.
2. Right-click the ZIP, choose **Extract All**, and put the `Photo-Ink` folder somewhere you want to keep it, such as Documents. Open the extracted folder.
3. Double-click **Install Photo Ink.bat**. Keep the setup window open while it downloads and installs the dependencies. Internet access is required.
4. The studio opens in your default browser. Next time, double-click **Photo Ink** on your desktop or Start menu, or **Open Photo Ink.bat** in the folder.

Keep the studio's console window open while using it. Press **Ctrl+C** there to stop the server. If Windows asks `Terminate batch job (Y/N)?`, press **Y**. Opening the launcher again reopens an already-running studio at <http://127.0.0.1:8766/>.

Setup uses a working 64-bit Python 3.12 installation if it finds one. Otherwise, it downloads the signed [Python 3.12.10 installer](https://www.python.org/downloads/release/python-31210/) from python.org and installs it for your Windows user. It verifies the installer's publisher before running it. Python 3.12 is selected for compatibility with the [official AxiDraw API](https://www.axidraw.com/doc/py_api/). It creates `.venv-windows` inside this app folder, installs both requirements files there, and checks dependency imports and the local web server before declaring success. This includes the drawing engine, notebook widget/kernel packages, and official USB plotting API.

Setup does not require an administrator on a normal personal Windows installation. Managed PCs may restrict PowerShell, downloads, or installing software. The launcher applies the PowerShell execution option to its own setup process only; it does not change your computer's execution policy.

Photo drawing loads its browser Python runtime from the internet. This package is not a fully offline installer. Text writing and paper guides do not need that runtime. Choose your AxiDraw's Windows COM port in **Plot & export** when using USB plotting; setup does not move the plotter. See [the plotter guide](docs/PLOTTER_WORKFLOW.md) for machine setup and pen calibration.

## Repair, update, or remove

- If a download or package installation fails, check the message, restore internet access, and run **Install Photo Ink.bat** again. Completed downloads and installed packages can be reused.
- Keep the extracted folder in place. If you move it, stop the studio, delete only `.venv-windows`, and run setup again to recreate the environment and shortcuts.
- For an update, stop the studio, extract the new package into the same folder, then run setup again.
- If the app environment becomes unusable, delete only `.venv-windows` and rerun setup. Your saved jobs are separate, under `%USERPROFILE%\.photo-ink`.
- To remove the app, stop the studio, delete the extracted app folder and the **Photo Ink** desktop/Start menu shortcuts. Saved jobs remain in `%USERPROFILE%\.photo-ink`. If setup installed Python and you no longer need it for anything else, uninstall Python through Windows Settings.
- This package targets Intel/AMD 64-bit Windows. ARM and 32-bit Windows are not covered by this installer.

## Developer checks

From a repository checkout, the same two `.bat` files work directly. To install without shortcuts or opening a browser:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-windows.ps1 -NoShortcut
```

An optional `-PythonExe 'C:\path\to\python.exe'` selects a specific 64-bit Python 3.12 for a new environment. Run `"Open Photo Ink.bat" --check` from Command Prompt to check imports and a temporary server without opening a browser or operating hardware. Run `python build_windows_package.py` to rebuild `dist/Photo-Ink-Windows.zip` from the application files. The Windows CI job installs dependencies, checks the batch launcher, and runs the server and job tests on Windows. The automatic Python download still needs a first-install check on a Windows machine with no existing Python.
