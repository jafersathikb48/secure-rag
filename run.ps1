Set-Location $PSScriptRoot
Write-Host "Starting on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process "http://127.0.0.1:8000"
py -3 main.py
