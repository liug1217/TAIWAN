# 招牌貼圖（照 refs/ 街景特寫畫）：輸出 signs/*.png，每 1 m = 240 px
# 執行：powershell -ExecutionPolicy Bypass -File lab\cq_west_row\make_signs.ps1（檔案需 UTF-8 BOM）
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot "signs"
New-Item -ItemType Directory -Force $out | Out-Null
$PX = 240
function New-Sign($w, $h) { $b = New-Object Drawing.Bitmap ([int]($w * $PX)), ([int]($h * $PX)); $g = [Drawing.Graphics]::FromImage($b); $g.SmoothingMode = "AntiAlias"; $g.TextRenderingHint = "AntiAliasGridFit"; return @($b, $g) }
function C($r, $g, $b) { [Drawing.Color]::FromArgb($r, $g, $b) }
function Br($c) { New-Object Drawing.SolidBrush $c }
function F($size, $style = "Bold", $fam = "Microsoft JhengHei") { New-Object Drawing.Font $fam, ([single]$size), ([Drawing.FontStyle]$style), ([Drawing.GraphicsUnit]::Pixel) }
function Text($g, $s, $font, $brush, $x, $y, $w, $h, $align = "Center") {
  $sf = New-Object Drawing.StringFormat; $sf.Alignment = $align; $sf.LineAlignment = "Center"
  $g.DrawString($s, $font, $brush, (New-Object Drawing.RectangleF $x, $y, $w, $h), $sf) }
function VText($g, $s, $font, $brush, $x, $y, $w, $h) {
  $n = $s.Length; for ($i = 0; $i -lt $n; $i++) { Text $g $s[$i] $font $brush $x ($y + $h * $i / $n) $w ($h / $n) } }
function Save($pair, $name) { $pair[0].Save((Join-Path $out $name), [Drawing.Imaging.ImageFormat]::Png); $pair[1].Dispose(); $pair[0].Dispose() }

# 1. 龍駿汽車橫招牌（4.25 × 1.3 m）：青綠底、淺邊、左邊橘色橢圓標、右邊白字
$p = New-Sign 4.25 1.3; $g = $p[1]; $W = $p[0].Width; $H = $p[0].Height
$g.Clear((C 80 190 150))
$g.FillRectangle((Br (C 160 214 190)), 0, 0, $W, 14); $g.FillRectangle((Br (C 160 214 190)), 0, $H - 14, $W, 14)
$g.FillRectangle((Br (C 90 165 140)), 0, [int]($H * 0.72), $W, [int]($H * 0.2))
$g.FillEllipse((Br (C 235 230 215)), 25, 40, 330, 190); $g.FillEllipse((Br (C 228 140 90)), 45, 60, 290, 150)
Text $g "MOL" (F 60 "Bold, Italic" "Arial") (Br (C 250 245 235)) 45 60 290 150
Text $g "龍駿汽車" (F 128) (Br (C 255 255 255)) 360 10 ($W - 380) ($H * 0.65)
Text $g "輪胎/定位/鋁圈/保養/底盤維修 2593-1899" (F 38) (Br (C 255 255 255)) 360 ($H * 0.70) ($W - 380) ($H * 0.24)
Save $p "L_Sign.png"

# 2. 龍駿立柱招牌（0.6 × 3.0 m）：青綠底、白色直排字，頂上小橘標
foreach ($s in @(@("L_PostSignL.png", "四輪定位"), @("L_PostSignR.png", "輪胎鋁圈"))) {
  $p = New-Sign 0.6 3.0; $g = $p[1]; $W = $p[0].Width; $H = $p[0].Height
  $g.Clear((C 80 190 150)); $g.FillRectangle((Br (C 160 214 190)), 0, 0, 10, $H); $g.FillRectangle((Br (C 160 214 190)), $W - 10, 0, 10, $H)
  $g.FillEllipse((Br (C 228 140 90)), 20, 30, $W - 40, 70)
  VText $g $s[1] (F 105) (Br (C 255 255 255)) 0 150 $W ($H - 200)
  Save $p $s[0] }

# 3. Shih Hsin 橫招牌（4.17 × 1.0 m）：淺黃底、藍色斜體英文、下方藍條白字
$p = New-Sign 4.17 1.0; $g = $p[1]; $W = $p[0].Width; $H = $p[0].Height
$g.Clear((C 236 226 160))
$g.FillRectangle((Br (C 40 70 150)), 0, [int]($H * 0.80), $W, [int]($H * 0.2))
Text $g "Shih Hsin" (F 105 "Bold, Italic" "Times New Roman") (Br (C 30 60 140)) 0 5 $W ($H * 0.45)
Text $g "Science, Math, Language Tutorial" (F 46 "Bold" "Times New Roman") (Br (C 30 60 140)) 0 ($H * 0.47) $W ($H * 0.3)
Save $p "S_SignBoard.png"

# 4. Shih Hsin 直立招牌（0.85 × 4.7 m）：黃底藍字直排，底下藍條電話
$p = New-Sign 0.85 4.7; $g = $p[1]; $W = $p[0].Width; $H = $p[0].Height
$g.Clear((C 236 222 120))
$g.FillRectangle((Br (C 40 70 150)), 0, [int]($H * 0.88), $W, [int]($H * 0.12))
VText $g "世新文理短期補習班" (F 112) (Br (C 30 60 140)) 0 30 $W ($H * 0.84)
Text $g "2598-2757" (F 34) (Br (C 255 255 255)) 0 ($H * 0.88) $W ($H * 0.12)
Save $p "S_VertSign.png"

# 5. 大展當鋪招牌（9.45 × 0.8 m）：淺灰藍漸層、左邊 D 標、右段深藍大字
$p = New-Sign 9.45 0.8; $g = $p[1]; $W = $p[0].Width; $H = $p[0].Height
$lg = New-Object Drawing.Drawing2D.LinearGradientBrush (New-Object Drawing.Point 0, 0), (New-Object Drawing.Point 0, $H), (C 225 228 236), (C 170 176 192)
$g.FillRectangle($lg, 0, 0, $W, $H)
$x0 = [int]($W * 0.55)
Text $g "D" (F 150 "Bold" "Arial") (Br (C 30 40 90)) $x0 0 170 $H
Text $g "大展當鋪" (F 150) (Br (C 30 40 90)) ($x0 + 170) 0 ($W - $x0 - 190) ($H * 0.78)
Save $p "P_Sign.png"
"signs ok"
