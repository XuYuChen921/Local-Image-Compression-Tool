Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot

$buildDir = Join-Path $projectRoot "build"
$distDir = Join-Path $projectRoot "dist"
$specPath = Join-Path $projectRoot "local_image_compressor.spec"

if (Test-Path -LiteralPath $buildDir) {
    Remove-Item -LiteralPath $buildDir -Recurse -Force
}

if (Test-Path -LiteralPath $distDir) {
    Remove-Item -LiteralPath $distDir -Recurse -Force
}

python -m PyInstaller --noconfirm --clean $specPath

$exePath = Join-Path $distDir "LocalImageCompressor.exe"
if (-not (Test-Path -LiteralPath $exePath)) {
    throw "Build failed: $exePath was not created."
}

Write-Host ""
Write-Host "Build complete:"
Write-Host $exePath
