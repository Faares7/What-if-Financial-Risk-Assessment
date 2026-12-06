# Starts the backend (FastAPI on :8000) and the dashboard (Vite on :5173) in two windows.
# Usage (from this folder):  .\start.ps1        Offline demo mode:  .\start.ps1 -Offline
param([switch]$Offline)

$root = $PSScriptRoot
$offlineFlag = if ($Offline) { '1' } else { '0' }

Start-Process powershell -WorkingDirectory "$root\backend" -ArgumentList '-NoExit', '-Command',
    "`$env:OFFLINE_MODE='$offlineFlag'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"

Start-Process powershell -WorkingDirectory "$root\frontend" -ArgumentList '-NoExit', '-Command', 'npm run dev'

Start-Sleep -Seconds 4
Start-Process 'http://localhost:5173'
