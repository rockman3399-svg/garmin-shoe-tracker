param(
    [string]$TaskName = "GarminShoeDailyJob",
    [string]$TriggerTime = "08:30"
)

$ProjectDir = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $PythonExe = $VenvPython
} else {
    $PythonExe = "python"
}

$ScriptPath = Join-Path $ProjectDir "daily_job.py"
$ActionCmd = "`"$PythonExe`" `"$ScriptPath`""

Write-Host "Registering Windows Scheduled Task '$TaskName' daily at $TriggerTime..."
Write-Host "Command: $ActionCmd"

schtasks /Create /SC DAILY /TN $TaskName /TR $ActionCmd /ST $TriggerTime /F

if ($LASTEXITCODE -eq 0) {
    Write-Host "Successfully registered task '$TaskName'."
} else {
    Write-Error "Failed to register task '$TaskName'. Try running PowerShell as Administrator."
}
