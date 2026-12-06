# 下載 Poly Haven（CC0）植物模型 glTF 2k 到本機快取（檔案太大不進 git）
# 用法：powershell -File tools\fetch_polyhaven.ps1
param([string]$Dest = "$env:USERPROFILE\Documents\polyhaven_cache")
$assets = "island_tree_01","island_tree_02","island_tree_03","shrub_01","shrub_03","shrub_04","fern_02"
$ua = "osm-world-builder/1.0"
foreach ($a in $assets) {
    $f = Invoke-RestMethod -Uri "https://api.polyhaven.com/files/$a" -UserAgent $ua
    $g = $f.gltf.'2k'.gltf
    $dir = Join-Path $Dest $a
    New-Item -ItemType Directory -Force $dir | Out-Null
    $list = @(@{ url = $g.url; rel = Split-Path $g.url -Leaf; size = $g.size })
    foreach ($p in $g.include.PSObject.Properties) { $list += @{ url = $p.Value.url; rel = $p.Name; size = $p.Value.size } }
    foreach ($it in $list) {
        $out = Join-Path $dir $it.rel
        if ((Test-Path $out) -and (Get-Item $out).Length -eq $it.size) { continue }
        New-Item -ItemType Directory -Force (Split-Path $out) | Out-Null
        Invoke-WebRequest -Uri $it.url -OutFile $out -UserAgent $ua -UseBasicParsing
    }
    "$a done"
}
