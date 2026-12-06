# 高架混凝土顏色比對：街景 vs 我們的算圖，同一塊區域的平均 sRGB
# 用法：powershell -File lab\xiwu_viaduct\measure.ps1 <tag>
param([string]$Tag = "m1")
Add-Type -AssemblyName System.Drawing
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$refs = Join-Path $here "..\..\game\world\yuanshan\refs\spot01"
# 區域：(名稱, 檔名前綴, 街景檔, x0, y0, x1, y1)（800x600 座標）
$regions = @(
    @("南線腹板(右看)", "2", "2_右邊_h200.jpg", 300, 150, 500, 195),
    @("南線翼板端面(右看)", "2", "2_右邊_h200.jpg", 300, 108, 500, 122),
    @("北線腹板(左看)", "4", "4_左邊_h20.jpg", 250, 170, 450, 215),
    @("北墩A附近腹板", "9", "9_北墩A特寫_h345_y50.jpg", 450, 200, 650, 260),
    @("主線路面", "2", "2_右邊_h200.jpg", 300, 450, 500, 500)
)
function Get-Mean($path, $x0, $y0, $x1, $y1) {
    $bmp = [System.Drawing.Bitmap]::FromFile($path)
    $r = 0; $g = 0; $b = 0; $n = 0
    for ($y = $y0; $y -lt $y1; $y += 2) { for ($x = $x0; $x -lt $x1; $x += 2) {
        $c = $bmp.GetPixel($x, $y); $r += $c.R; $g += $c.G; $b += $c.B; $n++ } }
    $bmp.Dispose()
    return "{0,3:N0} {1,3:N0} {2,3:N0}" -f ($r / $n), ($g / $n), ($b / $n)
}
foreach ($rg in $regions) {
    $ours = Get-ChildItem (Join-Path $here "compare") -Filter "${Tag}_ours_$($rg[1])_*.png" | Select-Object -First 1
    $a = Get-Mean (Join-Path $refs $rg[2]) $rg[3] $rg[4] $rg[5] $rg[6]
    $o = if ($ours) { Get-Mean $ours.FullName $rg[3] $rg[4] $rg[5] $rg[6] } else { "無" }
    "{0,-14} 街景 {1}   我們 {2}" -f $rg[0], $a, $o
}
