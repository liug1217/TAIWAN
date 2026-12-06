# Run a Blender Python script headless.
# Usage: powershell -File tools\blender_run.ps1 <script.py> [extra args passed after --]
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
if (-not (Test-Path $blender)) { throw "Blender not found at $blender" }
$scriptPath = (Resolve-Path $Script).Path
$argsList = @("-b", "--factory-startup", "--python-exit-code", "1", "-P", $scriptPath)
if ($Rest) { $argsList += "--"; $argsList += $Rest }
& $blender @argsList
exit $LASTEXITCODE
