# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Capture la fenêtre d'un processus donné (et elle seule) dans un PNG.
# Sert au test manuel de l'interface de l'extension.
#
# Utilise PrintWindow : la fenêtre est capturée même si une autre
# application la recouvre, et sans avoir à voler le premier plan.
param(
    [string]$Out = "$env:TEMP\lo_shot.png",
    [string]$Process = "soffice.bin",
    [int]$DelayMs = 800,
    [switch]$Screen          # repli : capture de l'écran à la place
)

Add-Type -AssemblyName System.Drawing

$sig = @"
using System;
using System.Drawing;
using System.Runtime.InteropServices;
public struct RECT { public int Left, Top, Right, Bottom; }
public class WinCap {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);

    // PW_RENDERFULLCONTENT (2) : indispensable pour les fenêtres
    // composées par le GPU, sinon l'image ressort noire.
    public static Bitmap Capture(IntPtr h, int w, int hgt) {
        Bitmap bmp = new Bitmap(w, hgt);
        using (Graphics g = Graphics.FromImage(bmp)) {
            IntPtr dc = g.GetHdc();
            PrintWindow(h, dc, 2);
            g.ReleaseHdc(dc);
        }
        return bmp;
    }
}
"@
if (-not ("WinCap" -as [type])) {
    Add-Type -TypeDefinition $sig -ReferencedAssemblies System.Drawing
}

$p = Get-Process -Name $Process -ErrorAction SilentlyContinue |
     Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $p) { throw "Fenêtre '$Process' introuvable." }

$h = $p.MainWindowHandle
[void][WinCap]::ShowWindow($h, 3)          # SW_MAXIMIZE
[void][WinCap]::SetForegroundWindow($h)
Start-Sleep -Milliseconds $DelayMs

$r = New-Object RECT
[void][WinCap]::GetWindowRect($h, [ref]$r)
$w   = $r.Right - $r.Left
$hgt = $r.Bottom - $r.Top
if ($w -le 0 -or $hgt -le 0) { throw "Dimensions de fenêtre invalides." }

if ($Screen) {
    $bmp = New-Object System.Drawing.Bitmap($w, $hgt)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($r.Left, $r.Top, 0, 0,
                      (New-Object System.Drawing.Size($w, $hgt)))
    $g.Dispose()
} else {
    $bmp = [WinCap]::Capture($h, $w, $hgt)
}

$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output $Out
