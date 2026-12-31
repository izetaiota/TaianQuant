$base = Split-Path -Parent $PSScriptRoot

# Celery Worker
$workerAction   = New-ScheduledTaskAction -Execute "$base\scripts\start_celery_worker.bat"
$workerTrigger  = New-ScheduledTaskTrigger -AtLogOn
$workerSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask `
    -TaskName "TaianQuant-CeleryWorker" `
    -Action $workerAction `
    -Trigger $workerTrigger `
    -Settings $workerSettings `
    -RunLevel Highest `
    -Force

# Celery Beat
$beatAction   = New-ScheduledTaskAction -Execute "$base\scripts\start_celery_beat.bat"
$beatTrigger  = New-ScheduledTaskTrigger -AtLogOn
$beatSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask `
    -TaskName "TaianQuant-CeleryBeat" `
    -Action $beatAction `
    -Trigger $beatTrigger `
    -Settings $beatSettings `
    -RunLevel Highest `
    -Force

Write-Host "Tasks registered successfully."
