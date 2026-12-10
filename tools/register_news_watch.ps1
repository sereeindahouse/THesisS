<#
.SYNOPSIS
Registers the Windows Task Scheduler task "THesisS school news watch": every day at 09:00 it runs
tools/watch_school_news.py with the project's .venv Python, as the current user, only while that
user is logged on, without administrator rights.

.DESCRIPTION
The watcher reads nmct.edu.mn /news and /events, saves new items under runtime/school-news/,
appends to "reports/<school news>.md" and adds open audit items to CORE/workboard.json. It never
publishes an answer and sends nothing anywhere. If the computer was off at 09:00, the task runs at
the next chance (StartWhenAvailable). pythonw.exe (the same .venv, no console window) is used when
it exists.

Task Scheduler "Last Run Result": 0 = nothing new, 0xA (10) = new items recorded,
0x2 = the site could not be read or its list layout changed.

.PARAMETER Time
Daily start time, default 09:00.

.PARAMETER Unregister
Remove the task instead of registering it.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\register_news_watch.ps1 -WhatIf
powershell -ExecutionPolicy Bypass -File tools\register_news_watch.ps1
powershell -ExecutionPolicy Bypass -File tools\register_news_watch.ps1 -Unregister
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidatePattern('^\d{2}:\d{2}$')]
    [string]$Time = '09:00',
    [switch]$Unregister
)

$ErrorActionPreference = 'Stop'
$TaskName = 'THesisS school news watch'
$Root = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $Root 'tools\watch_school_news.py'
$Python = Join-Path $Root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = Join-Path $Root '.venv\Scripts\python.exe'
}

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        if ($PSCmdlet.ShouldProcess($TaskName, 'Unregister scheduled task')) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed: $TaskName"
        }
    } else {
        Write-Output "Not registered: $TaskName"
    }
    return
}

foreach ($path in @($Python, $Script)) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Missing file: $path" }
}

$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $Python -Argument ('-X utf8 "{0}"' -f $Script) -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# Interactive = only when this user is logged on; Limited = no administrator rights; no password stored.
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
$task = New-ScheduledTask -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'THesisS: read nmct.edu.mn news and events daily; record new items for a person to check. Never publishes or sends anything.'

if ($PSCmdlet.ShouldProcess("$TaskName (daily $Time, $user, $Python)", 'Register scheduled task')) {
    Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Output "Registered: $TaskName"
    Write-Output "Runs: $Python -X utf8 `"$Script`""
    Write-Output "Next run: $($info.NextRunTime)"
}
