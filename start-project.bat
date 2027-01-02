@echo off
setlocal
set "ROOT=%~dp0"

if not exist "%ROOT%Backend\.venv\Scripts\python.exe" (
    echo Backend Python was not found in Backend\.venv.
    pause
    exit /b 1
)

where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo npm was not found. Install Node.js or add npm to PATH.
    pause
    exit /b 1
)

if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
    echo Frontend dependencies are missing. Run npm install in frontend first.
    pause
    exit /b 1
)

start "StockWise Backend" /D "%ROOT%Backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.app:app --reload --port 8000"
start "StockWise Frontend" /D "%ROOT%frontend" cmd /k "npm.cmd run dev -- --port 5173 --strictPort"

echo Backend:  http://localhost:8000
echo Frontend: http://localhost:5173
echo Close the two server windows to stop the project.
endlocal
