# Registers a Windows scheduled task that runs the daily official-website update once a day.
# Runs as the current user only while you are logged on (no password stored). Two triggers:
#   - every day at the set time (if the laptop was off or asleep then, it runs as soon as it is back on)
#   - 10 minutes after you log in (gives Wi-Fi time to connect)
# The job itself runs at most once a day, and a day with no internet is retried at the next trigger.
#
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_daily.ps1            # every day at 07:00
#   powershell -ExecutionPolicy Bypass -File scripts\schedule_daily.ps1 -At 21:30
#   Unregister-ScheduledTask -TaskName "Compliance bot daily update" -Confirm:$false   # remove it
param([string]$At = "07:00")

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\pythonw.exe"  # no console window; output goes to data\logs
if (-not (Test-Path $python)) { throw "Python venv not found at $python" }

$action = New-ScheduledTaskAction -Execute $python -Argument "-m app.web.daily" -WorkingDirectory $repo
$daily = New-ScheduledTaskTrigger -Daily -At $At
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$logon.Delay = "PT10M"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "Compliance bot daily update" -Action $action -Trigger @($daily, $logon) `
    -Settings $settings -Principal $principal -Force `
    -Description "Re-crawls official GST/Income Tax/EPFO pages and queues new notifications and due-date changes for review." | Out-Null
Get-ScheduledTask -TaskName "Compliance bot daily update" | Select-Object TaskName, State
Write-Host "Next run:" (Get-ScheduledTaskInfo -TaskName "Compliance bot daily update").NextRunTime
