# ================================================================
#  BiliGuard 一键启动脚本  v3.1
#  用法:
#    .\启动.ps1          -- 启动后端+前端
#    .\启动.ps1 -Stop    -- 停止所有服务
# ================================================================
param([switch]$Stop)

$ROOT     = $PSScriptRoot
$BACKEND  = "$ROOT\backend"
$FRONTEND = "$ROOT\frontend"
$VENV     = "$BACKEND\venv\Scripts\python.exe"
$NPM      = "D:\node.js\npm.cmd"
$PIDFILE  = "$ROOT\.pids"

function Info($m)  { Write-Host "  $m" -ForegroundColor Cyan   }
function Ok($m)    { Write-Host "  $m" -ForegroundColor Green  }
function Warn($m)  { Write-Host "  $m" -ForegroundColor Yellow }
function Fail($m)  { Write-Host "  $m" -ForegroundColor Red    }
function Sep()     { Write-Host ("-" * 62) -ForegroundColor DarkGray }

# ── 停止服务 ──────────────────────────────────────────────────────
function Stop-Services {
    if (-not (Test-Path $PIDFILE)) {
        Warn "未找到 PID 文件，按端口强制停止..."
        foreach ($port in @(8001, 5173)) {
            $lines = netstat -ano 2>$null | Select-String ":$port\s.*LISTENING"
            foreach ($line in $lines) {
                $p = ($line.ToString() -split '\s+')[-1]
                if ($p -match '^\d+$') {
                    try { Stop-Process -Id ([int]$p) -Force -ErrorAction Stop; Ok "端口 $port (PID $p) 已停止" }
                    catch { Warn "无法停止 PID $p" }
                }
            }
        }
        return
    }
    $pids = [System.IO.File]::ReadAllLines($PIDFILE)
    foreach ($p in $pids) {
        $p = $p.Trim()
        if ($p -notmatch '^\d+$') { continue }
        $pid = [int]$p
        try {
            $children = Get-WmiObject Win32_Process | Where-Object { $_.ParentProcessId -eq $pid }
            foreach ($c in $children) {
                Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue
            }
            Stop-Process -Id $pid -Force -ErrorAction Stop
            Ok "已停止进程 PID $pid"
        } catch {
            Warn "进程 $pid 已不存在"
        }
    }
    Remove-Item $PIDFILE -Force -ErrorAction SilentlyContinue
}

# ── -Stop 模式 ────────────────────────────────────────────────────
if ($Stop) {
    Clear-Host
    Write-Host ""
    Warn "正在停止 BiliGuard 所有服务..."
    Sep
    Stop-Services
    Sep
    Ok "服务已全部停止。"
    Write-Host ""
    exit 0
}

# ── 启动流程 ──────────────────────────────────────────────────────
Clear-Host
$Host.UI.RawUI.WindowTitle = "BiliGuard 启动器 v3.1"

Write-Host ""
Write-Host "  ██████╗ ██╗██╗     ██╗ ██████╗ ██╗   ██╗ █████╗ ██████╗ ██████╗ " -ForegroundColor Cyan
Write-Host "  ██╔══██╗██║██║     ██║██╔════╝ ██║   ██║██╔══██╗██╔══██╗██╔══██╗" -ForegroundColor Cyan
Write-Host "  ██████╔╝██║██║     ██║██║  ███╗██║   ██║███████║██████╔╝██║  ██║" -ForegroundColor Cyan
Write-Host "  ██╔══██╗██║██║     ██║██║   ██║██║   ██║██╔══██║██╔══██╗██║  ██║" -ForegroundColor Cyan
Write-Host "  ██████╔╝██║███████╗██║╚██████╔╝╚██████╔╝██║  ██║██║  ██║██████╔╝" -ForegroundColor Cyan
Write-Host "  ╚═════╝ ╚═╝╚══════╝╚═╝ ╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═════╝" -ForegroundColor Cyan
Write-Host ""
Write-Host "                      B 站 守 护 系 统  v3.1" -ForegroundColor Yellow
Write-Host ""
Sep

# ── 环境检查 ──────────────────────────────────────────────────────
Info "[ 环境检查 ]"
Write-Host ""

if (-not (Test-Path $VENV)) {
    Fail "未找到虚拟环境: $VENV"
    Fail "请先执行: cd backend && python -m venv venv && venv\Scripts\pip install -r requirements.txt"
    Write-Host ""
    Read-Host "  按回车退出"
    exit 1
}
Ok "Python venv  OK"

if (-not (Test-Path $NPM)) {
    Fail "未找到 npm: $NPM"
    Fail "请修改脚本顶部 `$NPM 路径为实际 npm.cmd 位置"
    Write-Host ""
    Read-Host "  按回车退出"
    exit 1
}
Ok "npm          OK"

if (-not (Test-Path "$FRONTEND\node_modules")) {
    Warn "前端依赖缺失，正在安装（需联网）..."
    Push-Location $FRONTEND
    & $NPM install --no-fund --no-audit 2>&1 | Out-Null
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) {
        Fail "前端依赖安装失败，请手动执行: cd frontend; npm install"
        Read-Host "  按回车退出"
        exit 1
    }
    Ok "前端依赖    已安装"
} else {
    Ok "前端依赖    OK"
}

# ── 强制停止占用端口的进程 ────────────────────────────────────────
Info "[ 清理端口 ]"
foreach ($port in @(8001, 5173)) {
    $lines = netstat -ano 2>$null | Select-String ":$port\s.*LISTENING"
    foreach ($line in $lines) {
        $p = ($line.ToString() -split '\s+')[-1]
        if ($p -match '^\d+$') {
            try {
                Stop-Process -Id ([int]$p) -Force -ErrorAction Stop
                Ok "端口 $port (PID $p) 已释放"
            } catch {
                Warn "无法停止端口 $port (PID $p): $_"
            }
        }
    }
}
Write-Host ""

Write-Host ""
Sep

# ── 启动后端 ──────────────────────────────────────────────────────
Info "[ 1/2 ] 启动后端..."
$bproc = Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$ROOT\_start_backend.ps1" -WindowStyle Normal -PassThru
Ok "后端窗口已打开 (PID $($bproc.Id))"

# ── 等待后端就绪（TCP 端口探测，最多 60 秒）──────────────────────
Info "  等待后端端口 8001 就绪..."
$ready = $false
for ($i = 1; $i -le 60; $i++) {
    Start-Sleep -Seconds 1
    $tcp = Test-NetConnection -ComputerName 127.0.0.1 -Port 8001 -WarningAction SilentlyContinue
    if ($tcp.TcpTestSucceeded) { $ready = $true; break }
    if ($i % 10 -eq 0) { Write-Host "    已等待 ${i}s ..." -ForegroundColor DarkGray }
}

if ($ready) {
    Ok "后端已就绪  http://localhost:8001"
    Ok "API 文档    http://localhost:8001/docs"
} else {
    Warn "后端端口 60s 内未就绪，请查看「BiliGuard 后端」窗口"
    Warn "前端仍将继续启动..."
}

Write-Host ""

# ── 启动前端 ──────────────────────────────────────────────────────
Info "[ 2/2 ] 启动前端..."
$fproc = Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "$ROOT\_start_frontend.ps1" -WindowStyle Normal -PassThru
Ok "前端窗口已打开 (PID $($fproc.Id))"

Start-Sleep -Seconds 5
try {
    $r = Invoke-WebRequest -Uri "http://localhost:5173" -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
    if ($r.StatusCode -eq 200) { Ok "前端已就绪  http://localhost:5173" }
} catch {
    Warn "前端仍在编译，稍候访问 http://localhost:5173"
}

# 保存 PID
[System.IO.File]::WriteAllLines($PIDFILE, @("$($bproc.Id)", "$($fproc.Id)"), [System.Text.Encoding]::UTF8)

Write-Host ""
Sep
Write-Host ""
Write-Host "  BiliGuard 启动完成！" -ForegroundColor Green
Write-Host ""
Write-Host "  前端界面  ->  http://localhost:5173" -ForegroundColor Cyan
Write-Host "  后端 API  ->  http://localhost:8001" -ForegroundColor Cyan
Write-Host "  Swagger   ->  http://localhost:8001/docs" -ForegroundColor Cyan
Write-Host ""
Write-Host "  使用步骤：" -ForegroundColor Yellow
Write-Host "    1. 浏览器访问 http://localhost:5173"
Write-Host "    2. 账号管理 -> 扫码添加 B站账号"
Write-Host "    3. 监控目标 -> 添加要监控的 UP 主"
Write-Host "    4. 关键词 / 黑名单 -> 配置违规词"
Write-Host "    5. 系统设置 -> 开启监控"
Write-Host ""
Write-Host "  停止服务：关闭后端/前端窗口，或执行  .\启动.ps1 -Stop" -ForegroundColor DarkGray
Write-Host ""
Sep
Write-Host ""

try { Start-Process "http://localhost:5173" } catch {}

$null = Read-Host "  按回车关闭此启动器（服务继续在各自窗口中运行）"
