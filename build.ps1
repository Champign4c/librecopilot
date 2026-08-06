# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Construit librecopilot.oxt et l'installe dans LibreOffice.
#
#   .\build.ps1                 -> construit + installe pour l'utilisateur
#   .\build.ps1 -Shared         -> installe pour tous les utilisateurs
#                                  (LibreOffice doit être fermé, droits admin)
#   .\build.ps1 -PackageOnly    -> construit seulement le .oxt
#   .\build.ps1 -Uninstall      -> désinstalle l'extension

param(
    [switch]$Shared,
    [switch]$PackageOnly,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$root    = $PSScriptRoot
$srcDir  = Join-Path $root "src"
$outDir  = Join-Path $root "build"
$oxt     = Join-Path $outDir "librecopilot.oxt"
$extId   = "org.librecopilot"

$loProgram = "C:\Program Files\LibreOffice\program"
if (-not (Test-Path $loProgram)) {
    $loProgram = "C:\Program Files (x86)\LibreOffice\program"
}
$unopkg = Join-Path $loProgram "unopkg.com"

function Assert-LibreOffice {
    if (-not (Test-Path $unopkg)) {
        throw "unopkg introuvable. LibreOffice est-il installé ? ($unopkg)"
    }
}

function Stop-SofficeIfRunning {
    $procs = Get-Process -Name soffice, soffice.bin -ErrorAction SilentlyContinue
    if ($procs) {
        Write-Output "LibreOffice est ouvert : fermeture en cours..."
        $procs | Stop-Process -Force
        Start-Sleep -Milliseconds 1500
    }
}

if ($Uninstall) {
    Assert-LibreOffice
    Stop-SofficeIfRunning
    $args = @("remove", $extId)
    if ($Shared) { $args += "--shared" }
    & $unopkg @args
    Write-Output "Extension désinstallée."
    return
}

# ---------------------------------------------------------------- icônes
& (Join-Path $root "tools\make_icons.ps1") | Out-Null

# ---------------------------------------------------------------- nettoyage
Get-ChildItem -Path $srcDir -Recurse -Directory -Filter "__pycache__" `
    -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

# ---------------------------------------------------------------- contrôles
$required = @(
    "description.xml",
    "META-INF\manifest.xml",
    "librecopilot_main.py",
    "registry\Addons.xcu",
    "registry\Factories.xcu",
    "registry\Jobs.xcu",
    "registry\ProtocolHandler.xcu",
    "registry\Sidebar.xcu"
)
foreach ($rel in $required) {
    $p = Join-Path $srcDir $rel
    if (-not (Test-Path $p)) { throw "Fichier manquant : $rel" }
}

# Vérifie que le Python de l'extension compile avant de packager.
$py = Join-Path $loProgram "python.exe"
if (Test-Path $py) {
    Write-Output "Vérification de la syntaxe Python..."
    & $py -m compileall -q "$srcDir\pythonpath" "$srcDir\librecopilot_main.py"
    if ($LASTEXITCODE -ne 0) { throw "Erreur de syntaxe Python." }
    Get-ChildItem -Path $srcDir -Recurse -Directory -Filter "__pycache__" `
        -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
}

# ---------------------------------------------------------------- paquet
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
if (Test-Path $oxt) { Remove-Item $oxt -Force }

# ZipFile::CreateFromDirectory écrit des '\' dans les noms d'entrées sous
# .NET Framework, ce que unopkg refuse : on construit l'archive à la main
# avec des séparateurs POSIX.
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$stream  = [System.IO.File]::Open($oxt, [System.IO.FileMode]::CreateNew)
$archive = New-Object System.IO.Compression.ZipArchive(
    $stream, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $prefix = (Resolve-Path $srcDir).Path.TrimEnd('\') + '\'
    foreach ($file in Get-ChildItem -Path $srcDir -Recurse -File) {
        $entryName = $file.FullName.Substring($prefix.Length).Replace('\', '/')
        $entry = $archive.CreateEntry(
            $entryName, [System.IO.Compression.CompressionLevel]::Optimal)
        $entryStream = $entry.Open()
        $fileStream = [System.IO.File]::OpenRead($file.FullName)
        try { $fileStream.CopyTo($entryStream) }
        finally { $fileStream.Dispose(); $entryStream.Dispose() }
    }

    # La licence voyage avec le paquet : un .oxt se redistribue seul,
    # détaché du dépôt.
    $licensePath = Join-Path $root "LICENSE"
    if (Test-Path $licensePath) {
        $entry = $archive.CreateEntry(
            "LICENSE", [System.IO.Compression.CompressionLevel]::Optimal)
        $entryStream = $entry.Open()
        $fileStream = [System.IO.File]::OpenRead($licensePath)
        try { $fileStream.CopyTo($entryStream) }
        finally { $fileStream.Dispose(); $entryStream.Dispose() }
    } else {
        Write-Output "AVERTISSEMENT : LICENSE introuvable, paquet sans licence."
    }
}
finally {
    $archive.Dispose()
    $stream.Dispose()
}

$size = [Math]::Round((Get-Item $oxt).Length / 1KB, 1)
Write-Output "Paquet construit : $oxt ($size Ko)"

if ($PackageOnly) { return }

# ---------------------------------------------------------------- install
Assert-LibreOffice
Stop-SofficeIfRunning

$installArgs = @("add", "--force", $oxt)
if ($Shared) { $installArgs = @("add", "--force", "--shared", $oxt) }

& $unopkg @installArgs
if ($LASTEXITCODE -ne 0) { throw "unopkg a échoué (code $LASTEXITCODE)." }

Write-Output ""
Write-Output "Extension installée."
Write-Output "Lancez Writer : le deck « LibreCopilot » apparaît dans la barre du volet"
Write-Output "latéral, et le sous-menu « LibreCopilot » au clic droit."
