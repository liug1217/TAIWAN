# 打包給 Kaggle 分段烘焙用的資料集（上傳成 Kaggle Dataset）。
# 用法：powershell -File tools\kaggle_pack.ps1 [區名，預設 yuanshan]
# 輸出：kaggle_upload\<區>.zip（blend 已把外部貼圖全部打包進去）
param([string]$zone = "yuanshan")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
$stage = "$root\kaggle_upload\$zone"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force "$stage\game\world\$zone", "$stage\tools", "$stage\osm", "$stage\game\assets\roads\asphalt" | Out-Null

$blend = Get-ChildItem "game\world\$zone\*_world.blend" | Select-Object -First 1
$dst = "$stage\game\world\$zone\$($blend.Name)"
$py = "import bpy; bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=r'$dst', compress=True, copy=True)"
& $blender -b $blend.FullName --factory-startup --python-expr $py | Out-Null
if (-not (Test-Path $dst)) { throw "pack 失敗" }

Copy-Item "game\world\$zone\build_world.py" "$stage\game\world\$zone\"
Copy-Item "tools\export_world.py", "tools\bezier_road.py" "$stage\tools\"
Copy-Item "osm\${zone}_*.json" "$stage\osm\" -ErrorAction SilentlyContinue
Copy-Item -Recurse "game\assets\roads\asphalt\textures" "$stage\game\assets\roads\asphalt\"

$zip = "$root\kaggle_upload\$zone.zip"
if (Test-Path $zip) { Remove-Item $zip }
# 不用 Compress-Archive：PowerShell 5.1 寫的路徑是反斜線，Kaggle 會拒收 → 用 Python zipfile（正斜線）
$py = "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
& $py -c "import os,sys,zipfile; s,z=sys.argv[1],sys.argv[2]; f=zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED); [f.write(os.path.join(d,n), os.path.relpath(os.path.join(d,n), s).replace(os.sep,'/')) for d,_,ns in os.walk(s) for n in ns]; f.close()" $stage $zip
"OK $zip  $([math]::Round((Get-Item $zip).Length / 1MB)) MB"
