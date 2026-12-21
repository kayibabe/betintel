@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem  QwantEj Intelligence - stop the local system.
rem  Closes the console windows start.bat opened (and any earlier leftover one),
rem  terminates the server process trees, and confirms the ports are free.
rem ---------------------------------------------------------------------------

set "APP_DIR=%~dp0"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"

echo ============================================
echo   QwantEj Intelligence - stopping
echo ============================================
echo.

rem --- 1. Console windows ---------------------------------------------------
rem `taskkill /FI "WINDOWTITLE eq ..."` is unreliable with spaces and cannot
rem close a console whose server child already exited, so match on both the
rem window title and the command line, then kill the whole process tree.
echo [1/4] Closing the server console windows...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$self = $PID; $byCmd = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and $_.CommandLine -and ($_.CommandLine -like '*title QwantEj Backend*' -or $_.CommandLine -like '*title QwantEj Frontend*') } | Select-Object -ExpandProperty ProcessId); $byTitle = @(Get-Process cmd -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'QwantEj*' } | Select-Object -ExpandProperty Id); $unique = @($byCmd + $byTitle) | Where-Object { $_ -and $_ -ne $self } | Sort-Object -Unique; if ($unique) { foreach ($procId in $unique) { taskkill /PID $procId /T /F 2>$null | Out-Null }; Write-Host ('      Closed console process ID(s): ' + ($unique -join ', ')) } else { Write-Host '      No console window found.' }"

rem --- 2. Server processes --------------------------------------------------
echo [2/4] Stopping server processes on ports %BACKEND_PORT% and %FRONTEND_PORT%...
rem The socket owner reported for an inherited handle can be a reloader that has
rem already exited, so collect the port owners plus every descendant process of
rem them (uvicorn --reload and npm spawn children) and kill the trees.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dir = $env:APP_DIR.TrimEnd('\'); $ports = @([int]$env:BACKEND_PORT, [int]$env:FRONTEND_PORT); $self = $PID; $all = @(Get-CimInstance Win32_Process); $roots = New-Object System.Collections.Generic.HashSet[int]; foreach ($port in $ports) { foreach ($p in @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) { [void]$roots.Add([int]$p.OwningProcess) } }; $all | Where-Object { $_.ProcessId -ne $self -and $_.Name -notin @('powershell.exe','pwsh.exe','cmd.exe') -and $_.CommandLine -and (($_.Name -match '^python' -and $_.CommandLine -like '*app.main*') -or ($_.CommandLine.Contains($dir) -and $_.CommandLine -match 'vite|run dev')) } | ForEach-Object { [void]$roots.Add([int]$_.ProcessId) }; $tree = New-Object System.Collections.Generic.HashSet[int]; foreach ($r in $roots) { [void]$tree.Add($r) }; $changed = $true; while ($changed) { $changed = $false; foreach ($p in $all) { if ($tree.Contains([int]$p.ParentProcessId) -and -not $tree.Contains([int]$p.ProcessId)) { [void]$tree.Add([int]$p.ProcessId); $changed = $true } } }; $kill = @($tree | Where-Object { $_ -gt 4 } | Sort-Object -Unique); if ($kill) { foreach ($procId in $kill) { taskkill /PID $procId /T /F 2>$null | Out-Null }; Write-Host ('      Stopped process ID(s): ' + ($kill -join ', ')) } else { Write-Host '      Nothing was running.' }"
if errorlevel 1 echo       [WARN] Some processes could not be stopped.

rem --- 3. Leftover console sweep -------------------------------------------
rem A console can linger with an idle prompt after its server died; take a
rem second pass once the process tree above has been torn down.
echo [3/4] Sweeping any remaining server consoles...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$self = $PID; $left = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and $_.ProcessId -ne $self -and $_.CommandLine -and ($_.CommandLine -like '*title QwantEj Backend*' -or $_.CommandLine -like '*title QwantEj Frontend*') } | Select-Object -ExpandProperty ProcessId); if ($left) { foreach ($procId in $left) { taskkill /PID $procId /T /F 2>$null | Out-Null }; Write-Host ('      Closed leftover console(s): ' + ($left -join ', ')) } else { Write-Host '      None left open.' }"

rem --- 4. Verify ------------------------------------------------------------
echo [4/4] Checking ports %BACKEND_PORT% and %FRONTEND_PORT%...
ping -n 3 127.0.0.1 >nul
powershell -NoProfile -Command "$busy = @(); foreach ($port in @(%BACKEND_PORT%, %FRONTEND_PORT%)) { if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { $busy += $port } }; if ($busy) { Write-Host ('      [WARN] Port(s) still in use: ' + ($busy -join ', ')); exit 1 } else { Write-Host '      Ports are free.'; exit 0 }"
echo.
echo QwantEj Intelligence is stopped.
ping -n 4 127.0.0.1 >nul
exit /b 0
