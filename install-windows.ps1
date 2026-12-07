# Windows PowerShell 5.1 or later. Installs only for the current user.
[CmdletBinding()]
param(
    [string]$PythonExe,
    [switch]$NoShortcut
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Find-CompatiblePython {
    param([string]$Command, [string[]]$Prefix = @())
    if (-not $Command -or -not (Get-Command $Command -ErrorAction SilentlyContinue)) {
        return $null
    }
    try {
        $result = & $Command @Prefix -I -c 'import sys, struct; sys.exit(1) if sys.version_info[:2] != (3, 12) or struct.calcsize(''P'') != 8 else print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $result -and (Test-Path -LiteralPath "$result")) {
            return "$result"
        }
    } catch { }
    return $null
}

function Invoke-Python {
    param([string]$Executable, [string[]]$PythonArgs)
    & $Executable @PythonArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed (exit $LASTEXITCODE): $($PythonArgs -join ' ')"
    }
}

try {
    if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem -or
        $env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {
        throw 'This installer supports 64-bit Intel/AMD Windows 10 and 11.'
    }
    Set-Location -LiteralPath $PSScriptRoot
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'web\dist\index.html'))) {
        throw 'Extract the entire ZIP first, then run Install Photo Ink.bat from the extracted folder.'
    }
    Write-Host 'Photo / Ink setup - internet access is required.'
    Write-Host 'Keep this folder where you want the app to live. Setup creates its environment here.'

    $venv = Join-Path $PSScriptRoot '.venv-windows'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    $python = Find-CompatiblePython $venvPython
    if (-not $python) {
        if (Test-Path -LiteralPath $venv) {
            throw 'The .venv-windows environment is incomplete or incompatible. Delete only that folder and run setup again.'
        }
        if ($PythonExe) {
            $python = Find-CompatiblePython $PythonExe
            if (-not $python) { throw 'PythonExe must point to a working 64-bit Python 3.12 installation.' }
        } else {
            $python = Find-CompatiblePython 'py.exe' @('-3.12')
            if (-not $python) {
                $python = Find-CompatiblePython (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
            }
            if (-not $python) { $python = Find-CompatiblePython 'python.exe' }
        }

        if (-not $python) {
            # Last Python 3.12 release with a traditional Windows installer.
            # The official AxiDraw API supports Python through 3.12.
            $url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
            $temporary = Join-Path ([IO.Path]::GetTempPath()) ('photo-ink-' + [Guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $temporary | Out-Null
            try {
                $installer = Join-Path $temporary 'python-3.12.10-amd64.exe'
                Write-Host 'Downloading Python 3.12 from python.org...'
                [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer
                $signature = Get-AuthenticodeSignature -LiteralPath $installer
                if ($signature.Status -ne 'Valid' -or
                    $signature.SignerCertificate.Subject -notmatch 'O=Python Software Foundation(?:,|$)') {
                    throw 'The Python installer signature could not be verified. Setup stopped before running it.'
                }
                Write-Host 'Installing Python for your Windows user...'
                $process = Start-Process -FilePath $installer -Wait -PassThru -ArgumentList @(
                    '/passive', 'InstallAllUsers=0', 'Include_launcher=0', 'PrependPath=0',
                    'Include_test=0', 'Include_doc=0', 'Shortcuts=0', 'Include_pip=1'
                )
                if ($process.ExitCode -notin @(0, 3010)) {
                    throw "Python installation failed (exit $($process.ExitCode))."
                }
            } finally {
                Remove-Item -LiteralPath $temporary -Recurse -Force
            }
            $python = Find-CompatiblePython (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
            if (-not $python) {
                throw 'Python was not found after setup. Restart Windows if requested, then run this installer again.'
            }
        }
        Write-Host "Creating the app environment with $python..."
        Invoke-Python $python @('-m', 'venv', $venv)
    }

    Write-Host 'Installing drawing, notebook, and AxiDraw dependencies...'
    Invoke-Python $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip')
    Invoke-Python $venvPython @('-m', 'pip', 'install', '-r', 'requirements.txt', '-r', 'requirements-axidraw.txt')
    Invoke-Python $venvPython @('-m', 'pip', 'check')
    Invoke-Python $venvPython @('-X', 'utf8', 'check_install.py')

    if (-not $NoShortcut) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            foreach ($folder in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
                $shortcut = $shell.CreateShortcut((Join-Path $folder 'Photo Ink.lnk'))
                $shortcut.TargetPath = Join-Path $PSScriptRoot 'Open Photo Ink.bat'
                $shortcut.WorkingDirectory = $PSScriptRoot
                $shortcut.Description = 'Open the Photo / Ink local studio'
                $shortcut.Save()
            }
            Write-Host 'Desktop and Start menu shortcuts created.'
        } catch {
            Write-Warning "Could not create shortcuts: $_. You can still use Open Photo Ink.bat."
        }
    }
    Write-Host 'Ready. Double-click Open Photo Ink.bat or the Photo Ink shortcut.'
    exit 0
} catch {
    Write-Host "`nSetup failed: $_" -ForegroundColor Red
    exit 1
}
