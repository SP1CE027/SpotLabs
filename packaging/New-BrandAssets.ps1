param([Parameter(Mandatory)][string]$Output)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$null = New-Item -ItemType Directory -Path $Output -Force
$ink = [Drawing.Color]::FromArgb(18,28,44)
$cream = [Drawing.Color]::FromArgb(250,240,201)
$mint = [Drawing.Color]::FromArgb(130,218,183)
$creamBrush = [Drawing.SolidBrush]::new($cream)
$mintBrush = [Drawing.SolidBrush]::new($mint)

function Draw-Mark($Graphics, [single]$X, [single]$Y, [single]$Size) {
    $state = $Graphics.Save()
    $Graphics.TranslateTransform($X, $Y)
    $Graphics.ScaleTransform($Size / 128, $Size / 128)
    $outline = [Drawing.Pen]::new($cream, 7)
    $wave = [Drawing.Pen]::new($mint, 5)
    foreach ($pen in $outline, $wave) {
        $pen.LineJoin = [Drawing.Drawing2D.LineJoin]::Round
        $pen.StartCap = $pen.EndCap = [Drawing.Drawing2D.LineCap]::Round
    }
    $Graphics.DrawLine($outline, 49, 28, 79, 28)
    $Graphics.DrawLines($outline, [Drawing.Point[]]@(
        [Drawing.Point]::new(55,28),[Drawing.Point]::new(55,54),[Drawing.Point]::new(31,93),
        [Drawing.Point]::new(36,101),[Drawing.Point]::new(92,101),[Drawing.Point]::new(97,93),
        [Drawing.Point]::new(73,54),[Drawing.Point]::new(73,28)))
    $Graphics.DrawLines($wave, [Drawing.Point[]]@(
        [Drawing.Point]::new(40,82),[Drawing.Point]::new(50,82),[Drawing.Point]::new(56,70),
        [Drawing.Point]::new(64,90),[Drawing.Point]::new(72,75),[Drawing.Point]::new(77,82),[Drawing.Point]::new(88,82)))
    $outline.Dispose()
    $wave.Dispose()
    $Graphics.Restore($state)
}

function Save-Graphic([string]$Name, [int]$Width, [int]$Height, [scriptblock]$Draw) {
    $bitmap = [Drawing.Bitmap]::new($Width, $Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    try {
        & $Draw $graphics $Width $Height
        $format = if ($Name.EndsWith('.bmp')) { [Drawing.Imaging.ImageFormat]::Bmp } else { [Drawing.Imaging.ImageFormat]::Png }
        $bitmap.Save((Join-Path $Output $Name), $format)
    } finally { $graphics.Dispose(); $bitmap.Dispose() }
}

Save-Graphic 'spotlabs.png' 128 128 { param($g) Draw-Mark $g 0 0 128 }
Save-Graphic 'header.bmp' 55 55 { param($g) $g.Clear($ink); Draw-Mark $g 1 1 53 }
Save-Graphic 'wizard.bmp' 164 314 {
    param($g)
    $g.Clear($ink)
    Draw-Mark $g 22 57 120
    $font = [Drawing.Font]::new('Segoe UI', 20, [Drawing.FontStyle]::Bold)
    $g.DrawString('SpotLabs', $font, $creamBrush, 26, 177)
    $font.Dispose()
}
Save-Graphic 'banner.png' 1280 380 {
    param($g)
    $g.Clear($ink)
    $random = [Random]::new(74)
    for ($n=0; $n -lt 96; $n++) {
        $g.FillEllipse($mintBrush, $random.Next(1280), $random.Next(380), 1.2, 1.2)
    }
    Draw-Mark $g 80 74 220
    $title = [Drawing.Font]::new('Segoe UI', 60, [Drawing.FontStyle]::Bold)
    $line = [Drawing.Font]::new('Segoe UI', 24)
    $g.DrawString('SpotLabs', $title, $creamBrush, 334, 102)
    $g.DrawString('Beyond streaming.', $line, $mintBrush, 340, 214)
    $title.Dispose()
    $line.Dispose()
}

$png = [IO.File]::ReadAllBytes((Join-Path $Output 'spotlabs.png'))
$writer = [IO.BinaryWriter]::new([IO.File]::Create((Join-Path $Output 'spotlabs.ico')))
try {
    $writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]1)
    $writer.Write([byte]128); $writer.Write([byte]128); $writer.Write([uint16]0)
    $writer.Write([uint16]1); $writer.Write([uint16]32)
    $writer.Write([int]$png.Length); $writer.Write([int]22); $writer.Write($png)
} finally { $writer.Dispose() }
$creamBrush.Dispose()
$mintBrush.Dispose()
