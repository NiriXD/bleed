<#
.SYNOPSIS
    Build Bleed into a standalone Windows executable.

.DESCRIPTION
    Installs build dependencies (PyInstaller) if needed, renders the app icon,
    then produces dist\bleed.exe (single file) or dist\bleed\
    (--OneDir).

.EXAMPLES
    .\build.ps1                  # one-file GUI executable
    .\build.ps1 -OneDir          # folder build (faster launch)
    .\build.ps1 -NoIcon          # skip icon generation
    .\build.ps1 -SkipInstall     # assume pyinstaller is already installed
    .\build.ps1 -Python C:\Python315\python.exe
#>
[CmdletBinding()]
param(
    [string]$Python = "",
    [switch]$OneDir,
    [switch]$NoIcon,
    [switch]$SkipInstall,
    [switch]$Console
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

# ---------------------------------------------------------------------------
# 1. Interpreter
# ---------------------------------------------------------------------------
Write-Step "Locating Python"
if (-not $Python) {
    $candidates = @(
        "C:\Python315\python.exe",
        (Get-Command py -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }),
        (Get-Command python -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    ) | Where-Object { $_ -and (Test-Path $_) }

    if (-not $candidates) {
        throw "Python was not found. Install Python 3.10+ or pass -Python <path-to-python.exe>."
    }
    $Python = $candidates[0]
}
if (-not (Test-Path $Python)) { throw "Python not found at: $Python" }
Write-Host "Using $Python"
& $Python -c "import sys; print('Python', sys.version.split()[0]); assert sys.version_info >= (3, 10), 'Python 3.10+ required'"

# ---------------------------------------------------------------------------
# 2. Dependencies
# ---------------------------------------------------------------------------
if (-not $SkipInstall) {
    Write-Step "Installing runtime + build dependencies"
    & $Python -m pip install --disable-pip-version-check -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed with exit code $LASTEXITCODE" }
} else {
    & $Python -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller is not installed. Run without -SkipInstall first." }
}

# ---------------------------------------------------------------------------
# 3. Icon
# ---------------------------------------------------------------------------
$Icon = Join-Path $Root "assets\bleed.ico"
if (-not $NoIcon) {
    Write-Step "Rendering application icon"
    & $Python "tools\make_icon.py" $Icon
    if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }
}
$IconArg = @()
if ((Test-Path $Icon) -and -not $NoIcon) { $IconArg = @("--icon", $Icon) }

# ---------------------------------------------------------------------------
# 4. Clean previous output
# ---------------------------------------------------------------------------
Write-Step "Cleaning previous build"
foreach ($dir in @("build", "dist")) {
    if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }
}

# ---------------------------------------------------------------------------
# 5. PyInstaller
# ---------------------------------------------------------------------------
$Mode = if ($OneDir) { "--onedir" } else { "--onefile" }
$WindowMode = if ($Console) { "--console" } else { "--windowed" }

$logoPng = Join-Path $Root "assets\bleed_logo_1024.png"
$addDataArgs = @("--add-data", "assets\fonts;fonts")
if (Test-Path $logoPng) {
    $addDataArgs += @("--add-data", "assets\bleed_logo_1024.png;assets")
}

$args = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    $Mode,
    $WindowMode,
    "--name", "bleed",
    "--version-file", "assets\version_info.txt",
    "--hidden-import", "PyQt6.QtSvg"
) + $addDataArgs + @(
    "--exclude-module", "tkinter",
    "--exclude-module", "PyQt6.QtQml",
    "--exclude-module", "PyQt6.QtQuick",
    "--exclude-module", "PyQt6.QtQuickWidgets",
    "--exclude-module", "PyQt6.QtWebEngineCore",
    "--exclude-module", "PyQt6.QtWebEngineWidgets",
    "--exclude-module", "PyQt6.QtWebChannel",
    "--exclude-module", "PyQt6.QtMultimedia",
    "--exclude-module", "PyQt6.Qt3DCore",
    "main.py"
)
$args += $IconArg

Write-Step "Running PyInstaller ($Mode)"
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $Python @args 2>&1 | ForEach-Object { Write-Host $_ }
$pyiExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($pyiExit -ne 0) { throw "PyInstaller failed with exit code $pyiExit" }

# ---------------------------------------------------------------------------
# 6. Report
# ---------------------------------------------------------------------------
$exe = if ($OneDir) { "dist\bleed\bleed.exe" } else { "dist\bleed.exe" }
Write-Step "Build complete"
if (Test-Path $exe) {
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host "  executable : $((Resolve-Path $exe).Path)" -ForegroundColor Green
    Write-Host "  size       : $size MB"
    Write-Host ""
    Write-Host "Run it with:"
    Write-Host "  & '$((Resolve-Path $exe).Path)'"
} else {
    throw "Expected executable was not produced: $exe"
}
Write-Host ""
Write-Host "Note: optimizations that need Administrator will prompt for elevation." -ForegroundColor DarkGray
