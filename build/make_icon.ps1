Add-Type -AssemblyName System.Drawing
$sizes = @(256,64,48,32,16)
$dir = "C:\Users\Adminstrator\Desktop\Project to backup fast\app\assets"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

function New-BackupBitmap([int]$size) {
    $bmp = New-Object System.Drawing.Bitmap($size, $size)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear([System.Drawing.Color]::Transparent)

    $pad = [Math]::Max(1, [int]($size * 0.06))
    $rect = New-Object System.Drawing.Rectangle($pad, $pad, ($size - 2*$pad), ($size - 2*$pad))
    $radius = [int]($size * 0.22)
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = $radius * 2
    $path.AddArc($rect.X, $rect.Y, $d, $d, 180, 90)
    $path.AddArc($rect.Right - $d, $rect.Y, $d, $d, 270, 90)
    $path.AddArc($rect.Right - $d, $rect.Bottom - $d, $d, $d, 0, 90)
    $path.AddArc($rect.X, $rect.Bottom - $d, $d, $d, 90, 90)
    $path.CloseFigure()

    $c1 = [System.Drawing.Color]::FromArgb(255, 37, 99, 235)
    $c2 = [System.Drawing.Color]::FromArgb(255, 14, 165, 233)
    $brush = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, $c1, $c2, 45)
    $g.FillPath($brush, $path)

    $penW = [Math]::Max(1, [int]($size * 0.06))
    $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(240,255,255,255), $penW)
    $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round

    $left = [int]($size * 0.24)
    $right = [int]($size * 0.76)
    $top = [int]($size * 0.38)
    $bottom = [int]($size * 0.74)
    $box = New-Object System.Drawing.Rectangle($left, $top, ($right-$left), ($bottom-$top))
    $g.DrawRectangle($pen, $box)

    $lidY = [int]($size * 0.34)
    $g.DrawLine($pen, $left, $lidY, $right, $lidY)
    $g.DrawLine($pen, [int]($size*0.42), $lidY, [int]($size*0.46), [int]($size*0.26))
    $g.DrawLine($pen, [int]($size*0.58), $lidY, [int]($size*0.54), [int]($size*0.26))
    $g.DrawLine($pen, [int]($size*0.46), [int]($size*0.26), [int]($size*0.54), [int]($size*0.26))

    $cx = [int]($size * 0.50)
    $ay1 = [int]($size * 0.46)
    $ay2 = [int]($size * 0.64)
    $g.DrawLine($pen, $cx, $ay1, $cx, $ay2)
    $ah = [int]($size * 0.08)
    $g.DrawLine($pen, $cx-$ah, $ay2-$ah, $cx, $ay2)
    $g.DrawLine($pen, $cx+$ah, $ay2-$ah, $cx, $ay2)

    $g.Dispose()
    return $bmp
}

foreach ($s in $sizes) {
    $bmp = New-BackupBitmap $s
    $png = Join-Path $dir "icon_${s}.png"
    $bmp.Save($png, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
}

$icoPath = Join-Path $dir "fastbackup.ico"
$stream = [System.IO.File]::Open($icoPath, [System.IO.FileMode]::Create)
$bw = New-Object System.IO.BinaryWriter($stream)
$images = @()
foreach ($s in $sizes) {
    $bmp = New-BackupBitmap $s
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $images += ,@($s, $ms.ToArray())
    $ms.Dispose()
    $bmp.Dispose()
}
$count = $images.Count
$bw.Write([UInt16]0)
$bw.Write([UInt16]1)
$bw.Write([UInt16]$count)
$offset = 6 + (16 * $count)
foreach ($img in $images) {
    $s = [int]$img[0]
    $data = [byte[]]$img[1]
    $w = if ($s -ge 256) { [byte]0 } else { [byte]$s }
    $h = if ($s -ge 256) { [byte]0 } else { [byte]$s }
    $bw.Write($w)
    $bw.Write($h)
    $bw.Write([byte]0)
    $bw.Write([byte]0)
    $bw.Write([UInt16]1)
    $bw.Write([UInt16]32)
    $bw.Write([UInt32]$data.Length)
    $bw.Write([UInt32]$offset)
    $offset += $data.Length
}
foreach ($img in $images) { $bw.Write([byte[]]$img[1]) }
$bw.Flush(); $bw.Dispose(); $stream.Dispose()
Write-Output "ICON_CREATED:$icoPath"
