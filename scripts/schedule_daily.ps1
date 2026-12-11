# Registers a Windows scheduled task that runs the daily official-website update once a day.
# Runs as the current user only while you are logged on (no password stored). If the laptop is off at
# the set time, it runs as soon as possible afterwards; the job itself never runs twice in one day.
#
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_daily.ps1            # every day at 07:00
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_daily.ps1 -At 21:30
#   Unregister-ScheduledTask -TaskName "Compliance bot daily update" -Confirm:$false   # remove it
param([string]$At = "07:00")

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\pythonw.exe"  # no console window; output goes to data\logs
if (-not (Test-Path $python)) { throw "Python venv not found at $python" }

$action = New-ScheduledTaskAction -Execute $python -Argument "-m app.web.daily" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "Compliance bot daily update" -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force `
    -Description "Re-crawls official GST/Income Tax/EPFO pages and queues new notifications and due-date changes for review." | Out-Null
Get-ScheduledTask -TaskName "Compliance bot daily update" | Select-Object TaskName, State
Write-Host "Next run:" (Get-ScheduledTaskInfo -TaskName "Compliance bot daily update").NextRunTime
