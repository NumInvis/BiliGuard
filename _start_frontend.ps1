$Host.UI.RawUI.WindowTitle = 'BiliGuard 前端'
Set-Location "$PSScriptRoot\frontend"
Write-Host '=== BiliGuard 前端 ===' -ForegroundColor Magenta
Write-Host 'http://localhost:5173' -ForegroundColor Green
Write-Host ''
& "D:\node.js\npm.cmd" run dev
Write-Host ''
Write-Host '!!! 前端已停止，请查看上方报错 !!!' -ForegroundColor Red
Read-Host '按回车关闭此窗口'