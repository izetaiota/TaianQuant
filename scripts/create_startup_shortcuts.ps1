$startup = [System.Environment]::GetFolderPath('Startup')
$base = Split-Path -Parent $PSScriptRoot
$ws = New-Object -ComObject WScript.Shell

# Worker shortcut
$sc = $ws.CreateShortcut("$startup\TaianQuant-CeleryWorker.lnk")
$sc.TargetPath = "$base\scripts\start_celery_worker.bat"
$sc.WorkingDirectory = $base
$sc.WindowStyle = 7
$sc.Save()
Write-Host "Created: $startup\TaianQuant-CeleryWorker.lnk"

# Beat shortcut
$sc2 = $ws.CreateShortcut("$startup\TaianQuant-CeleryBeat.lnk")
$sc2.TargetPath = "$base\scripts\start_celery_beat.bat"
$sc2.WorkingDirectory = $base
$sc2.WindowStyle = 7
$sc2.Save()
Write-Host "Created: $startup\TaianQuant-CeleryBeat.lnk"
