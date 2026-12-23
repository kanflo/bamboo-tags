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
    Invoke-Checked py -3.12 -m venv $venv
}
Invoke-Checked $python -m pip install --disable-pip-version-check -r shelfbackend\requirements.txt pyinstaller==6.22.3 pystray==0.19.5

$commit = (Invoke-Checked git log -1 --format=%h).Trim()
$date = (Invoke-Checked git log -1 --format=%cd --date=format:%Y-%m-%d).Trim()
$env:BAMBOOTAGS_VERSION = "$date $commit"

# --noconfirm replaces dist\BambooTags, do not run the program from there: its data would be lost
if ((Test-Path "$dist\BambooTags\data") -or (Test-Path "$dist\BambooTags\bambootags.conf")) {
    throw "$dist\BambooTags has been used, it has a data folder or config file. Move it away first."
}
Invoke-Checked $python -m PyInstaller portable\bambootags.spec --noconfirm --distpath $dist --workpath $build\work

$zip = "$dist\BambooTags-$date-$commit-windows.zip"
Compress-Archive -Path "$dist\BambooTags" -DestinationPath $zip -Force
Write-Host "Built $zip"
