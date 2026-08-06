# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Génère les icônes PNG de l'extension (étincelle « IA », fond transparent).
# Dépend uniquement de System.Drawing (Windows).

Add-Type -AssemblyName System.Drawing

$outDir = Join-Path $PSScriptRoot "..\src\icons"
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }

function New-SparklePath {
    param([single]$cx, [single]$cy, [single]$r, [single]$inner)
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $pts = New-Object System.Collections.Generic.List[System.Drawing.PointF]
    for ($i = 0; $i -lt 8; $i++) {
        $angle = [Math]::PI / 2 * ($i / 2.0) - [Math]::PI / 2
        $radius = if ($i % 2 -eq 0) { $r } else { $r * $inner }
        $x = $cx + [single]([Math]::Cos($angle) * $radius)
        $y = $cy + [single]([Math]::Sin($angle) * $radius)
        $pts.Add((New-Object System.Drawing.PointF($x, $y)))
    }
    $path.AddClosedCurve($pts.ToArray(), 0.15)
    return $path
}

function New-Icon {
    param([string]$name, [int]$size, [string]$hex)

    $bmp = New-Object System.Drawing.Bitmap($size, $size,
        [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear([System.Drawing.Color]::Transparent)

    $color = [System.Drawing.ColorTranslator]::FromHtml($hex)
    $brush = New-Object System.Drawing.SolidBrush($color)

    $big = New-SparklePath ([single]($size * 0.42)) ([single]($size * 0.45)) `
                           ([single]($size * 0.40)) ([single]0.26)
    $g.FillPath($brush, $big)

    if ($size -ge 20) {
        $faded = New-Object System.Drawing.SolidBrush(
            [System.Drawing.Color]::FromArgb(170, $color.R, $color.G, $color.B))
        $small = New-SparklePath ([single]($size * 0.78)) ([single]($size * 0.78)) `
                                 ([single]($size * 0.20)) ([single]0.26)
        $g.FillPath($faded, $small)
        $faded.Dispose()
    }

    $g.Dispose()
    $target = Join-Path $outDir "$name`_$size.png"
    $bmp.Save($target, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Output "  $target"
}

Write-Output "Icônes générées :"
foreach ($s in 16, 26, 42) { New-Icon -name "copilot" -size $s -hex "#6E56CF" }
foreach ($s in 16, 26)     { New-Icon -name "rewrite" -size $s -hex "#1A73E8" }
foreach ($s in 16, 26)     { New-Icon -name "fix"     -size $s -hex "#188038" }
