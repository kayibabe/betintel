@echo off
setlocal EnableExtensions
title QwantEj Launcher
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem  QwantEj Intelligence - start the local system and open it in the browser.
rem  The FastAPI backend and the Vite frontend each run in their own console
rem  window, so this launcher can exit once they are up.
rem ---------------------------------------------------------------------------

set "APP_DIR=%~dp0"
set "BACKEND_DIR=%~dp0backend"
set "FRONTEND_DIR=%~dp0frontend"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"
set "APP_URL=http://localhost:%FRONTEND_PORT%"
set "HEALTH_URL=http://127.0.0.1:%BACKEND_PORT%/api/health"
set "PYTHON=%BACKEND_DIR%\.venv\Scripts\python.exe"

echo ============================================
echo   QwantEj Intelligence - starting
echo ============================================
echo.

rem --- 0. Prerequisites ------------------------------------------------------
where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python was not found on PATH.
  echo         Install Python 3.11 or newer and run this file again.
  echo.
  pause
  exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
  echo [ERROR] npm was not found on PATH.
  echo         Install Node.js 20 or newer and run this file again.
  echo.
  pause
  exit /b 1
)

rem --- 1. Backend dependencies ----------------------------------------------
echo [1/4] Checking the backend environment...
set "INSTALL_DEPS="
if not exist "%PYTHON%" (
  echo       Creating the virtual environment ^(first run^)...
  python -m venv "%BACKEND_DIR%\.venv"
  if errorlevel 1 goto :venv_error
  set "INSTALL_DEPS=1"
) else (
  "%PYTHON%" -c "import fastapi, uvicorn" >nul 2>&1
  if errorlevel 1 set "INSTALL_DEPS=1"
)

if defined INSTALL_DEPS (
  echo       Installing dependencies ^(this may take a while^)...
  "%PYTHON%" -m pip install --upgrade pip >nul 2>&1
  "%PYTHON%" -m pip install -r "%BACKEND_DIR%\requirements.txt"
  if errorlevel 1 goto :pip_error
) else (
  echo       Already installed.
)

rem --- 2. Frontend dependencies ---------------------------------------------
echo [2/4] Checking the frontend dependencies...
if not exist "%FRONTEND_DIR%\node_modules" (
  echo       Installing dependencies ^(first run, this may take a while^)...
  pushd "%FRONTEND_DIR%"
  call npm install
  if errorlevel 1 (
    popd
    goto :npm_error
  )
  popd
) else (
  echo       Already installed.
)

rem --- 3. Configuration -----------------------------------------------------
if not exist "%BACKEND_DIR%\.env" (
  if exist "%BACKEND_DIR%\.env.example" (
    copy "%BACKEND_DIR%\.env.example" "%BACKEND_DIR%\.env" >nul
    echo [WARN] Created backend\.env from .env.example - add your API key there.
  )
)

set "API_KEY="
if exist "%BACKEND_DIR%\.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%BACKEND_DIR%\.env") do (
    if /i "%%A"=="API_FOOTBALL_KEY" set "API_KEY=%%~B"
  )
)
if "%API_KEY%"=="" (
  echo [WARN] API_FOOTBALL_KEY is not set in backend\.env.
  echo        Live odds stay unavailable until you add it - demo mode still works.
  echo.
)

rem --- 4. Servers -----------------------------------------------------------
call :is_running %BACKEND_PORT%
if not errorlevel 1 (
  echo [3/4] Backend already running on port %BACKEND_PORT%.
  goto :start_frontend
)

echo [3/4] Starting the backend in a separate console window...
powershell -NoProfile -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/k','title QwantEj Backend && .venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port %BACKEND_PORT%' -WorkingDirectory '%BACKEND_DIR%'"

:start_frontend
call :is_running %FRONTEND_PORT%
if not errorlevel 1 (
  echo [3/4] Frontend already running on port %FRONTEND_PORT%.
  goto :wait_servers
)

echo [3/4] Starting the frontend in a separate console window...
powershell -NoProfile -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/k','title QwantEj Frontend && npm run dev' -WorkingDirectory '%FRONTEND_DIR%'"

:wait_servers
echo [4/4] Waiting for the servers...
call :wait_backend
if errorlevel 1 (
  echo       [WARN] The backend did not answer at %HEALTH_URL% within 60 seconds.
  echo              Open the "QwantEj Backend" window and check for errors.
)
call :wait_frontend
if errorlevel 1 (
  echo       [WARN] The frontend did not listen on port %FRONTEND_PORT% within 60 seconds.
  echo              Open the "QwantEj Frontend" window and check for errors.
)

echo.
echo Opening %APP_URL% ...
start "" "%APP_URL%"
echo.
echo QwantEj Intelligence is running. Use stop.bat to shut it down.
ping -n 4 127.0.0.1 >nul
exit /b 0

rem ---------------------------------------------------------------------------
:is_running
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %1 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
exit /b %errorlevel%

:wait_backend
powershell -NoProfile -Command "$u = '%HEALTH_URL%'; for ($i = 0; $i -lt 120; $i++) { try { $r = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch { }; Start-Sleep -Milliseconds 500 }; exit 1"
exit /b %errorlevel%

:wait_frontend
powershell -NoProfile -Command "for ($i = 0; $i -lt 120; $i++) { if (Get-NetTCPConnection -LocalPort %FRONTEND_PORT% -State Listen -ErrorAction SilentlyContinue) { exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1"
exit /b %errorlevel%

:venv_error
echo [ERROR] Could not create the backend virtual environment.
echo.
pause
exit /b 1

:pip_error
echo [ERROR] pip install failed. See the messages above.
echo.
pause
exit /b 1

:npm_error
echo [ERROR] npm install failed. See the messages above.
echo.
pause
exit /b 1
