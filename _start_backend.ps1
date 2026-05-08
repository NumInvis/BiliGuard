$Host.UI.RawUI.WindowTitle = 'BiliGuard 后端'
Set-Location "$PSScriptRoot\backend"
$env:PYTHONPATH = "$PSScriptRoot\backend\src"
Write-Host '=== BiliGuard 后端 ===' -ForegroundColor Cyan
Write-Host 'http://localhost:8001' -ForegroundColor Green
Write-Host ''
& "$PSScriptRoot\backend\venv\Scripts\python.exe" -m uvicorn biliguard.main:app --host 0.0.0.0 --port 8001
Write-Host ''
Write-Host '!!! 后端已停止，请查看上方报错 !!!' -ForegroundColor Red
Read-Host '按回车关闭此窗口'