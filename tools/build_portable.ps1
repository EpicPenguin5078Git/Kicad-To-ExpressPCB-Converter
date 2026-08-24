[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$OutputRoot = "dist",
    [string]$PyInstallerVersion = "6.22.2"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$OutputRoot = Join-Path $ProjectRoot $OutputRoot
$BuildRoot = Join-Path $ProjectRoot "build"
$ReleaseName = "KiCad-to-ExpressPCB"
$ReleaseDir = Join-Path $OutputRoot $ReleaseName
$SpecPath = Join-Path $ProjectRoot "$ReleaseName.spec"

Push-Location $ProjectRoot
try {
    & $Python -m pip install --upgrade "PyInstaller==$PyInstallerVersion"
    if ($LASTEXITCODE -ne 0) { throw "Unable to install PyInstaller." }

    Remove-Item -LiteralPath $BuildRoot -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $ReleaseDir -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $SpecPath -Force -ErrorAction SilentlyContinue

    & $Python -m PyInstaller `
        --noconfirm `
        --clean `
        --windowed `
        --onedir `
        --name $ReleaseName `
        --paths src `
        --distpath $OutputRoot `
        --workpath $BuildRoot `
        launch_kicad_expresspcb_gui.pyw
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

    Copy-Item -LiteralPath "README.md", "LICENSE", "requirements.txt" -Destination $ReleaseDir
    $VersionLine = Select-String -LiteralPath "pyproject.toml" -Pattern '^version\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($null -eq $VersionLine) { throw "Unable to read the application version from pyproject.toml." }
    $Version = $VersionLine.Matches[0].Groups[1].Value
    @(
        "KiCad to ExpressPCB $Version",
        "Portable Windows build.",
        "ExpressPCB Plus is optional and is not bundled with this application.",
        "Native .rrb output is experimental; inspect it before manufacture."
    ) | Set-Content -LiteralPath (Join-Path $ReleaseDir "VERSION.txt") -Encoding utf8

    $ZipPath = Join-Path $OutputRoot "$ReleaseName-portable.zip"
    Remove-Item -LiteralPath $ZipPath -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path $ReleaseDir -DestinationPath $ZipPath -Force
    Write-Host "Portable application: $ReleaseDir"
    Write-Host "Portable ZIP: $ZipPath"
}
finally {
    Pop-Location
}
