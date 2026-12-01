<#
.SYNOPSIS
    Control the dashboard daemon that runs as a Windows scheduled task.

.DESCRIPTION
    The daemon is started at logon by the "USB Dashboard" scheduled task (registered
    with `python -m usb_dashboard.autostart install`). This script starts, stops and
    restarts it, shows its state and its log, and registers or removes the task. It
    needs no administrator rights: the task belongs to the current user.

    Run it from anywhere:

        .\tools\usb_dashboard.ps1 status
        .\tools\usb_dashboard.ps1 restart
        .\tools\usb_dashboard.ps1 logs -Follow

.PARAMETER Action
    status     State of the task, the process, the screen and the last log lines (default).
    start      Start the daemon, unless it is already running.
    stop       Stop the daemon, including a copy that is left behind or was started by hand.
    restart    Stop, then start: what to do after changing the configuration.
    logs       Show the end of the log. -Lines sets how many, -Follow keeps watching.
    install    Register the scheduled task (it then starts at each logon). Extra
               arguments for the daemon can follow, for example: install --brightness 80
    uninstall  Remove the scheduled task. A running daemon is not stopped.
    editor     Open the graphical editor (it runs on its own; the daemon is not touched).
               -Config picks the configuration file to edit, for example:
               editor -Config config.local.xml
    help       Show this text.

.PARAMETER Lines
    How many log lines to show (default 20).

.PARAMETER Follow
    With "logs": keep printing new lines as they are written (Ctrl+C to stop).

.PARAMETER Config
    With "editor": the configuration file to open (default: the editor's own default).

.PARAMETER Python
    The Python interpreter used by install and uninstall (default: python).
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('status', 'start', 'stop', 'restart', 'logs', 'install', 'uninstall', 'editor', 'help')]
    [string]$Action = 'status',

    [int]$Lines = 20,

    [switch]$Follow,

    [string]$Python = 'python',

    [string]$Config = '',

    # Whatever follows the action is passed on to the daemon by "install".
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$DaemonArguments = @()
)

# Stop at the first error instead of carrying on with a half-done job.
$ErrorActionPreference = 'Stop'

# These two must match usb_dashboard/autostart.py (TASK_NAME and default_log_path):
# the script controls the task that module registers and reads the log it writes.
$TaskName = 'USB Dashboard'
$LogFile = Join-Path $env:LOCALAPPDATA 'usb-dashboard\daemon.log'
# The project folder: tools\ is one level below it.
$ProjectRoot = Split-Path -Parent $PSScriptRoot

# How long to wait for the daemon to appear or disappear, in seconds.
$WaitSeconds = 15


function Get-DaemonTask {
    # The scheduled task, or $null when it is not registered.
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
}

function Get-DaemonProcess {
    # The running daemon processes. They are recognised by their command line, so that
    # the editor, the tests or any other Python program are never touched. Both python
    # and pythonw are searched: the task uses pythonw (no window), a hand-made run uses
    # python.
    Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" |
        Where-Object { $_.CommandLine -match 'usb_dashboard\.daemon' }
}

function Wait-Until {
    # Wait until a script block returns $true, for at most $WaitSeconds; return the result.
    param([scriptblock]$Condition)
    $deadline = (Get-Date).AddSeconds($WaitSeconds)
    while ((Get-Date) -lt $deadline) {
        if (& $Condition) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return [bool](& $Condition)
}

function Stop-Daemon {
    # Ask the task to stop, then make sure no daemon process is left. Stopping the task
    # does not always end the python process it started, and a daemon started by hand is
    # not the task's at all; both would keep the screen's port busy.
    if (Get-DaemonTask) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    }
    Get-DaemonProcess | ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    if (-not (Wait-Until { -not (Get-DaemonProcess) })) {
        throw 'The daemon did not stop.'
    }
    Write-Output 'Stopped.'
}

function Start-Daemon {
    if (-not (Get-DaemonTask)) {
        throw "The task '$TaskName' is not registered. Run: .\tools\usb_dashboard.ps1 install"
    }
    if (Get-DaemonProcess) {
        Write-Output 'Already running.'
        return
    }
    Start-ScheduledTask -TaskName $TaskName
    if (-not (Wait-Until { [bool](Get-DaemonProcess) })) {
        throw "The daemon did not start. See the log: .\tools\usb_dashboard.ps1 logs"
    }
    Write-Output 'Started.'
}

function Show-Status {
    $task = Get-DaemonTask
    if ($task) {
        $info = Get-ScheduledTaskInfo -TaskName $TaskName
        Write-Output ("Task:     {0} ({1}), last run {2}" -f $TaskName, $task.State, $info.LastRunTime)
    } else {
        Write-Output "Task:     not registered (run: .\tools\usb_dashboard.ps1 install)"
    }

    $processes = @(Get-DaemonProcess)
    if ($processes.Count -eq 0) {
        Write-Output 'Process:  not running'
    }
    foreach ($process in $processes) {
        $started = (Get-Process -Id $process.ProcessId -ErrorAction SilentlyContinue).StartTime
        Write-Output ("Process:  {0} (pid {1}), running since {2}" -f $process.Name, $process.ProcessId, $started)
    }
    if ($processes.Count -gt 1) {
        # Only one program can hold the screen's port and the keyboard shortcuts.
        Write-Warning 'More than one daemon is running: only one can use the screen. Use: restart'
    }

    if (Test-Path $LogFile) {
        # What the screen is doing: the daemon logs "screen connected" or "screen
        # unavailable" at each change. Only lines written since the daemon last started
        # count: an older "connected" would wrongly describe a daemon that has just
        # restarted and not reached the screen yet.
        $recent = @(Get-Content -Path $LogFile -Tail 200)
        $lastStart = ($recent | Select-String -Pattern 'dashboard starting' | Select-Object -Last 1)
        $sinceStart = if ($lastStart) { $recent[($lastStart.LineNumber - 1)..($recent.Count - 1)] } else { $recent }
        $screen = $sinceStart | Where-Object { $_ -match 'screen (connected|unavailable)' } | Select-Object -Last 1
        if ($screen) {
            Write-Output ("Screen:   {0}" -f $screen)
        } elseif ($processes.Count -gt 0) {
            Write-Output 'Screen:   not reached yet (the daemon has just started)'
        }
        Write-Output "Log:      $LogFile"
        Get-Content -Path $LogFile -Tail 3 | ForEach-Object { Write-Output "          $_" }
    } else {
        Write-Output "Log:      none yet ($LogFile)"
    }
}

function Show-Log {
    if (-not (Test-Path $LogFile)) {
        throw "There is no log yet: $LogFile"
    }
    if ($Follow) {
        Get-Content -Path $LogFile -Tail $Lines -Wait
    } else {
        Get-Content -Path $LogFile -Tail $Lines
    }
}

function Invoke-Autostart {
    # install and uninstall are done by the Python module that knows how to describe the
    # task; the script only runs it from the project folder, where the package is found.
    param([string]$Command, [string[]]$Extra = @())
    Push-Location $ProjectRoot
    try {
        & $Python -m usb_dashboard.autostart $Command @Extra
        if ($LASTEXITCODE -ne 0) { throw "autostart $Command failed (exit code $LASTEXITCODE)." }
    } finally {
        Pop-Location
    }
}

function Open-Editor {
    # The editor is a window of its own, so it is started detached and this script
    # returns at once. pythonw is preferred (no console window stays open behind the
    # editor); plain python is the fallback when it is not next to the interpreter.
    $interpreter = Get-Command $Python -ErrorAction Stop
    $windowed = Join-Path (Split-Path -Parent $interpreter.Source) 'pythonw.exe'
    if (-not (Test-Path $windowed)) { $windowed = $interpreter.Source }
    # Run from the project folder, where the package and config.xml are found.
    $editorArguments = @('-m', 'usb_dashboard.editor')
    if ($Config) {
        # The editor runs from the project folder, so a relative path is resolved here,
        # against where the user is, before the folder changes. The path is quoted
        # because Start-Process joins the arguments without quoting them.
        $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Config)
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "The configuration file does not exist: $path"
        }
        $editorArguments += @('--config', "`"$path`"")
    }
    Start-Process -FilePath $windowed -ArgumentList $editorArguments `
        -WorkingDirectory $ProjectRoot
    Write-Output 'Editor opened.'
}

try {
    switch ($Action) {
        'status'    { Show-Status }
        'start'     { Start-Daemon }
        'stop'      { Stop-Daemon }
        'restart'   { Stop-Daemon; Start-Daemon }
        'logs'      { Show-Log }
        'install'   { Invoke-Autostart 'install' $DaemonArguments }
        'uninstall' { Invoke-Autostart 'uninstall' }
        'editor'    { Open-Editor }
        'help'      { Get-Help $PSCommandPath -Detailed }
    }
} catch {
    # A short message and a failing exit status, rather than a wall of red text: this
    # script is also meant to be called from other scripts.
    Write-Error $_.Exception.Message -ErrorAction Continue
    exit 1
}
