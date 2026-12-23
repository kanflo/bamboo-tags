# Builds the portable Windows version, see README.md:
#   powershell -ExecutionPolicy Bypass -File portable\windows\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$build = Join-Path $root "build\windows"
$dist = Join-Path $root "dist"
$venv = Join-Path $build "venv"
$python = Join-Path $venv "Scripts\python.exe"

# Windows PowerShell does not stop when a program fails
function Invoke-Checked {
    $program, $arguments = $args
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "$program failed with exit code $LASTEXITCODE" }
}

Set-Location $root
Invoke-Checked git submodule update --init shelfbackend/ha-bambulab

if (-not (Test-Path $python)) {
    # Python 3.12 from the py launcher, or the one named by BAMBOOTAGS_PYTHON (eg. in the release workflow)
    if ($env:BAMBOOTAGS_PYTHON) {
        Invoke-Checked $env:BAMBOOTAGS_PYTHON -m venv $venv
    } else {
        Invoke-Checked py -3.12 -m venv $venv
    }
}
Invoke-Checked $python -m pip install --disable-pip-version-check -r shelfbackend\requirements.txt pyinstaller==6.22.3 pystray==0.19.5

$commit = (Invoke-Checked git log -1 --format=%h).Trim()
$date = (Invoke-Checked git log -1 --format=%cd --date=format:%Y-%m-%d).Trim()
$env:BAMBOOTAGS_VERSION = "$date $commit"

# Built in a folder of its own, PyInstaller replaces the whole folder. dist\BambooTags then gets the
# new program, its config, data and logs are kept, so that it can be run from there.
$fresh = Join-Path $build "dist"
Invoke-Checked $python -m PyInstaller portable\bambootags.spec --noconfirm --distpath $fresh --workpath $build\work

# The zip has the program only
$zip = "$dist\BambooTags-$date-$commit-windows.zip"
New-Item -ItemType Directory -Force $dist | Out-Null
Compress-Archive -Path "$fresh\BambooTags" -DestinationPath $zip -Force

$target = Join-Path $dist "BambooTags"
$running = Get-Process -Name BambooTags -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($target, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    Write-Host "Built $zip"
    throw "Bamboo Tags is running from $target, quit it in the tray and build again to update it there."
}
# The program is BambooTags.exe and _internal\ (PyInstaller's folder for the rest), the other files
# are the user's: bambootags.conf, data\ and logs\
New-Item -ItemType Directory -Force $target | Out-Null
if (Test-Path "$target\_internal") { Remove-Item -Recurse -Force "$target\_internal" }
Copy-Item -Recurse -Force "$fresh\BambooTags\*" $target
Write-Host "Built $zip and updated $target, its config, data and logs are kept"
